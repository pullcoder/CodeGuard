"""분석 파이프라인: 전처리 → 정적 분석 → AI 분석 → 저장."""

import hashlib
import logging
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import AiReview, AnalysisFile, AnalysisJob, AnalysisResult, FileBlob, TestCase, utcnow
from ..services.sources import CODE_LANGUAGES, file_language, is_env_secret_file
from . import context, llm, semgrep, summary, testgen
from .masking import MASK
from .testgen import is_test_path

log = logging.getLogger(__name__)


class Cancelled(Exception):
    pass


def fingerprint(rule_id: str, path: str, line_text: str) -> str:
    """재분석 간 같은 이슈를 식별한다. 줄 번호가 아니라 코드 내용 기준."""
    return hashlib.sha256(f"{rule_id}|{path}|{' '.join(line_text.split())}".encode()).hexdigest()


def write_snapshot(db: Session, job: AnalysisJob, job_dir: Path) -> dict[str, tuple[AnalysisFile, str]]:
    src = job_dir / "src"
    files: dict[str, tuple[AnalysisFile, str]] = {}
    for f in db.scalars(select(AnalysisFile).where(AnalysisFile.job_id == job.id)):
        blob = db.get(FileBlob, f.checksum)
        content = blob.content if blob else ""
        target = (src / f.path).resolve()
        # 저장 시 이미 검증했지만, 작업 디렉터리 밖으로 쓰지 않도록 한 번 더 확인한다.
        if not target.is_relative_to(src.resolve()):
            raise ValueError("잘못된 파일 경로")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        files[f.path] = (f, content)
    return files


SEV_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


def dedupe_findings(findings: list[semgrep.Finding]) -> list[semgrep.Finding]:
    """여러 규칙이 같은 위치의 같은 문제(같은 CWE)를 잡으면 가장 심각한 하나만 남긴다."""
    best: dict[tuple, semgrep.Finding] = {}
    out: list[semgrep.Finding] = []
    for fd in findings:
        if not fd.cwe:
            out.append(fd)
            continue
        key = (fd.path, fd.line_start, fd.cwe)
        if key not in best or SEV_RANK[fd.severity] < SEV_RANK[best[key].severity]:
            best[key] = fd
    return out + list(best.values())


Update = Callable[..., None]
"""update(status, **fields): 별도 트랜잭션으로 상태를 기록하고, 취소되었으면 Cancelled 를 던진다."""


def run_job(db: Session, job: AnalysisJob, update: Update) -> None:
    s = get_settings()
    job_dir = s.work_dir / f"job-{job.id.hex}"
    shutil.rmtree(job_dir, ignore_errors=True)
    job_dir.mkdir(parents=True)
    try:
        # 1) 전처리
        update("PREPROCESSING")
        files = write_snapshot(db, job, job_dir)

        # 2) 정적 분석 (격리 실행)
        update("STATIC_ANALYSIS", semgrep_version=semgrep.semgrep_version(), ruleset_version=semgrep.ruleset_version())
        findings = semgrep.run(job_dir)

        results: list[AnalysisResult] = []
        seen: set[str] = set()
        for fd in dedupe_findings(findings):
            if fd.path not in files:
                continue
            f, content = files[fd.path]
            lines = content.split("\n")
            fp = fingerprint(fd.rule_id, fd.path, lines[fd.line_start - 1] if fd.line_start <= len(lines) else "")
            if fp in seen:  # 중복 제거
                continue
            seen.add(fp)
            results.append(
                AnalysisResult(
                    id=uuid.uuid4(),
                    job_id=job.id,
                    file_id=f.id,
                    rule_id=fd.rule_id,
                    source="semgrep",
                    severity=fd.severity,
                    cwe=fd.cwe,
                    title=fd.title,
                    message=fd.message,
                    line_start=fd.line_start,
                    line_end=fd.line_end,
                    fingerprint=fp,
                )
            )
        results.extend(env_file_findings(job, files))

        # 3) AI 분석 (설정된 경우)
        provider = llm.get_provider()
        if job.options.get("aiReview", True) and provider is not None:
            update("AI_ANALYSIS", model_name=provider.model_name)
            path_of = {f.id: f.path for f, _ in files.values()}
            ai_summary = summary.summarize(provider, {p: c for p, (_, c) in files.items()}, [(path_of[r.file_id], r.severity) for r in results])
            results.extend(ai_step(provider, files, results, update))

        else:
            ai_summary = None

        # 4) 테스트 생성·실행 (LLM 필요)
        test_cases: list[TestCase] = []
        coverage: float | None = None
        if job.options.get("generateTests") and provider is not None:
            test_cases, coverage = test_step(provider, job, job_dir, files, results, update)

        # 마지막으로 취소 여부를 잠금 상태에서 확인한 뒤 결과를 저장한다.
        locked = db.get(AnalysisJob, job.id, with_for_update=True, populate_existing=True)
        if locked is None or locked.status == "CANCELLED":
            raise Cancelled()
        db.add_all(results)
        db.add_all(test_cases)
        locked.test_coverage = coverage
        locked.ai_summary = ai_summary
        locked.status = "COMPLETED"
        locked.completed_at = utcnow()
        db.commit()
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


