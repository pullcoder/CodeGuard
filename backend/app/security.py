"""비밀번호 해시·검증, 세션 토큰.

- 비밀번호: Argon2id (salt 자동 포함, 단방향). 평문·복호화 가능한 형태로 저장하지 않는다.
- 비밀번호 규칙: 「개인정보의 안전성 확보조치 기준」 해설서 권고
  (영문 대문자·소문자·숫자·특수문자 중 2종류 이상 10자 이상, 또는 3종류 이상 8자 이상)
- 세션: 무작위 토큰을 httpOnly 쿠키로 전달하고, DB에는 SHA-256 해시만 저장한다.
"""

import hashlib
import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()  # Argon2id, RFC 9106 권장 기본값

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize_email(email: str) -> str:
    return email.strip().lower()


def validate_email(email: str) -> str | None:
    v = email.strip()
    if not v:
        return "이메일을 입력하세요."
    if len(v) > 254 or not EMAIL_RE.match(v):
        return "이메일 형식이 올바르지 않습니다."
    return None


def password_classes(pw: str) -> int:
    return sum(
        [
            any(c.isupper() and c.isascii() for c in pw),
            any(c.islower() and c.isascii() for c in pw),
            any(c.isdigit() for c in pw),
            any(not c.isalnum() and not c.isspace() for c in pw),
        ]
    )


def validate_password(pw: str, email: str = "") -> str | None:
    if len(pw) > 128:
        return "비밀번호는 128자 이하여야 합니다."
    n = password_classes(pw)
    if not ((n >= 3 and len(pw) >= 8) or (n >= 2 and len(pw) >= 10)):
        return "8자 이상이면 3종류(예: 소문자+숫자+특수문자), 10자 이상이면 2종류를 섞어야 합니다. 대문자는 필수가 아닙니다."
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in pw.lower():
        return "비밀번호에 이메일 아이디를 포함할 수 없습니다."
    return None


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(hashed: str, pw: str) -> bool:
    try:
        return _hasher.verify(hashed, pw)
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    return _hasher.check_needs_rehash(hashed)


# 존재하지 않는 계정 로그인 시에도 같은 시간이 걸리도록 사용하는 더미 해시
DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def new_session_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
