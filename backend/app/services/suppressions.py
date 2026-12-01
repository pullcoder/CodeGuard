"""오탐 기억. 사용자가 오탐으로 표시한 이슈·숨긴 규칙을 프로젝트에 저장해 다음 분석부터 자동 적용한다."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AnalysisJob, AnalysisResult, Suppression


def load(db: Session, project_id: uuid.UUID) -> tuple[set[str], set[str]]:
    rows = db.scalars(select(Suppression).where(Suppression.project_id == project_id)).all()
    return {s.key for s in rows if s.kind == "issue"}, {s.key for s in rows if s.kind == "rule"}


def apply(results: list[AnalysisResult], issue_keys: set[str], rule_keys: set[str]) -> int:
    """열린 이슈 중 기억된 것을 오탐 처리한다. 처리한 수를 돌려준다."""
    n = 0
    for r in results:
        if r.triage != "open":
            continue
        if r.fingerprint in issue_keys:
            r.triage, r.triage_by = "false_positive", "memory"
        elif r.rule_id in rule_keys:
            r.triage, r.triage_by = "false_positive", "rule"
        else:
            continue
        n += 1
    return n


def _upsert(db: Session, project_id: uuid.UUID, kind: str, key: str, r: AnalysisResult) -> Suppression:
    s = db.scalar(select(Suppression).where(Suppression.project_id == project_id, Suppression.kind == kind, Suppression.key == key))
    if s is None:
        s = Suppression(project_id=project_id, kind=kind, key=key, rule_id=r.rule_id, path=r.file.path if kind == "issue" else None, title=r.title)
        db.add(s)
    return s


def remember_issue(db: Session, project_id: uuid.UUID, r: AnalysisResult) -> None:
    _upsert(db, project_id, "issue", r.fingerprint, r)


def forget_issue(db: Session, project_id: uuid.UUID, r: AnalysisResult) -> None:
    s = db.scalar(select(Suppression).where(Suppression.project_id == project_id, Suppression.kind == "issue", Suppression.key == r.fingerprint))
    if s:
        db.delete(s)


def suppress_rule(db: Session, project_id: uuid.UUID, r: AnalysisResult) -> int:
    """규칙을 숨기고, 이 분석에서 같은 규칙의 열린 이슈도 함께 오탐 처리한다."""
    _upsert(db, project_id, "rule", r.rule_id, r)
    n = 0
    for other in db.scalars(select(AnalysisResult).where(AnalysisResult.job_id == r.job_id, AnalysisResult.rule_id == r.rule_id)).unique():
        if other.triage == "open":
            other.triage, other.triage_by = "false_positive", "rule"
            n += 1
    return n


def remove(db: Session, s: Suppression) -> None:
    """기억을 지우고, 이 프로젝트 분석들에서 그 기억으로 처리된 이슈를 다시 연다."""
    jobs = select(AnalysisJob.id).where(AnalysisJob.project_id == s.project_id)
    q = select(AnalysisResult).where(AnalysisResult.job_id.in_(jobs), AnalysisResult.triage == "false_positive")
    if s.kind == "issue":
        q = q.where(AnalysisResult.fingerprint == s.key, AnalysisResult.triage_by.in_(["memory", "user"]))
    else:
        q = q.where(AnalysisResult.rule_id == s.key, AnalysisResult.triage_by == "rule")
    for r in db.scalars(q).unique():
        r.triage, r.triage_by = "open", None
    db.delete(s)
