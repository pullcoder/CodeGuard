"""테스트는 실제 PostgreSQL(도커)과 실제 Semgrep 격리 실행을 사용한다.

필요: CG_TEST_DATABASE_URL (기본: localhost:5432 의 codeguard_test DB), docker 데몬, semgrep 이미지.
"""

import io
import os
import zipfile

import pytest

ADMIN_URL = os.environ.get("CG_TEST_ADMIN_URL", "postgresql+psycopg://codeguard:devpass@localhost:5432/codeguard")
TEST_URL = os.environ.get("CG_TEST_DATABASE_URL", "postgresql+psycopg://codeguard:devpass@localhost:5432/codeguard_test")
os.environ["CG_DATABASE_URL"] = TEST_URL
os.environ.setdefault("CG_SANDBOX_MODE", "docker")
os.environ["CG_LLM_PROVIDER"] = "none"

from sqlalchemy import create_engine, text  # noqa: E402


def _create_db() -> None:
    eng = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    name = TEST_URL.rsplit("/", 1)[-1]
    with eng.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    eng.dispose()


_create_db()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.analysis import llm  # noqa: E402
from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402

command.upgrade(Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini")), "head")

TABLES = (
    "suppressions, test_cases, ai_reviews, analysis_results, analysis_files, analysis_jobs, source_files, file_blobs, projects, auth_events, sessions, users"
)
PASSWORD = "Str0ng!pass"


@pytest.fixture(autouse=True)
def clean_db():
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    llm.set_provider(None)
    yield


class Client(TestClient):
    """상태 변경 요청에 CSRF 헤더를 자동으로 붙인다."""

    def request(self, method, url, **kw):  # type: ignore[override]
        headers = dict(kw.pop("headers", None) or {})
        headers.setdefault("X-Requested-With", "codeguard")
        return super().request(method, url, headers=headers, **kw)


@pytest.fixture
def client() -> Client:
    return Client(app)


def signup(c: Client, email: str = "user@test.dev") -> dict:
    r = c.post("/api/auth/register", json={"email": email, "password": PASSWORD, "agreePrivacy": True})
    assert r.status_code == 201, r.text
    return r.json()["user"]


@pytest.fixture
def user(client: Client) -> dict:
    return signup(client)


def make_zip(files: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()


def upload(c: Client, project_id: str, files: dict[str, str | bytes], name: str = "src.zip"):
    return c.post(f"/api/projects/{project_id}/files", files={"file": (name, make_zip(files), "application/zip")})


def new_project(c: Client, name: str = "proj", files: dict[str, str] | None = None) -> dict:
    r = c.post("/api/projects", json={"name": name})
    assert r.status_code == 201, r.text
    p = r.json()
    if files:
        r = upload(c, p["id"], files)
        assert r.status_code == 200, r.text
        p = r.json()
    return p
