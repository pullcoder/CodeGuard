from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from ..config import get_settings
from ..deps import SESSION_COOKIE, CurrentUser, Db, client_info
from ..errors import ApiError
from ..models import AuthEvent, User, UserSession
from ..schemas import AuthResponse, ChangePasswordRequest, DeleteAccountRequest, LoginRequest, RegisterRequest, UserOut
from ..security import (
    DUMMY_HASH,
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    normalize_email,
    validate_email,
    validate_password,
    verify_password,
)
from ..services.sources import delete_orphan_blobs

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.")


def user_out(u: User) -> UserOut:
    return UserOut(id=str(u.id), email=u.email, created_at=u.created_at)


def log_event(db: Db, request: Request, event: str, user: User | None) -> None:
    ip, ua = client_info(request)
    db.add(AuthEvent(user_id=user.id if user else None, event=event, ip=ip, user_agent=ua))


def recent_events(db: Db, request: Request, event: str, minutes: int) -> int:
    ip, _ = client_info(request)
    if not ip:
        return 0
    since = datetime.now(UTC) - timedelta(minutes=minutes)
    return db.scalar(select(func.count()).select_from(AuthEvent).where(AuthEvent.ip == ip, AuthEvent.event == event, AuthEvent.created_at >= since)) or 0


RATE_LIMITED = ApiError(429, "RATE_LIMITED", "요청이 너무 많습니다. 잠시 후 다시 시도하세요.")


def start_session(db: Db, response: Response, user: User) -> None:
    s = get_settings()
    token, token_hash = new_session_token()
    expires = datetime.now(UTC) + timedelta(hours=s.session_ttl_hours)
    db.add(UserSession(user_id=user.id, token_hash=token_hash, expires_at=expires))
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=s.session_ttl_hours * 3600,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/api",
    )


@router.post("/register", status_code=201)
def register(body: RegisterRequest, request: Request, response: Response, db: Db) -> AuthResponse:
    s = get_settings()
    err = validate_email(body.email) or validate_password(body.password, body.email)
    if err:
        raise ApiError(422, "VALIDATION", err)
    if not body.age_confirmed:
        # 만 14세 미만은 법정대리인 동의가 필요하다(개인정보 보호법 제22조의2). 이 서비스는 그 절차를 두지 않으므로 가입을 받지 않는다
        raise ApiError(422, "AGE_REQUIRED", "만 14세 이상만 가입할 수 있습니다.")
    if recent_events(db, request, "register", 60) >= s.register_ip_max:
        raise RATE_LIMITED
    email = normalize_email(body.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "EMAIL_TAKEN", "이미 가입된 이메일입니다.")
    user = User(email=email, password_hash=hash_password(body.password), consent_version=s.consent_version, age_confirmed_at=datetime.now(UTC))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "EMAIL_TAKEN", "이미 가입된 이메일입니다.") from None
    log_event(db, request, "register", user)
    start_session(db, response, user)
    db.commit()
    return AuthResponse(user=user_out(user))


@router.post("/login")
def login(body: LoginRequest, request: Request, response: Response, db: Db) -> AuthResponse:
    s = get_settings()
    now = datetime.now(UTC)
    # 같은 IP 에서 여러 계정을 대입하는 공격 차단
    if recent_events(db, request, "login_failed", 10) >= s.login_ip_max_failures:
        raise RATE_LIMITED
    user = db.scalar(select(User).where(User.email == normalize_email(body.email)).with_for_update())
    if not user:
        verify_password(DUMMY_HASH, body.password)  # 응답 시간으로 계정 존재를 추측하지 못하게
        log_event(db, request, "login_failed", None)
        db.commit()
        raise INVALID
    if user.locked_until and user.locked_until > now:
        log_event(db, request, "login_locked", user)
        db.commit()
        raise ApiError(429, "ACCOUNT_LOCKED", "로그인 실패가 반복되어 잠시 잠겼습니다. 잠시 후 다시 시도하세요.")
    if not verify_password(user.password_hash, body.password):
        user.failed_login_count += 1
        if user.failed_login_count >= s.login_max_failures:
            user.locked_until = now + timedelta(minutes=s.login_lock_minutes)
            user.failed_login_count = 0
        log_event(db, request, "login_failed", user)
        db.commit()
        raise INVALID
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    # 만료된 세션 정리
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    log_event(db, request, "login", user)
    start_session(db, response, user)
    db.commit()
    return AuthResponse(user=user_out(user))


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Db) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        s = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
        if s:
            log_event(db, request, "logout", s.user)
            db.delete(s)
            db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/api")


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return user_out(user)


@router.post("/password", status_code=204)
def change_password(body: ChangePasswordRequest, request: Request, response: Response, user: CurrentUser, db: Db) -> None:
    """비밀번호 변경: 현재 비밀번호를 확인하고, 이 요청의 세션을 포함한 모든 세션을 끊은 뒤 새 세션을 연다."""
    s = get_settings()
    if recent_events(db, request, "password_change_failed", 10) >= s.login_max_failures:
        raise RATE_LIMITED
    if not verify_password(user.password_hash, body.current_password):
        log_event(db, request, "password_change_failed", user)
        db.commit()
        raise ApiError(401, "INVALID_CREDENTIALS", "현재 비밀번호가 올바르지 않습니다.")
    err = validate_password(body.new_password, user.email)
    if err:
        raise ApiError(422, "VALIDATION", err)
    if body.new_password == body.current_password:
        raise ApiError(422, "VALIDATION", "현재 비밀번호와 다른 비밀번호를 입력하세요.")
    user.password_hash = hash_password(body.new_password)
    user.password_changed_at = datetime.now(UTC)
    # 비밀번호가 유출됐을 수 있으므로 다른 기기의 세션도 모두 끊는다
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    log_event(db, request, "password_changed", user)
    start_session(db, response, user)
    db.commit()


@router.delete("/me", status_code=204)
def delete_account(body: DeleteAccountRequest, request: Request, response: Response, user: CurrentUser, db: Db) -> None:
    """회원 탈퇴: 비밀번호를 다시 확인한 뒤 계정과 모든 프로젝트·분석·업로드 코드를 삭제한다.
    접속 기록은 법령상 보관을 위해 남기되 사용자와의 연결(user_id)은 끊는다."""
    if not verify_password(user.password_hash, body.password):
        log_event(db, request, "delete_failed", user)
        db.commit()
        raise ApiError(401, "INVALID_CREDENTIALS", "비밀번호가 올바르지 않습니다.")
    log_event(db, request, "account_deleted", None)
    db.delete(user)
    db.flush()
    delete_orphan_blobs(db)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/api")
