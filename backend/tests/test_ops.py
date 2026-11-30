from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.maintenance import run_cleanup
from app.models import AnalysisJob, AuthEvent, FileBlob, Project, User, UserSession, utcnow
from app.services.sources import parse_github_url

from .conftest import PASSWORD, new_project, signup


def count(model) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model))


def test_delete_account_requires_password_and_removes_data(client, user):
    new_project(client, "p", {"a.py": "x = 1\n"})
    r = client.request("DELETE", "/api/auth/me", json={"password": "Wrong!pass1"})
    assert r.status_code == 401
    r = client.request("DELETE", "/api/auth/me", json={"password": PASSWORD})
    assert r.status_code == 204
    assert client.get("/api/auth/me").status_code == 401
    assert count(User) == count(Project) == count(UserSession) == count(FileBlob) == 0
    with SessionLocal() as db:
        events = db.scalars(select(AuthEvent)).all()
    assert events and all(e.user_id is None for e in events)  # 접속 기록은 남기되 연결은 끊는다
    assert "account_deleted" in {e.event for e in events}
    # 같은 이메일로 다시 가입 가능
    signup(client)


def test_login_rate_limited_per_ip(client, user, monkeypatch):
    monkeypatch.setattr(get_settings(), "login_ip_max_failures", 3)
    client.cookies.clear()
    for i in range(3):
        assert client.post("/api/auth/login", json={"email": f"x{i}@test.dev", "password": "Wrong!pass1"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "user@test.dev", "password": PASSWORD})
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"


def test_register_rate_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "register_ip_max", 2)
    signup(client, "a1@test.dev")
    signup(client, "a2@test.dev")
    r = client.post("/api/auth/register", json={"email": "a3@test.dev", "password": PASSWORD, "agreePrivacy": True})
    assert r.status_code == 429


def test_cleanup(client, user, monkeypatch):
    p = new_project(client, "p", {"a.py": "x = 1\n"})
    client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": False})
    with SessionLocal() as db:
        old = utcnow() - timedelta(days=400)
        db.add(AuthEvent(event="login", created_at=old))
        db.add(UserSession(user_id=db.scalar(select(User.id)), token_hash="x" * 64, expires_at=utcnow() - timedelta(hours=1)))
        job = db.scalar(select(AnalysisJob))
        job.status, job.created_at = "COMPLETED", old
        db.commit()
    monkeypatch.setattr(get_settings(), "analysis_retention_days", 30)
    out = run_cleanup()
    assert out == {"sessions": 1, "auth_events": 1, "analyses": 1}
    assert count(AnalysisJob) == 0 and count(Project) == 1


@pytest.mark.parametrize(
    "url,display,branch",
    [
        ("https://github.com/o/r", "https://github.com/o/r", None),
        ("https://github.com/o/r/tree/dev", "https://github.com/o/r/tree/dev", "dev"),
        ("https://github.com/o/r/tree/feature/x-1/", "https://github.com/o/r/tree/feature/x-1", "feature/x-1"),
    ],
)
def test_github_branch_urls(url, display, branch):
    _, _, d, b = parse_github_url(url)
    assert (d, b) == (display, branch)


@pytest.mark.parametrize(
    "url", ["https://github.com/o/r/tree/../x", "https://github.com/o/r/tree/-x", "https://github.com/o/r/tree/a//b", "https://github.com/o/r/tree/a.lock"]
)
def test_bad_branch_rejected(url):
    from app.errors import ApiError

    with pytest.raises(ApiError):
        parse_github_url(url)
