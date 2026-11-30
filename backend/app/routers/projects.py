import re

from fastapi import APIRouter, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..config import get_settings
from ..deps import CurrentUser, Db, own_project
from ..errors import ApiError
from ..models import Project, SourceFile, utcnow
from ..schemas import GithubImportRequest, ProjectOut, ProjectRequest, SourceFileOut
from ..services import sources
from ..services.views import file_out, projects_out

router = APIRouter(prefix="/projects", tags=["projects"])

NAME_RE = re.compile(r"^[\w][\w ._-]*$", re.UNICODE)


def clean_name(name: str) -> str:
    v = name.strip()
    if not v:
        raise ApiError(422, "VALIDATION", "프로젝트 이름을 입력하세요.")
    if len(v) > 60:
        raise ApiError(422, "VALIDATION", "이름은 60자 이하여야 합니다.")
    if not NAME_RE.match(v):
        raise ApiError(422, "VALIDATION", "문자, 숫자, 공백, . _ - 만 사용할 수 있습니다.")
    return v


def one(db: Db, p: Project) -> ProjectOut:
    return projects_out(db, [p])[0]


@router.get("")
def list_projects(user: CurrentUser, db: Db) -> list[ProjectOut]:
    ps = db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.updated_at.desc())).all()
    return projects_out(db, list(ps))


@router.post("", status_code=201)
def create_project(body: ProjectRequest, user: CurrentUser, db: Db) -> ProjectOut:
    p = Project(user_id=user.id, name=clean_name(body.name), description=(body.description or "").strip()[:300])
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "NAME_TAKEN", "같은 이름의 프로젝트가 있습니다.") from None
    return one(db, p)


@router.get("/{project_id}")
def get_project(project_id: str, user: CurrentUser, db: Db) -> ProjectOut:
    return one(db, own_project(db, user, project_id))


@router.patch("/{project_id}")
def update_project(project_id: str, body: ProjectRequest, user: CurrentUser, db: Db) -> ProjectOut:
    p = own_project(db, user, project_id)
    p.name = clean_name(body.name)
    p.description = (body.description or "").strip()[:300]
    p.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "NAME_TAKEN", "같은 이름의 프로젝트가 있습니다.") from None
    return one(db, p)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, user: CurrentUser, db: Db) -> None:
    p = own_project(db, user, project_id)
    db.delete(p)
    db.flush()
    sources.delete_orphan_blobs(db)
    db.commit()


@router.post("/{project_id}/files")
async def upload_zip(project_id: str, file: UploadFile, user: CurrentUser, db: Db) -> ProjectOut:
    s = get_settings()
    p = own_project(db, user, project_id)
    name = (file.filename or "").rsplit("/", 1)[-1][:200]
    if not name.lower().endswith(".zip"):
        raise ApiError(400, "INVALID_FILE", "ZIP 파일만 업로드할 수 있습니다.")
    data = await file.read(s.max_zip_bytes + 1)
    if len(data) > s.max_zip_bytes:
        raise ApiError(400, "INVALID_FILE", f"파일이 너무 큽니다. 최대 {s.max_zip_bytes // 1024 // 1024} MB까지 가능합니다.")
    if not data:
        raise ApiError(400, "INVALID_FILE", "빈 파일입니다.")
    collected = await run_in_threadpool(sources.read_zip, data)
    sources.replace_project_files(db, p, collected)
    p.source_type, p.source_name, p.source_commit = "zip", name, None
    db.commit()
    return one(db, p)


@router.post("/{project_id}/github")
async def import_github(project_id: str, body: GithubImportRequest, user: CurrentUser, db: Db) -> ProjectOut:
    p = own_project(db, user, project_id)
    _, _, canonical = sources.parse_github_url(body.url)
    collected, commit = await run_in_threadpool(sources.clone_github, canonical)
    sources.replace_project_files(db, p, collected)
    p.source_type, p.source_name, p.source_commit = "github", canonical, commit[:7]
    db.commit()
    return one(db, p)


@router.get("/{project_id}/files")
def list_files(project_id: str, user: CurrentUser, db: Db) -> list[SourceFileOut]:
    p = own_project(db, user, project_id)
    return [file_out(f) for f in db.scalars(select(SourceFile).where(SourceFile.project_id == p.id).order_by(SourceFile.path))]
