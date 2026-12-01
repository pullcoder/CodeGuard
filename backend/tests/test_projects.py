import io
import stat
import zipfile

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import FileBlob
from app.services.sources import classify, normalize_entry_path

from .conftest import new_project, signup, upload


@pytest.mark.parametrize("p", ["../x.py", "a/../../b.py", "/abs.py", "C:/w.py", "..\\evil.py", "a\\..\\..\\b.py", "\\abs.py", "C:\\w.py", "x\0.py", ""])
def test_rejects_dangerous_paths(p):
    assert normalize_entry_path(p) is None


def test_windows_backslash_paths_are_normalized():
    assert normalize_entry_path("payment-service\\app\\main.py") == "payment-service/app/main.py"


def test_zip_from_windows_compress_archive(client, user):
    p = new_project(client, "win")
    r = upload(client, p["id"], {"svc\\app\\__init__.py": "", "svc\\app\\main.py": "x = 1\n"})
    assert r.status_code == 200, r.text
    assert [f["path"] for f in client.get(f"/api/projects/{p['id']}/files").json()] == ["app/__init__.py", "app/main.py"]


def test_classify():
    assert classify("app/main.py") == "source"
    assert classify(".git/hooks/x.py") == "skip"
    assert classify("pkg/__pycache__/m.py") == "skip"
    assert classify("README.md") == "source"  # 모든 텍스트 파일 수집 (분석 여부는 언어로 판단)
    assert classify("web/dist/app.js") == "skip"
    assert classify("package-lock.json") == "skip"
    assert classify("static/logo.png") == "skip"
    assert classify("vendor.min.js") == "skip"
    assert classify("bin/tool.exe") == "blocked"


def test_crud_and_validation(client, user):
    p = new_project(client, "alpha")
    assert client.post("/api/projects", json={"name": "alpha"}).status_code == 409
    assert client.post("/api/projects", json={"name": "../bad"}).status_code == 422
    r = client.patch(f"/api/projects/{p['id']}", json={"name": "beta", "description": "설명"})
    assert r.json()["name"] == "beta" and r.json()["description"] == "설명"
    assert [x["name"] for x in client.get("/api/projects").json()] == ["beta"]
    assert client.delete(f"/api/projects/{p['id']}").status_code == 204
    assert client.get(f"/api/projects/{p['id']}").status_code == 404
    assert client.get("/api/projects/not-a-uuid").status_code == 404


def test_other_users_cannot_access(client, user):
    p = new_project(client, "mine", {"a.py": "x = 1\n"})
    client.cookies.clear()
    signup(client, "intruder@test.dev")
    pid = p["id"]
    assert client.get(f"/api/projects/{pid}").status_code == 404
    assert client.get(f"/api/projects/{pid}/files").status_code == 404
    assert client.delete(f"/api/projects/{pid}").status_code == 404
    assert upload(client, pid, {"b.py": ""}).status_code == 404
    assert client.post(f"/api/projects/{pid}/analyses", json={"aiReview": False}).status_code == 404
    assert client.get("/api/projects").json() == []


def test_zip_upload_filters_and_strips_root(client, user):
    p = new_project(client, "z")
    r = upload(
        client, p["id"], {"repo-main/app/main.py": "print(1)\n", "repo-main/README.md": "# x", "repo-main/.git/x.py": "", "repo-main/app/__pycache__/m.py": ""}
    )
    assert r.status_code == 200
    assert r.json()["fileCount"] == 2 and r.json()["source"] == {"type": "zip", "fileName": "src.zip"}
    files = client.get(f"/api/projects/{p['id']}/files").json()
    assert [(f["path"], f["language"], f["analyzed"]) for f in files] == [("README.md", "markdown", False), ("app/main.py", "python", True)]
    assert files[1]["lineCount"] == 2 and len(files[1]["checksum"]) == 64


def test_binary_files_are_dropped(client, user):
    p = new_project(client, "bin")
    upload(client, p["id"], {"a.py": "x = 1\n", "data.bin.txt": b"\x00\x01\x02", "img.png": b"\x89PNG"})
    assert [f["path"] for f in client.get(f"/api/projects/{p['id']}/files").json()] == ["a.py"]


@pytest.mark.parametrize(
    "files,code",
    [
        ({"ok.py": "", "../../evil.py": "x"}, "INVALID_ZIP"),
        ({"ok.py": "", "/etc/evil.py": "x"}, "INVALID_ZIP"),
        ({"ok.py": "", "tool.exe": b"MZ"}, "INVALID_ZIP"),
        ({"README.md": "x"}, "NO_SOURCE"),
    ],
)
def test_zip_rejections(client, user, files, code):
    p = new_project(client, "bad")
    r = upload(client, p["id"], files)
    assert r.status_code == 400 and r.json()["code"] == code


