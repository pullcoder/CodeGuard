import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .errors import ApiError, not_found
from .models import AnalysisJob, AnalysisResult, Project, User, UserSession
from .security import hash_token

SESSION_COOKIE = "cg_session"

Db = Annotated[Session, Depends(get_db)]


def current_user(request: Request, db: Db) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")
    s = db.scalar(select(UserSession).where(UserSession.token_hash == hash_token(token)))
    if not s or s.expires_at <= datetime.now(UTC):
        raise ApiError(401, "UNAUTHORIZED", "로그인이 필요합니다.")
    return s.user


CurrentUser = Annotated[User, Depends(current_user)]


def parse_id(raw: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise not_found(what) from None


def own_project(db: Session, user: User, project_id: str, *, lock: bool = False) -> Project:
    q = select(Project).where(Project.id == parse_id(project_id, "프로젝트"), Project.user_id == user.id)
    if lock:
        q = q.with_for_update()
    p = db.scalar(q)
    # 다른 사용자 프로젝트는 존재 여부도 노출하지 않는다 (404).
    if not p:
        raise not_found("프로젝트")
    return p


def own_job(db: Session, user: User, analysis_id: str) -> AnalysisJob:
    j = db.scalar(select(AnalysisJob).join(Project).where(AnalysisJob.id == parse_id(analysis_id, "분석"), Project.user_id == user.id))
    if not j:
        raise not_found("분석")
    return j


def own_issue(db: Session, user: User, issue_id: str) -> AnalysisResult:
    r = db.scalar(
        select(AnalysisResult)
        .join(AnalysisJob, AnalysisResult.job_id == AnalysisJob.id)
        .join(Project, AnalysisJob.project_id == Project.id)
        .where(AnalysisResult.id == parse_id(issue_id, "이슈"), Project.user_id == user.id)
    )
    if not r:
        raise not_found("이슈")
    return r


def client_info(request: Request) -> tuple[str | None, str | None]:
    ip = request.client.host if request.client else None
    ua = (request.headers.get("user-agent") or "")[:255] or None
    return ip, ua