def test_step(
    provider: llm.Provider,
    job: AnalysisJob,
    job_dir: Path,
    files: dict[str, tuple[AnalysisFile, str]],
    results: list[AnalysisResult],
    update: Update,
) -> tuple[list[TestCase], float | None]:
    s = get_settings()
    update("TEST_GENERATION", model_name=provider.model_name)
    index = context.build_index({p: c for p, (_, c) in files.items()})
    by_id = {f.id: f.path for f, _ in files.values()}
    issue_lines: dict[str, set[int]] = {}
    for r in results:
        issue_lines.setdefault(by_id[r.file_id], set()).update(range(r.line_start, r.line_end + 1))
    generated: list[testgen.Generated] = []
    for n, target in enumerate(testgen.select_targets(index, issue_lines, s.testgen_max_functions), start=1):
        update("TEST_GENERATION")  # 취소 확인
        g = testgen.generate(provider, target, n)
        if g:
            generated.append(g)
    if not generated:
        return [], None

    update("TEST_EXECUTION")
    result = testgen.run_tests(job_dir, generated)
    per_file, coverage = testgen.outcomes(result, generated)
    cases = []
    for g in generated:
        o = per_file[g.file_name]
        cases.append(
            TestCase(
                job_id=job.id,
                file_id=files[g.target.path][0].id,
                function=g.target.func.qualname,
                line_start=g.target.func.start,
                line_end=g.target.func.end,
                code=g.code,
                rationale=g.rationale,
                model_name=provider.model_name,
                status=o.status,
                tests_total=o.total,
                tests_passed=o.passed,
                tests_failed=o.failed,
                tests_error=o.errors,
                duration_ms=o.duration_ms,
                coverage=o.coverage,
                output=o.output,
            )
        )
    return cases, coverage


def ai_step(provider: llm.Provider, files: dict[str, tuple[AnalysisFile, str]], results: list[AnalysisResult], update: Update) -> list[AnalysisResult]:
    s = get_settings()
    index = context.build_index({p: c for p, (_, c) in files.items()})
    by_id = {f.id: (f, c) for f, c in files.values()}
    rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}

    for r in sorted(results, key=lambda x: rank[x.severity])[: s.llm_max_reviews]:
        update("AI_ANALYSIS")  # 취소 확인
        f, content = by_id[r.file_id]
        try:
            ctx = context.caller_context(index, f.path, r.line_start) if file_language(f.path) in CODE_LANGUAGES else ""
            rv = llm.review_issue(provider, content, f.path, r.line_start, r.line_end, r.title, r.message, r.rule_id, ctx, file_language(f.path))
        except llm.LLMError as e:
            log.warning("AI 리뷰 실패 (%s): %s", r.rule_id, e)
            continue
        r.review = make_review(rv, provider.model_name)

    extra: list[AnalysisResult] = []
    seen = {r.fingerprint for r in results}
    code_files = [(f, c) for f, c in files.values() if file_language(f.path) in CODE_LANGUAGES and not is_test_path(f.path)]
    hits = {}
    for r in results:
        hits[r.file_id] = hits.get(r.file_id, 0) + 1
    # 정적 분석 결과가 많은 파일 → 진입점 → 다른 파일에서 많이 쓰이는 파일 순으로 본다
    code_files.sort(
        key=lambda fc: (
            -hits.get(fc[0].id, 0),
            -any(fn.is_entrypoint for fn in index.funcs if fn.path == fc[0].path),
            -len(index.importers_of(fc[0].path)),
            fc[0].path,
        )
    )
    for f, content in code_files[: s.llm_max_scan_files]:
        if not content.strip():
            continue
        update("AI_ANALYSIS")
        known = [(r.line_start, r.line_end) for r in results if r.file_id == f.id]
        try:
            ctx = context.file_context(index, f.path) if file_language(f.path) in CODE_LANGUAGES else ""
            found = llm.find_extra(provider, content, f.path, known, ctx, language=file_language(f.path))
        except llm.LLMError as e:
            log.warning("AI 추가 탐지 실패 (%s): %s", f.path, e)
            continue
        lines = content.split("\n")
        for x in found:
            rule = "llm." + hashlib.sha256(x.title.encode()).hexdigest()[:8]
            fp = fingerprint(rule, f.path, lines[x.line_start - 1])
            if fp in seen:
                continue
            seen.add(fp)
            res = AnalysisResult(
                id=uuid.uuid4(),
                job_id=f.job_id,
                file_id=f.id,
                rule_id=rule,
                source="llm",
                severity=x.severity,
                cwe=x.cwe,
                title=x.title,
                message=x.message,
                line_start=x.line_start,
                line_end=x.line_end,
                fingerprint=fp,
            )
            res.review = make_review(x.review, provider.model_name)
            extra.append(res)
    return extra


ENV_RULE = "codeguard.config.env-file-committed"


def env_file_findings(job: AnalysisJob, files: dict[str, tuple[AnalysisFile, str]]) -> list[AnalysisResult]:
    """값이 들어 있는 .env 파일이 소스에 포함되면 경고한다. (값은 수집 단계에서 이미 가려 저장했다.)"""
    out = []
    for path, (f, content) in files.items():
        if not is_env_secret_file(path) or MASK not in content:
            continue
        out.append(
            AnalysisResult(
                id=uuid.uuid4(),
                job_id=job.id,
                file_id=f.id,
                rule_id=ENV_RULE,
                source="semgrep",
                severity="HIGH",
                cwe="CWE-312",
                title="환경 변수 파일(.env)이 포함됨",
                message="비밀값이 들어 있을 수 있는 .env 파일이 소스에 포함되어 있습니다. 저장소에서 제거하고 .gitignore 에 추가한 뒤, "
                "이미 공유되었다면 키를 폐기·재발급하세요. (CodeGuard 는 이 파일의 값을 가려서 저장했습니다.)",
                line_start=1,
                line_end=1,
                fingerprint=fingerprint(ENV_RULE, path, ""),
            )
        )
    return out


def make_review(rv: llm.Review, model: str) -> AiReview:
    return AiReview(
        cause=rv.cause,
        impact=rv.impact,
        condition=rv.condition,
        recommendation=rv.recommendation,
        confidence=rv.confidence,
        model_name=model,
        patch=rv.patch,
        false_positive_likely=rv.false_positive_likely,
    )
