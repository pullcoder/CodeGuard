"""DB 모델 → API 응답 변환."""

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AnalysisFile, AnalysisJob, AnalysisResult, Project, SourceFile, TestCase
from ..schemas import (
    SEVERITIES,
    AiReviewOut,
    AiSummaryOut,
    AnalysisOptions,
    AnalysisOut,
    AnalysisSummary,
    DepScanOut,
    IssueOut,
    LanguageStat,
    Patch,
    ProjectOut,
    SourceFileOut,
    TestCaseOut,
    TestsOut,
    TestSummaryOut,
    ToolVersions,
)
from .sources import ANALYZED_LANGUAGES, file_language, is_analyzed


def zero_counts() -> dict[str, int]:
    return {s: 0 for s in SEVERITIES}


def job_stats(db: Session, job_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    stats: dict[uuid.UUID, dict] = defaultdict(lambda: {"sev": zero_counts(), "src": {"semgrep": 0, "llm": 0, "osv": 0}, "total": 0, "files": 0, "fp": 0})
    if not job_ids:
        return stats
    rows = db.execute(
        select(AnalysisResult.job_id, AnalysisResult.severity, AnalysisResult.source, AnalysisResult.triage, func.count())
        .where(AnalysisResult.job_id.in_(job_ids))
        .group_by(AnalysisResult.job_id, AnalysisResult.severity, AnalysisResult.source, AnalysisResult.triage)
    )
    for job_id, sev, src, triage, n in rows:
        st = stats[job_id]
        if triage != "open":  # 요약 수치는 오탐을 뺀 열린 이슈만 센다
            st["fp"] += n
            continue
        st["sev"][sev] += n
        st["src"][src] += n
        st["total"] += n
    langs: dict[uuid.UUID, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for job_id, path in db.execute(select(AnalysisFile.job_id, AnalysisFile.path).where(AnalysisFile.job_id.in_(job_ids))):
        stats[job_id]["files"] += 1
        langs[job_id][file_language(path)] += 1
    for job_id, counts in langs.items():
        stats[job_id]["langs"] = sorted(
            (LanguageStat(language=k, files=v, analyzed=k in ANALYZED_LANGUAGES) for k, v in counts.items()),
            key=lambda x: (not x.analyzed, -x.files, x.language),
        )
    return stats


def analysis_out(job: AnalysisJob, st: dict) -> AnalysisOut:
    duration = int((job.completed_at - job.created_at).total_seconds() * 1000) if job.completed_at else None
    done = job.status == "COMPLETED"
    return AnalysisOut(
        id=str(job.id),
        project_id=str(job.project_id),
        number=job.number,
        status=job.status,  # type: ignore[arg-type]
        options=AnalysisOptions(ai_review=bool(job.options.get("aiReview", True)), generate_tests=bool(job.options.get("generateTests", False))),
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        duration_ms=duration,
        severity_counts=st["sev"] if done else zero_counts(),
        issue_count=st["total"] if done else 0,
        false_positive_count=st["fp"] if done else 0,
        source_counts=st["src"] if done else {"semgrep": 0, "llm": 0, "osv": 0},
        file_count=st["files"],
        languages=st.get("langs", []),
        ai_summary=AiSummaryOut.model_validate(job.ai_summary) if done and job.ai_summary else None,
        tool_versions=ToolVersions(semgrep=job.semgrep_version, ruleset=job.ruleset_version, model=job.model_name),
        error=job.error,
        test_coverage=job.test_coverage,
        dep_scan=DepScanOut.model_validate(job.dep_scan) if done and job.dep_scan else None,
        parent_analysis_id=str(job.parent_id) if job.parent_id else None,
        applied_issue_id=str(job.applied_issue_id) if job.applied_issue_id else None,
    )


def analyses_out(db: Session, jobs: list[AnalysisJob]) -> list[AnalysisOut]:
    stats = job_stats(db, [j.id for j in jobs])
    return [analysis_out(j, stats[j.id]) for j in jobs]


def projects_out(db: Session, projects: list[Project]) -> list[ProjectOut]:
    ids = [p.id for p in projects]
    fstats = {
        pid: (n, lines or 0)
        for pid, n, lines in db.execute(
            select(SourceFile.project_id, func.count(), func.sum(SourceFile.line_count)).where(SourceFile.project_id.in_(ids)).group_by(SourceFile.project_id)
        )
    }
    latest_sub = (
        select(AnalysisJob.project_id, func.max(AnalysisJob.number).label("n"))
        .where(AnalysisJob.project_id.in_(ids))
        .group_by(AnalysisJob.project_id)
        .subquery()
    )
    latest = db.scalars(
        select(AnalysisJob).join(latest_sub, (AnalysisJob.project_id == latest_sub.c.project_id) & (AnalysisJob.number == latest_sub.c.n))
    ).all()
    stats = job_stats(db, [j.id for j in latest])
    by_project = {j.project_id: j for j in latest}

    out = []
    for p in projects:
        j = by_project.get(p.id)
        summary = None
        if j:
            a = analysis_out(j, stats[j.id])
            summary = AnalysisSummary(
                id=a.id, number=a.number, status=a.status, created_at=a.created_at, severity_counts=a.severity_counts, issue_count=a.issue_count
            )
        source = None
        if p.source_type == "zip":
            source = {"type": "zip", "fileName": p.source_name}
        elif p.source_type == "github":
            source = {"type": "github", "url": p.source_name, "commit": p.source_commit or ""}
        n, lines = fstats.get(p.id, (0, 0))
        out.append(
            ProjectOut(
                id=str(p.id),
                name=p.name,
                description=p.description,
                source=source,
                file_count=n,
                line_count=lines,
                created_at=p.created_at,
                updated_at=p.updated_at,
                latest_analysis=summary,
            )
        )
    return out


def file_out(f: SourceFile | AnalysisFile) -> SourceFileOut:
    return SourceFileOut(
        id=str(f.id), path=f.path, language=file_language(f.path), analyzed=is_analyzed(f.path), checksum=f.checksum, size=f.size, line_count=f.line_count
    )


def issue_out(r: AnalysisResult) -> IssueOut:
    review = None
    if r.review:
        rv = r.review
        review = AiReviewOut(
            cause=rv.cause,
            impact=rv.impact,
            condition=rv.condition,
            recommendation=rv.recommendation,
            confidence=rv.confidence,  # type: ignore[arg-type]
            model_name=rv.model_name,
            patch=Patch.model_validate(rv.patch) if rv.patch else None,
            false_positive_likely=rv.false_positive_likely,
        )
    return IssueOut(
        id=str(r.id),
        analysis_id=str(r.job_id),
        file_id=str(r.file_id),
        path=r.file.path,
        rule_id=r.rule_id,
        source=r.source,  # type: ignore[arg-type]
        severity=r.severity,  # type: ignore[arg-type]
        cwe=r.cwe,
        title=r.title,
        message=r.message,
        line_start=r.line_start,
        line_end=r.line_end,
        fingerprint=r.fingerprint,
        triage=r.triage,  # type: ignore[arg-type]
        triage_by=r.triage_by,  # type: ignore[arg-type]
        ai_review=review,
    )


def tests_out(job: AnalysisJob, cases: list[TestCase]) -> TestsOut:
    outs = [
        TestCaseOut(
            id=str(c.id),
            analysis_id=str(c.job_id),
            file_id=str(c.file_id),
            path=c.file.path,
            function=c.function,
            line_start=c.line_start,
            line_end=c.line_end,
            framework=c.framework,
            code=c.code,
            rationale=c.rationale,
            model_name=c.model_name,
            status=c.status,  # type: ignore[arg-type]
            tests_total=c.tests_total,
            tests_passed=c.tests_passed,
            tests_failed=c.tests_failed,
            tests_error=c.tests_error,
            duration_ms=c.duration_ms,
            coverage=c.coverage,
            output=c.output,
        )
        for c in sorted(cases, key=lambda c: (c.file.path, c.line_start))
    ]
    summary = TestSummaryOut(
        generated=len(outs),
        passed=sum(c.status == "passed" for c in outs),
        failed=sum(c.status == "failed" for c in outs),
        error=sum(c.status == "error" for c in outs),
        not_run=sum(c.status == "not_run" for c in outs),
        tests_total=sum(c.tests_total for c in outs),
        tests_passed=sum(c.tests_passed for c in outs),
        coverage=job.test_coverage,
    )
    return TestsOut(summary=summary, cases=outs)
