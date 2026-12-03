"""연구 실험 2: AI 테스트 생성 성능 (기획서 7.4).

데이터셋의 함수마다 LLM 으로 pytest 를 만들고 격리 샌드박스에서 실행해 다음을 측정한다.
  - 통과율: 원본 코드에서 통과한 테스트 비율
  - 함수 라인 커버리지
  - 변이 점수(mutation score): 함수에 작은 결함(연산자 교체 등)을 넣은 변이체 중 테스트가 실패로 잡아낸 비율

통과율만으로 테스트 품질을 판단하지 않기 위해 변이 점수를 함께 본다.

실행 예 (docker compose 환경, LLM 설정 필요):
  docker compose run --rm -v ./research:/research worker \\
    python -m app.research.testgen_eval /research/datasets/codeguard-mini --out /research/results
"""

import argparse
import ast
import copy
import json
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from ..analysis import context, llm, testgen
from ..config import get_settings
from .evaluate import load_dataset

SWAPS: dict[type, type] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Div,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.And: ast.Or,
    ast.Or: ast.And,
}


def mutants(source: str, func_name: str, limit: int) -> list[tuple[str, str]]:
    """함수 본문의 연산자·비교·상수를 하나씩 바꾼 변이체 (설명, 전체 소스)."""
    tree = ast.parse(source)
    target = next((n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == func_name), None)
    if target is None:
        return []
    sites = []
    for node in ast.walk(target):
        if isinstance(node, ast.BinOp | ast.BoolOp) and type(node.op) in SWAPS:
            sites.append(node)
        elif isinstance(node, ast.Compare) and type(node.ops[0]) in SWAPS:
            sites.append(node)
        elif isinstance(node, ast.Constant) and isinstance(node.value, int | bool):
            sites.append(node)
    out = []
    for site in sites:
        t2 = copy.deepcopy(tree)
        # 같은 위치의 노드를 복사본에서 찾는다
        node2 = [
            n for n in ast.walk(t2) if type(n) is type(site) and getattr(n, "lineno", None) == site.lineno and getattr(n, "col_offset", None) == site.col_offset
        ][0]
        if isinstance(node2, ast.BinOp | ast.BoolOp):
            desc = f"{site.lineno}행 {type(node2.op).__name__} → {SWAPS[type(node2.op)].__name__}"
            node2.op = SWAPS[type(node2.op)]()
        elif isinstance(node2, ast.Compare):
            desc = f"{site.lineno}행 {type(node2.ops[0]).__name__} → {SWAPS[type(node2.ops[0])].__name__}"
            node2.ops[0] = SWAPS[type(node2.ops[0])]()
        else:
            old = node2.value
            node2.value = (not old) if isinstance(old, bool) else old + 1
            desc = f"{site.lineno}행 상수 {old!r} → {node2.value!r}"
        out.append((desc, ast.unparse(t2) + "\n"))
        if len(out) >= limit:
            break
    return out


@dataclass
class FunctionResult:
    function: str
    path: str
    generated: bool
    tests_total: int = 0
    tests_passed: int = 0
    coverage: float | None = None
    mutants: int = 0
    killed: int = 0
    test_code: str = ""  # 생성된 테스트 (실패 원인 판정용)
    failures: list[dict] = field(default_factory=list)  # 원본에서 실패·오류가 난 테스트 {name, outcome, message}

    @property
    def mutation_score(self) -> float | None:
        return round(self.killed / self.mutants, 3) if self.mutants else None


def _run(files: dict[str, str], gen: list[testgen.Generated]) -> dict | None:
    s = get_settings()
    job_dir = s.work_dir / f"research-tg-{uuid.uuid4().hex[:12]}"
    try:
        for path, content in files.items():
            target = job_dir / "src" / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        return testgen.run_tests(job_dir, gen)
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


def failures(result: dict | None) -> list[dict]:
    """원본에서 통과하지 못한 테스트와 실패 메시지 (사람이 결함 검출 / 잘못된 테스트를 판정하는 근거)."""
    if not result:
        return []
    if "error" in result:
        return [{"name": "(실행 실패)", "outcome": "error", "message": result["error"]}]
    return [{"name": c["name"], "outcome": c["outcome"], "message": c["message"].strip()[-1500:]} for c in result.get("cases", []) if c["outcome"] != "passed"]


def evaluate(root: Path, provider: llm.Provider, max_functions: int, max_mutants: int) -> list[FunctionResult]:
    files, _ = load_dataset(root)
    index = context.build_index(files)
    results = []
    # 변이 연산자가 Python 문법 기준이라 실험 2 는 pytest 대상만 측정한다
    targets = [t for t in testgen.select_targets(index, {}, 10_000) if t.framework == "pytest"][:max_functions]
    for n, target in enumerate(targets, start=1):
        g = testgen.generate(provider, target, n)
        fr = FunctionResult(target.func.qualname, target.path, g is not None)
        results.append(fr)
        if g is None:
            continue
        fr.test_code = g.code
        base = _run(files, [g])
        outcome, _ = testgen.outcomes(base, [g])
        o = outcome[g.file_name]
        fr.tests_total, fr.tests_passed, fr.coverage = o.total, o.passed, o.coverage
        fr.failures = failures(base)
        if o.total == 0 or o.passed == 0:
            continue  # 원본에서 하나도 통과하지 못한 테스트는 변이 판정이 무의미
        for _desc, mutated in mutants(files[target.path], target.func.name, max_mutants):
            res = _run({**files, target.path: mutated}, [g])
            mo, _ = testgen.outcomes(res, [g])
            m = mo[g.file_name]
            if m.status == "not_run":
                continue
            fr.mutants += 1
            # 원본에서 통과하던 테스트 중 하나라도 실패·오류가 나면 변이체를 잡은 것
            if m.passed < o.passed:
                fr.killed += 1
    return results