def test_zip_symlink_rejected(client, user):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ok.py", "")
        info = zipfile.ZipInfo("link.py")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "/etc/passwd")
    p = new_project(client, "sym")
    r = client.post(f"/api/projects/{p['id']}/files", files={"file": ("s.zip", buf.getvalue(), "application/zip")})
    assert r.status_code == 400 and "심볼릭" in r.json()["message"]


def test_non_zip_and_corrupt(client, user):
    p = new_project(client, "nz")
    assert client.post(f"/api/projects/{p['id']}/files", files={"file": ("a.txt", b"x", "text/plain")}).json()["code"] == "INVALID_FILE"
    assert client.post(f"/api/projects/{p['id']}/files", files={"file": ("a.zip", b"not a zip", "application/zip")}).json()["code"] == "INVALID_ZIP"


def test_package_root_is_kept(client, user):
    p = new_project(client, "pkg")
    upload(client, p["id"], {"app/__init__.py": "", "app/x.py": "x = 1\n"})
    assert [f["path"] for f in client.get(f"/api/projects/{p['id']}/files").json()] == ["app/__init__.py", "app/x.py"]


def test_blob_dedup_and_cleanup(client, user):
    a = new_project(client, "a", {"x.py": "same = 1\n"})
    new_project(client, "b", {"y.py": "same = 1\n"})
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FileBlob)) == 1
    client.delete(f"/api/projects/{a['id']}")
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FileBlob)) == 1  # b 가 아직 사용 중
    for p in client.get("/api/projects").json():
        client.delete(f"/api/projects/{p['id']}")
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(FileBlob)) == 0


@pytest.mark.parametrize("url", ["https://gitlab.com/a/b", "http://github.com/a/b", "https://github.com/a", "https://github.com.evil.com/a/b", "file:///etc"])
def test_github_url_validation(client, user, url):
    p = new_project(client, "gh")
    assert client.post(f"/api/projects/{p['id']}/github", json={"url": url}).status_code == 422


@pytest.mark.parametrize(
    "path,kind",
    [
        ("requirements.txt", "requirements"),
        ("requirements-dev.txt", "requirements"),
        ("pyproject.toml", "toml"),
        ("conf/app.yaml", "yaml"),
        ("setup.cfg", "ini"),
        ("Dockerfile", "dockerfile"),
        ("docker/Dockerfile.prod", "dockerfile"),
        (".env", "env"),
        (".env.production", "env"),
        ("README.md", "markdown"),
        ("data.json", "json"),
        ("web/App.tsx", "typescript"),
        ("src/Main.java", "java"),
        ("index.html", "html"),
        ("package.json", "npm"),
        ("pom.xml", "maven"),
        ("style.css", "css"),
        ("LICENSE", "text"),
    ],
)
def test_file_language(path, kind):
    from app.services.sources import file_language

    assert file_language(path) == kind


def test_config_files_collected_and_env_values_masked(client, user):
    from app.db import SessionLocal
    from app.models import FileBlob, SourceFile

    p = new_project(client, "cfg")
    files = {
        "app.py": "x = 1\n",
        "requirements.txt": "flask\n",
        "Dockerfile": "FROM python\n",
        ".env": "# local\nDB_PASSWORD=hunter2-real\nEMPTY=\n",
        ".git/config": "[core]",
        ".venv/lib/x.py": "",
        ".hidden.yaml": "a: 1",
    }
    assert upload(client, p["id"], files).status_code == 200
    listed = {f["path"]: f["language"] for f in client.get(f"/api/projects/{p['id']}/files").json()}
    assert listed == {".env": "env", "Dockerfile": "dockerfile", "app.py": "python", "requirements.txt": "requirements"}
    with SessionLocal() as db:
        env = db.scalar(select(SourceFile).where(SourceFile.path == ".env"))
        content = db.get(FileBlob, env.checksum).content
    assert "hunter2-real" not in content and "DB_PASSWORD=***MASKED***" in content and "EMPTY=" in content


def test_config_only_upload_is_rejected(client, user):
    p = new_project(client, "only-cfg")
    r = upload(client, p["id"], {"requirements.txt": "flask\n"})
    assert r.status_code == 400 and r.json()["code"] == "NO_SOURCE"
