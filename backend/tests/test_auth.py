import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import AuthEvent, User, UserSession

from .conftest import PASSWORD, Client, signup


def test_register_sets_httponly_cookie_and_hashes_password(client):
    r = client.post("/api/auth/register", json={"email": "A@Test.dev", "password": PASSWORD, "ageConfirmed": True})
    assert r.status_code == 201
    assert r.json()["user"]["email"] == "a@test.dev"
    cookie = r.headers["set-cookie"]
    assert "cg_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/api" in cookie
    with SessionLocal() as db:
        u = db.scalar(select(User))
        assert u.password_hash.startswith("$argon2id$")
        assert PASSWORD not in u.password_hash
        assert u.consent_version and u.age_confirmed_at is not None
        s = db.scalar(select(UserSession))
        token = cookie.split("cg_session=")[1].split(";")[0]
        assert s.token_hash != token and len(s.token_hash) == 64  # 토큰 원문은 저장하지 않는다


def test_register_requires_age_confirmation(client):
    r = client.post("/api/auth/register", json={"email": "a@test.dev", "password": PASSWORD})
    assert r.status_code == 422 and r.json()["code"] == "AGE_REQUIRED"


NEW_PASSWORD = "Another#Pass9"


def test_change_password_revokes_other_sessions(client):
    signup(client)
    other = Client(app)
    assert other.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD}).status_code == 200
    r = client.post("/api/auth/password", json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD})
    assert r.status_code == 204 and "cg_session=" in r.headers["set-cookie"]
    assert client.get("/api/auth/me").status_code == 200  # 변경한 기기는 새 세션으로 유지
    assert other.get("/api/auth/me").status_code == 401  # 다른 기기의 세션은 끊긴다
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "user@test.dev", "password": NEW_PASSWORD}).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(User)).password_changed_at is not None
        assert db.scalar(select(AuthEvent).where(AuthEvent.event == "password_changed"))


def test_change_password_checks_current_and_policy(client):
    signup(client)
    r = client.post("/api/auth/password", json={"currentPassword": "Wrong#Pass9", "newPassword": NEW_PASSWORD})
    assert r.status_code == 401
    r = client.post("/api/auth/password", json={"currentPassword": PASSWORD, "newPassword": "abcd1234"})
    assert r.status_code == 422
    r = client.post("/api/auth/password", json={"currentPassword": PASSWORD, "newPassword": PASSWORD})
    assert r.status_code == 422
    client.post("/api/auth/logout")
    assert client.post("/api/auth/password", json={"currentPassword": PASSWORD, "newPassword": NEW_PASSWORD}).status_code == 401


@pytest.mark.parametrize(
    "pw,ok",
    [
        ("abcd1234", False),  # 2종류 8자
        ("abcdefgh12", True),  # 2종류 10자
        ("Abcd123!", True),  # 4종류 8자
        ("abc12!x", False),  # 7자
        ("aaaaaaaaaaaaaa", False),  # 1종류
        ("user1234!X", False),  # 이메일 아이디 포함
    ],
)
def test_password_policy(client, pw, ok):
    r = client.post("/api/auth/register", json={"email": "user1234@test.dev", "password": pw, "ageConfirmed": True})
    assert (r.status_code == 201) is ok, r.text


def test_duplicate_email(client):
    signup(client)
    r = client.post("/api/auth/register", json={"email": "USER@test.dev", "password": PASSWORD, "ageConfirmed": True})
    assert r.status_code == 409


def test_login_logout_and_me(client):
    signup(client)
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    r = client.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD})
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["email"] == "user@test.dev"
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401


def test_logout_invalidates_server_session(client):
    signup(client)
    token = client.cookies.get("cg_session")
    client.post("/api/auth/logout")
    client.cookies.set("cg_session", token, path="/api")  # 탈취된 쿠키를 다시 써도
    assert client.get("/api/auth/me").status_code == 401


def test_same_error_for_unknown_email_and_wrong_password(client):
    signup(client)
    client.cookies.clear()
    a = client.post("/api/auth/login", json={"email": "nobody@test.dev", "password": PASSWORD})
    b = client.post("/api/auth/login", json={"email": "user@test.dev", "password": "Wrong!pass1"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_lockout_after_repeated_failures(client):
    signup(client)
    client.cookies.clear()
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "user@test.dev", "password": "Wrong!pass1"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["code"] == "ACCOUNT_LOCKED"


def test_auth_events_are_logged(client):
    signup(client)
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"email": "user@test.dev", "password": "Wrong!pass1"})
    client.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD})
    with SessionLocal() as db:
        events = [e.event for e in db.scalars(select(AuthEvent).order_by(AuthEvent.id))]
    assert events == ["register", "logout", "login_failed", "login"]


def test_csrf_header_required(client):
    r = client.post("/api/auth/register", json={"email": "a@test.dev", "password": PASSWORD, "ageConfirmed": True}, headers={"X-Requested-With": ""})
    assert r.status_code == 403 and r.json()["code"] == "CSRF"


def test_protected_routes_require_login(client):
    assert client.get("/api/projects").status_code == 401
