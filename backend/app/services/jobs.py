"""분석 작업 생성 (일반 실행, 제안 적용 재분석)."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..errors import ApiError
from ..models import AnalysisFile, AnalysisJob, AnalysisResult, FileBlob, Project, SourceFile, utcnow
from ..schemas import RUNNING
from .sources import line_count, store_blob


def ensure_not_running(db: Session, project: Project) -> None:
    if db.scalar(select(AnalysisJob.id).where(AnalysisJob.project_id == project.id, AnalysisJob.status.in_(RUNNING))):
        raise ApiError(409, "ALREADY_RUNNING", "이미 진행 중인 분석이 있습니다.")


def next_number(db: Session, project: Project) -> int:
    return (db.scalar(select(func.max(AnalysisJob.number)).where(AnalysisJob.project_id == project.id)) or 0) + 1


def create_job(db: Session, project: Project, ai_review: bool, generate_tests: bool = False) -> AnalysisJob:
    """project 행은 호출 측에서 FOR UPDATE 로 잠가 동시 생성을 막는다."""
    ensure_not_running(db, project)
    files = db.scalars(select(SourceFile).where(SourceFile.project_id == project.id)).all()
    if not files:
        raise ApiError(409, "NO_SOURCE", "먼저 소스코드를 업로드하세요.")
    job = AnalysisJob(project_id=project.id, number=next_number(db, project), options={"aiReview": ai_review, "generateTests": generate_tests})
    db.add(job)
    db.flush()
    for f in files:
        db.add(AnalysisFile(job_id=job.id, path=f.path, checksum=f.checksum, size=f.size, line_count=f.line_count))
    project.updated_at = utcnow()
    return job


def apply_patch_text(content: str, patch: dict) -> str:
    lines = content.split("\n")
    start, end = patch["line_start"], patch["line_end"]
    if lines[start - 1 : end] != patch["original"]:
        raise ApiError(409, "PATCH_CONFLICT", "원본 코드가 변경되어 제안을 적용할 수 없습니다.")
    lines[start - 1 : end] = patch["replacement"]
    return "\n".join(lines)


def create_reanalysis(db: Session, project: Project, issue: AnalysisResult) -> AnalysisJob:
    """원본 프로젝트 파일은 건드리지 않고, 부모 분석 스냅샷 복사본에 패치를 적용해 새 분석을 만든다."""
    if not issue.review or not issue.review.patch:
        raise ApiError(409, "NO_PATCH", "적용할 수정안이 없습니다.")
    ensure_not_running(db, project)
    parent = db.get(AnalysisJob, issue.job_id)
    assert parent is not None
    target = issue.file
    original = db.get(FileBlob, target.checksum)
    assert original is not None
    patched = apply_patch_text(original.content, issue.review.patch)

    job = AnalysisJob(
        project_id=project.id,
        number=next_number(db, project),
        options=dict(parent.options),
        parent_id=parent.id,
        applied_issue_id=issue.id,
    )
    db.add(job)
    db.flush()
    for f in db.scalars(select(AnalysisFile).where(AnalysisFile.job_id == parent.id)):
        if f.id == target.id:
            checksum, size = store_blob(db, patched)
            db.add(AnalysisFile(job_id=job.id, path=f.path, checksum=checksum, size=size, line_count=line_count(patched)))
        else:
            db.add(AnalysisFile(job_id=job.id, path=f.path, checksum=f.checksum, size=f.size, line_count=f.line_count))
    project.updated_at = utcnow()
    return job