def to_markdown(name: str, model: str, results: list[FunctionResult]) -> str:
    gen = [r for r in results if r.generated]
    total = sum(r.tests_total for r in gen)
    passed = sum(r.tests_passed for r in gen)
    muts = sum(r.mutants for r in gen)
    killed = sum(r.killed for r in gen)
    covs = [r.coverage for r in gen if r.coverage is not None]
    lines = [
        f"# 실험 2 결과: {name} ({datetime.now(UTC):%Y-%m-%d %H:%M} UTC)",
        "",
        f"- LLM {model}, 대상 함수 {len(results)}개 중 테스트 생성 성공 {len(gen)}개",
        f"- 테스트 통과율 {passed}/{total} ({passed / total:.1%})" if total else "- 실행된 테스트 없음",
        f"- 평균 함수 라인 커버리지 {sum(covs) / len(covs):.1f}%" if covs else "- 커버리지 측정 불가",
        f"- 변이 점수 {killed}/{muts} ({killed / muts:.1%})" if muts else "- 변이 테스트 없음",
        "",
        "| 함수 | 생성 | 통과/전체 | 커버리지 | 변이 잡음/전체 | 변이 점수 |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        cov = f"{r.coverage}%" if r.coverage is not None else "—"
        ms = f"{r.mutation_score:.3f}" if r.mutation_score is not None else "—"
        lines.append(f"| `{r.path}:{r.function}` | {'✓' if r.generated else '✗'} | {r.tests_passed}/{r.tests_total} | {cov} | {r.killed}/{r.mutants} | {ms} |")
    lines += [
        "",
        "> 원본에서 실패한 테스트는 함수 결함을 드러냈을 수도, 테스트가 틀렸을 수도 있다(데이터셋에는 일부러 넣은 결함이 있다). "
        "변이 점수는 원본에서 통과한 테스트만으로 계산한다.",
    ]
    failed = [(r, f) for r in results for f in r.failures]
    if failed:
        lines += [
            "",
            "## 실패 테스트 판정",
            "",
            "판정 칸에 `결함 검출`(데이터셋에 넣은 결함을 드러냄) 또는 `잘못된 테스트`(기댓값·사용법 오류)를 적는다. "
            "전체 메시지와 생성된 테스트 코드는 같은 이름의 .json 에 있다.",
            "",
            "| 함수 | 테스트 | 결과 | 메시지 | 판정 |",
            "|---|---|---|---|---|",
        ]
        for r, f in failed:
            lines.append(f"| `{r.function}` | `{f['name']}` | {f['outcome']} | {_cell(_key_line(f['message']))} | |")
    return "\n".join(lines) + "\n"


def _key_line(message: str) -> str:
    """pytest 메시지에서 판정에 가장 도움이 되는 줄: 첫 `E ` 줄(실패한 assert·예외), 없으면 첫 줄.
    뒤쪽 `E ` 줄은 "Use -v to get more diff" 같은 부가 설명이다."""
    rows = [x.strip() for x in message.splitlines() if x.strip()]
    errs = [x[1:].strip() for x in rows if x.startswith("E ") and x[1:].strip()]
    return (errs[0] if errs else rows[0] if rows else "")[:160]


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("`", "'")


def main() -> None:
    ap = argparse.ArgumentParser(description="CodeGuard 실험 2: AI 테스트 생성 성능")
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--max-functions", type=int, default=12)
    ap.add_argument("--max-mutants", type=int, default=5)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    provider = llm.get_provider()
    if provider is None:
        raise SystemExit("LLM 이 설정되지 않았습니다 (CG_LLM_PROVIDER, CG_LLM_MODEL).")
    if get_settings().sandbox_mode != "docker":
        raise SystemExit("테스트 실행은 docker 샌드박스 모드에서만 가능합니다.")
    get_settings().work_dir.mkdir(parents=True, exist_ok=True)
    _, meta = load_dataset(args.dataset)
    results = evaluate(args.dataset, provider, args.max_functions, args.max_mutants)
    md = to_markdown(meta.get("name", "dataset"), provider.model_name, results)
    print(md)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        stamp = f"{datetime.now(UTC):%Y%m%d-%H%M%S}"
        (args.out / f"exp2-{meta.get('name', 'dataset')}-{stamp}.md").write_text(md, encoding="utf-8")
        data = [{**asdict(r), "mutation_score": r.mutation_score} for r in results]
        (args.out / f"exp2-{meta.get('name', 'dataset')}-{stamp}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
