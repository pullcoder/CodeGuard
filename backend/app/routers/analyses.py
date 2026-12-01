from fastapi import APIRouter
from sqlalchemy import select

from ..deps import CurrentUser, Db, own_issue, own_job, own_project, parse_id
from ..errors import ApiError, not_found
from ..models import AnalysisFile, AnalysisJob, AnalysisResult, FileBlob, Suppression, TestCase, utcnow
from ..schemas import RUNNING, AnalysisOptions, AnalysisOut, ComparisonOut, FileContentOut, IssueOut, SourceFileOut, SuppressionOut, TestsOut, TriageRequest
from ..services import suppressions
from ..services.jobs import create_job, create_reanalysis
from ..services.views import analyses_out, file_out, issue_out, tests_out

router = APIRouter(tags=["analyses"])


def one(db: Db, job: AnalysisJob) -> AnalysisOut:
    return analyses_out(db, [job])[0]


def results(db: Db, job: AnalysisJob) -> list[AnalysisResult]:
    return list(db.scalars(select(AnalysisResult).where(AnalysisResult.job_id == job.id)).unique())


@router.get("/projects/{project_id}/analyses")
def list_analyses(project_id: str, user: CurrentUser, db: Db) -> list[AnalysisOut]:
    p = own_project(db, user, project_id)
    jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.project_id == p.id).order_by(AnalysisJob.number.desc())).unique().all()
    return analyses_out(db, list(jobs))


@router.post("/projects/{project_id}/analyses", status_code=201)
def start_analysis(project_id: str, body: AnalysisOptions, user: CurrentUser, db: Db) -> AnalysisOut:
    p = own_project(db, user, project_id, lock=True)
    job = create_job(db, p, body.ai_review, body.generate_tests)
    db.commit()
    return one(db, job)


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: str, user: CurrentUser, db: Db) -> AnalysisOut:
    return one(db, own_job(db, user, analysis_id))


@router.post("/analyses/{analysis_id}/cancel")
def cancel_analysis(analysis_id: str, user: CurrentUser, db: Db) -> AnalysisOut:
    job = own_job(db, user, analysis_id)
    db.refresh(job, with_for_update=True)
    if job.status not in RUNNING:
        raise ApiError(409, "NOT_RUNNING", "진행 중인 분석만 취소할 수 있습니다.")
    job.status = "CANCELLED"
    job.completed_at = utcnow()
    db.commit()
    return one(db, job)


@router.get("/analyses/{analysis_id}/files")
def analysis_files(analysis_id: str, user: CurrentUser, db: Db) -> list[SourceFileOut]:
    job = own_job(db, user, analysis_id)
    return [file_out(f) for f in db.scalars(select(AnalysisFile).where(AnalysisFile.job_id == job.id).order_by(AnalysisFile.path))]


@router.get("/analyses/{analysis_id}/files/{file_id}/content")
def file_content(analysis_id: str, file_id: str, user: CurrentUser, db: Db) -> FileContentOut:
    job = own_job(db, user, analysis_id)
    f = db.scalar(select(AnalysisFile).where(AnalysisFile.job_id == job.id, AnalysisFile.id == parse_id(file_id, "파일")))
    if not f:
        raise not_found("파일")
    blob = db.get(FileBlob, f.checksum)
    return FileContentOut(file_id=str(f.id), path=f.path, content=blob.content if blob else "")


@router.get("/analyses/{analysis_id}/issues")
def list_issues(analysis_id: str, user: CurrentUser, db: Db) -> list[IssueOut]:
    job = own_job(db, user, analysis_id)
    if job.status != "COMPLETED":
        return []
    return [issue_out(r) for r in results(db, job)]


@router.get("/analyses/{analysis_id}/tests")
def list_tests(analysis_id: str, user: CurrentUser, db: Db) -> TestsOut:
    job = own_job(db, user, analysis_id)
    cases = list(db.scalars(select(TestCase).where(TestCase.job_id == job.id)).unique()) if job.status == "COMPLETED" else []
    return tests_out(job, cases)


@router.get("/analyses/{analysis_id}/comparison")
def comparison(analysis_id: str, user: CurrentUser, db: Db) -> ComparisonOut | None:
    job = own_job(db, user, analysis_id)
    if not job.parent_id or job.status != "COMPLETED":
        return None
    parent = db.get(AnalysisJob, job.parent_id)
    if not parent:
        return None
    base, cur = results(db, parent), results(db, job)
    base_fp, cur_fp = {r.fingerprint for r in base}, {r.fingerprint for r in cur}
    return ComparisonOut(
        base_analysis_id=str(parent.id),
        resolved=[issue_out(r) for r in base if r.fingerprint not in cur_fp],
        introduced=[issue_out(r) for r in cur if r.fingerprint not in base_fp],
        unchanged=sum(1 for r in cur if r.fingerprint in base_fp),
    )


@router.patch("/issues/{issue_id}")
def update_triage(issue_id: str, body: TriageRequest, user: CurrentUser, db: Db) -> IssueOut:
    """오탐 표시는 프로젝트에 기억되어 다음 분석부터 같은 이슈가 자동으로 오탐 처리된다."""
    r = own_issue(db, user, issue_id)
    job = db.get(AnalysisJob, r.job_id)
    assert job is not None
    r.triage = body.triage
    if body.triage == "false_positive":
        r.triage_by = "user"
        suppressions.remember_issue(db, job.project_id, r)
    else:
        r.triage_by = None
        suppressions.forget_issue(db, job.project_id, r)
    db.commit()
    return issue_out(r)


@router.post("/issues/{issue_id}/suppress-rule")
def suppress_rule(issue_id: str, user: CurrentUser, db: Db) -> list[IssueOut]:
    """이 프로젝트에서 해당 규칙을 숨긴다. 이 분석의 같은 규칙 이슈도 함께 오탐 처리하고 바뀐 이슈들을 돌려준다."""
    r = own_issue(db, user, issue_id)
    job = db.get(AnalysisJob, r.job_id)
    assert job is not None
    suppressions.suppress_rule(db, job.project_id, r)
    db.commit()
    return [issue_out(x) for x in results(db, job) if x.rule_id == r.rule_id]


@router.get("/projects/{project_id}/suppressions")
def list_suppressions(project_id: str, user: CurrentUser, db: Db) -> list[SuppressionOut]:
    p = own_project(db, user, project_id)
    rows = db.scalars(select(Suppression).where(Suppression.project_id == p.id).order_by(Suppression.created_at.desc()))
    return [SuppressionOut(id=str(s.id), kind=s.kind, rule_id=s.rule_id, path=s.path, title=s.title, created_at=s.created_at) for s in rows]  # type: ignore[arg-type]


@router.delete("/projects/{project_id}/suppressions/{suppression_id}", status_code=204)
def delete_suppression(project_id: str, suppression_id: str, user: CurrentUser, db: Db) -> None:
    p = own_project(db, user, project_id)
    s = db.scalar(select(Suppression).where(Suppression.id == parse_id(suppression_id, "오탐 기억"), Suppression.project_id == p.id))
    if not s:
        raise not_found("오탐 기억")
    suppressions.remove(db, s)
    db.commit()


@router.post("/issues/{issue_id}/apply-suggestion", status_code=201)
def apply_suggestion(issue_id: str, user: CurrentUser, db: Db) -> AnalysisOut:
    r = own_issue(db, user, issue_id)
    job = db.get(AnalysisJob, r.job_id)
    assert job is not None
    p = own_project(db, user, str(job.project_id), lock=True)
    new = create_reanalysis(db, p, r)
    db.commit()
    return one(db, new)
