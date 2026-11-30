from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from ..config import get_settings
from ..deps import SESSION_COOKIE, CurrentUser, Db, client_info
from ..errors import ApiError
from ..models import AuthEvent, User, UserSession
from ..schemas import AuthResponse, LoginRequest, RegisterRequest, UserOut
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

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = ApiError(401, "INVALID_CREDENTIALS", "이메일 또는 비밀번호가 올바르지 않습니다.")


def user_out(u: User) -> UserOut:
    return UserOut(id=str(u.id), email=u.email, created_at=u.created_at)


def log_event(db: Db, request: Request, event: str, user: User | None) -> None:
    ip, ua = client_info(request)
    db.add(AuthEvent(user_id=user.id if user else None, event=event, ip=ip, user_agent=ua))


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
    if not body.agree_privacy:
        raise ApiError(422, "CONSENT_REQUIRED", "개인정보 수집·이용에 동의해야 가입할 수 있습니다.")
    email = normalize_email(body.email)
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "EMAIL_TAKEN", "이미 가입된 이메일입니다.")
    user = User(email=email, password_hash=hash_password(body.password), consent_version=s.consent_version)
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
