"""연구 실험 1: 오류 탐지 성능 비교 (기획서 7.3).

같은 라벨 데이터셋에 세 방식을 적용해 Precision / Recall / F1 을 계산한다.
  A. semgrep   : 정적 분석만
  B. llm       : LLM 만 (파일별로 취약점·결함 전체 탐지)
  C. combined  : 정적 분석 + LLM 리뷰(오탐 판단 시 제외) + LLM 추가 탐지 (CodeGuard 방식)

데이터셋 형식: <dataset>/src/ 아래 코드, <dataset>/labels.json
  {"line_tolerance": 2, "labels": [{"path", "line", "cwe", "kind"}], "negatives": [{"path", "line"}]}

실행 예 (docker compose 환경):
  docker compose run --rm -v ./research:/research worker \\
    python -m app.research.evaluate /research/datasets/codeguard-mini --out /research/results
"""

import argparse
import json
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ..analysis import context, llm, semgrep
from ..analysis.pipeline import dedupe_findings
from ..config import get_settings
from ..services.sources import CODE_LANGUAGES, file_language


@dataclass
class Finding:
    path: str
    line_start: int
    line_end: int
    rule: str
    cwe: str | None
    source: str


@dataclass
class ModeResult:
    mode: str
    findings: list[Finding] = field(default_factory=list)
    seconds: float = 0.0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    negatives_flagged: int = 0
    matched_labels: list[int] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def load_dataset(root: Path) -> tuple[dict[str, str], dict]:
    meta = json.loads((root / "labels.json").read_text(encoding="utf-8"))
    src = root / "src"
    files = {p.relative_to(src).as_posix(): p.read_text(encoding="utf-8") for p in sorted(src.rglob("*")) if p.is_file()}
    return files, meta


def hits(f: Finding, path: str, line: int, tol: int) -> bool:
    return f.path == path and f.line_start - tol <= line <= f.line_end + tol


def _rank(f: Finding, lb: dict, already: bool) -> tuple[bool, bool, int]:
    dist = 0 if f.line_start <= lb["line"] <= f.line_end else min(abs(lb["line"] - f.line_start), abs(lb["line"] - f.line_end))
    return (already, (f.cwe or "") != lb.get("cwe"), dist)


def score(result: ModeResult, meta: dict) -> None:
    """탐지 하나는 라벨 하나에만 대응시킨다 (같은 CWE 우선, 그다음 가장 가까운 줄, 아직 안 맞힌 라벨 우선).
    이미 맞힌 라벨을 중복 보고한 탐지는 TP·FP 어느 쪽에도 넣지 않는다. 어떤 라벨에도 맞지 않으면 FP."""
    tol = int(meta.get("line_tolerance", 2))
    labels = meta["labels"]
    matched: set[int] = set()
    fp = 0
    for f in sorted(result.findings, key=lambda x: (x.path, x.line_start)):
        cands = [i for i, lb in enumerate(labels) if hits(f, lb["path"], lb["line"], tol)]
        if not cands:
            fp += 1
            continue

        best = min(cands, key=lambda i, f=f: _rank(f, labels[i], i in matched))
        matched.add(best)
    result.tp = len(matched)
    result.fp = fp
    result.fn = len(labels) - len(matched)
    result.matched_labels = sorted(matched)
    result.negatives_flagged = sum(1 for n in meta.get("negatives", []) if any(hits(f, n["path"], n["line"], 0) for f in result.findings))


def run_semgrep(files: dict[str, str]) -> list[Finding]:
    s = get_settings()
    job_dir = s.work_dir / f"research-{uuid.uuid4().hex[:12]}"
    try:
        for path, content in files.items():
            target = job_dir / "src" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        # 서비스와 같이 같은 위치·같은 CWE 중복을 합친다
        return [Finding(f.path, f.line_start, f.line_end, f.rule_id, f.cwe, "semgrep") for f in dedupe_findings(semgrep.run(job_dir))]
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


def run_llm_only(provider: llm.Provider, files: dict[str, str]) -> list[Finding]:
    index = context.build_index(files)
    out = []
    for path, content in files.items():
        if file_language(path) not in CODE_LANGUAGES or not content.strip():
            continue
        try:
            found = llm.find_extra(provider, content, path, [], context.file_context(index, path), scope="all", language=file_language(path))
        except llm.LLMError:
            continue
        out += [Finding(path, x.line_start, x.line_end, "llm", x.cwe, "llm") for x in found]
    return out


def run_combined(provider: llm.Provider, files: dict[str, str], static: list[Finding]) -> list[Finding]:
    index = context.build_index(files)
    kept: list[Finding] = []
    for f in static:
        content = files[f.path]
        try:
            lang = file_language(f.path)
            ctx = context.caller_context(index, f.path, f.line_start) if lang in CODE_LANGUAGES else ""
            rv = llm.review_issue(provider, content, f.path, f.line_start, f.line_end, f.rule, "", f.rule, ctx, lang)
            if rv.false_positive_likely and rv.confidence in ("medium", "high"):
                continue  # LLM 이 근거를 들어 오탐으로 판단한 정적 분석 결과는 제외 (서비스와 같은 기준)
        except llm.LLMError:
            pass  # 리뷰 실패 시 정적 분석 결과를 그대로 둔다
        kept.append(f)
    for path, content in files.items():
        if file_language(path) not in CODE_LANGUAGES or not content.strip():
            continue
        known = [(f.line_start, f.line_end) for f in static if f.path == path]
        try:
            found = llm.find_extra(provider, content, path, known, context.file_context(index, path), language=file_language(path))
        except llm.LLMError:
            continue
        kept += [Finding(path, x.line_start, x.line_end, "llm", x.cwe, "llm") for x in found]
    return kept


def evaluate(root: Path, modes: list[str], provider: llm.Provider | None) -> tuple[dict, list[ModeResult]]:
    files, meta = load_dataset(root)
    results: list[ModeResult] = []
    static: list[Finding] | None = None
    for mode in modes:
        if mode in ("llm", "combined") and provider is None:
            continue
        r = ModeResult(mode)
        t0 = time.monotonic()
        if mode == "semgrep" or (mode == "combined" and static is None):
            static = run_semgrep(files)
        if mode == "semgrep":
            r.findings = static or []
        elif mode == "llm":
            r.findings = run_llm_only(provider, files)  # type: ignore[arg-type]
        elif mode == "combined":
            r.findings = run_combined(provider, files, static or [])  # type: ignore[arg-type]
        r.seconds = round(time.monotonic() - t0, 1)
        score(r, meta)
        results.append(r)
    return meta, results


def to_markdown(meta: dict, results: list[ModeResult], model: str | None) -> str:
    labels = meta["labels"]
    lines = [
        f"# 실험 1 결과: {meta.get('name', '')} ({datetime.now(UTC):%Y-%m-%d %H:%M} UTC)",
        "",
        f"- 라벨 {len(labels)}개 (보안 {sum(lb.get('kind') == 'security' for lb in labels)} / 논리 {sum(lb.get('kind') == 'logic' for lb in labels)}), "
        f"안전한 유사 코드(negative) {len(meta.get('negatives', []))}개, 줄 허용 오차 ±{meta.get('line_tolerance', 2)}",
        f"- Semgrep {semgrep.semgrep_version()}, 규칙 {semgrep.ruleset_version()}, LLM {model or '없음'}",
        "",
        "| 방식 | TP | FP | FN | Precision | Recall | F1 | negative 오탐 | 시간(s) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    names = {"semgrep": "A. Semgrep", "llm": "B. LLM", "combined": "C. Semgrep + LLM"}
    for r in results:
        lines.append(f"| {names[r.mode]} | {r.tp} | {r.fp} | {r.fn} | {r.precision:.3f} | {r.recall:.3f} | {r.f1:.3f} | {r.negatives_flagged} | {r.seconds} |")
    lines += [
        "",
        "## 라벨별 탐지 여부",
        "",
        "| # | 위치 | CWE | 종류 | " + " | ".join(names[r.mode] for r in results) + " |",
        "|---" * (4 + len(results)) + "|",
    ]
    for i, lb in enumerate(labels):
        marks = " | ".join("✓" if i in r.matched_labels else "" for r in results)
        lines.append(f"| {i + 1} | {lb['path']}:{lb['line']} | {lb.get('cwe', '')} | {lb.get('kind', '')} | {marks} |")
    lines += ["", "> 소규모 자체 제작 데이터셋 결과이며 통계적 일반화에는 한계가 있다. LLM 결과는 실행마다 달라질 수 있으므로 반복 측정을 권장한다."]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="CodeGuard 실험 1: 오류 탐지 성능 비교")
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--modes", default="semgrep,llm,combined")
    ap.add_argument("--out", type=Path, default=None, help="결과(.md, .json)를 저장할 폴더")
    ap.add_argument("--repeat", type=int, default=1, help="LLM 결과 변동 확인용 반복 횟수")
    args = ap.parse_args()

    get_settings().work_dir.mkdir(parents=True, exist_ok=True)
    provider = llm.get_provider()
    model = provider.model_name if provider else None
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    for n in range(args.repeat):
        meta, results = evaluate(args.dataset, modes, provider)
        md = to_markdown(meta, results, model)
        print(md)
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            stamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S}-{n + 1}"
            (args.out / f"exp1-{meta.get('name', 'dataset')}-{stamp}.md").write_text(md, encoding="utf-8")
            data = {
                "dataset": meta.get("name"),
                "model": model,
                "semgrep": semgrep.semgrep_version(),
                "ruleset": semgrep.ruleset_version(),
                "results": [
                    {
                        **{k: v for k, v in asdict(r).items() if k != "findings"},
                        "precision": r.precision,
                        "recall": r.recall,
                        "f1": r.f1,
                        "findings": [asdict(f) for f in r.findings],
                    }
                    for r in results
                ],
            }
            (args.out / f"exp1-{meta.get('name', 'dataset')}-{stamp}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
