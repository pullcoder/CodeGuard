"""AI 테스트 코드 생성과 격리 실행.

1. 대상 함수 선택: 모듈 최상위 함수 중 이슈가 있는 함수 우선, 테스트·진입점(라우트) 제외
2. LLM 으로 함수별 pytest 파일 생성 (민감정보 마스킹, 문법·형식 검증)
3. 테스트 러너 샌드박스 컨테이너에서 실행 (네트워크 차단·읽기 전용·자원 제한).
   설치되지 않은 의존성은 러너가 가짜 모듈로 대체하고, 대체 목록을 결과에 남긴다.
4. junit 결과와 coverage 를 함수별로 집계

생성 코드는 신뢰하지 않는다. 호스트에서 실행하지 않으며, docker 샌드박스가 없으면 실행하지 않는다.
"""

import ast
import json
import logging
import secrets
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from ..config import get_settings
from . import context, llm
from .masking import MASK, mask
from .semgrep import container_command

log = logging.getLogger(__name__)

RESULT_MARK = "@@CG_RESULT@@"
MAX_CODE_BYTES = 20_000


@dataclass
class Target:
    path: str
    module: str
    func: context.Func
    source: str


@dataclass
class Generated:
    target: Target
    code: str
    rationale: str
    file_name: str


@dataclass
class Outcome:
    status: str  # passed | failed | error | not_run
    total: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    duration_ms: int = 0
    coverage: float | None = None
    output: str = ""


class TestCodeIn(BaseModel):
    code: str = Field(min_length=10, max_length=MAX_CODE_BYTES)
    rationale: str = Field(default="", max_length=1000)


def is_test_path(path: str) -> bool:
    parts = path.split("/")
    return "tests" in parts[:-1] or "test" in parts[:-1] or parts[-1].startswith("test_") or parts[-1].endswith("_test.py") or parts[-1] == "conftest.py"


def select_targets(index: context.ProjectIndex, issue_lines: dict[str, set[int]], limit: int) -> list[Target]:
    cands = []
    for f in index.funcs:
        if not f.path.endswith(".py") or "." in f.qualname or f.name.startswith("__") or f.is_entrypoint or f.decorators or is_test_path(f.path):
            continue  # 메서드·매직 메서드·라우트·데코레이터 함수·테스트는 제외 (단독 호출이 어려움)
        lines = index.files[f.path]
        source = "\n".join(lines[f.start - 1 : f.end])
        if len(source) > 6000:
            continue
        hits = sum(1 for n in issue_lines.get(f.path, ()) if f.start <= n <= f.end)
        cands.append((hits, f.end - f.start, Target(f.path, context.module_name(f.path), f, source)))
    # 이슈가 있는 함수 → 본문이 긴 함수 순
    cands.sort(key=lambda c: (-c[0], -c[1], c[2].path, c[2].func.start))
    return [c[2] for c in cands[:limit]]


PROMPT = """다음 Python 함수에 대한 pytest 테스트 파일을 작성하라.

모듈: {module}
함수: {name} ({path}:{start}-{end}행)
{fenced}

규칙:
- `from {module} import {name}` 로 가져온다. 파일 하나로 완결되어야 한다.
- 정상 입력, 경계값, 예외 상황을 각각 포함한다. 테스트는 최대 8개.
- 표준 라이브러리와 pytest 만 사용한다. 외부 패키지·DB·네트워크·파일 쓰기가 필요하면 unittest.mock 또는 monkeypatch 로 대체한다.
- 함수에 버그가 있으면, 버그를 그대로 통과시키지 말고 기대해야 할 올바른 동작을 테스트한다.
- ***MASKED*** 값은 사용하지 않는다.

JSON 하나만 출력: {{"code": "테스트 파일 전체 코드", "rationale": "어떤 경우를 왜 테스트했는지 1~3문장"}}"""


def validate_test_code(code: str, target: Target) -> str | None:
    """문제 있으면 사유를, 정상이면 None."""
    if MASK in code:
        return "마스킹 값 포함"
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "문법 오류"
    if not any(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name.startswith("test") for n in ast.walk(tree)):
        return "테스트 함수 없음"
    if target.func.name not in code:
        return "대상 함수를 사용하지 않음"
    return None


def generate(provider: llm.Provider, target: Target, index_no: int) -> Generated | None:
    nonce = secrets.token_hex(6)
    masked = mask(target.source)
    user = PROMPT.format(
        module=target.module,
        name=target.func.name,
        path=target.path,
        start=target.func.start,
        end=target.func.end,
        fenced=llm.fenced(masked, nonce),
    )
    system = llm.SYSTEM.replace("NONCE", nonce)
    for _ in range(2):  # 형식·문법 오류면 한 번 더
        try:
            data = TestCodeIn.model_validate(provider.complete_json(system, user))
        except Exception as e:  # noqa: BLE001 - LLMError, ValidationError
            log.warning("테스트 생성 실패 (%s): %s", target.func.qualname, type(e).__name__)
            continue
        code = data.code.replace("\r\n", "\n").strip() + "\n"
        reason = validate_test_code(code, target)
        if reason is None:
            return Generated(target, code, data.rationale.strip(), f"test_cg_{index_no}.py")
        log.warning("테스트 코드 거부 (%s): %s", target.func.qualname, reason)
    return None


def run_tests(job_dir: Path, generated: list[Generated]) -> dict | None:
    """테스트 러너 샌드박스에서 실행. docker 샌드박스가 아니면 실행하지 않는다 (None)."""
    s = get_settings()
    if s.sandbox_mode != "docker" or not generated:
        return None
    tests = job_dir / "tests"
    shutil.rmtree(tests, ignore_errors=True)
    tests.mkdir(parents=True)
    for g in generated:
        (tests / g.file_name).write_text(g.code, encoding="utf-8")
    for p in [job_dir, *job_dir.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)
    name = f"cg-test-{uuid.uuid4().hex[:12]}"
    cmd = container_command(job_dir, name, s.testrunner_image, [], {"CG_TIMEOUT": str(max(30, s.testrunner_timeout - 20))})
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=s.testrunner_timeout, check=False)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        return {"error": "테스트 실행 시간이 초과되었습니다."}
    except FileNotFoundError:
        return {"error": "테스트 실행 환경(docker)을 찾을 수 없습니다."}
    line = next((x for x in proc.stdout.splitlines() if x.startswith(RESULT_MARK)), None)
    if line is None:
        log.warning("테스트 러너 출력 없음 (exit=%s): %s", proc.returncode, proc.stderr[-500:])
        return {"error": "테스트 러너를 실행하지 못했습니다."}
    try:
        return json.loads(line[len(RESULT_MARK) :])
    except json.JSONDecodeError:
        return {"error": "테스트 결과를 해석할 수 없습니다."}


def function_coverage(cov: dict, target: Target) -> float | None:
    data = cov.get(target.path)
    if not data:
        return None
    body = range(target.func.start, target.func.end + 1)
    executed = {n for n in data["executed"] if n in body}
    missing = {n for n in data["missing"] if n in body}
    total = len(executed) + len(missing)
    return round(len(executed) / total * 100, 1) if total else None


def outcomes(result: dict | None, generated: list[Generated]) -> tuple[dict[str, Outcome], float | None]:
    """파일별 결과와 대상 파일 전체 커버리지(%)."""
    if result is None:
        reason = "docker 샌드박스 모드에서만 테스트를 실행합니다." if get_settings().sandbox_mode != "docker" else ""
        return {g.file_name: Outcome("not_run", output=reason) for g in generated}, None
    if "error" in result:
        return {g.file_name: Outcome("not_run", output=result["error"]) for g in generated}, None

    out: dict[str, Outcome] = {}
    for g in generated:
        cases = [c for c in result.get("cases", []) if c["file"].removesuffix(".py").endswith(g.file_name.removesuffix(".py"))]
        o = Outcome("not_run")
        o.total = len(cases)
        o.passed = sum(c["outcome"] == "passed" for c in cases)
        o.failed = sum(c["outcome"] == "failed" for c in cases)
        o.errors = sum(c["outcome"] == "error" for c in cases)
        o.duration_ms = int(sum(c["time"] for c in cases) * 1000)
        o.status = "error" if o.errors or not cases else "failed" if o.failed else "passed"
        if not cases:
            o.output = "실행된 테스트가 없습니다."
        o.output = "\n\n".join(f"[{c['outcome']}] {c['name']}\n{c['message'].strip()}" for c in cases if c["outcome"] != "passed")[-4000:] or o.output
        o.coverage = function_coverage(result.get("coverage", {}), g.target)
        out[g.file_name] = o

    stubs = result.get("stubs") or []
    if stubs:
        note = f"설치되지 않은 의존성은 가짜 모듈(MagicMock)로 대체해 실행했습니다: {', '.join(stubs[:20])}"
        for o in out.values():
            o.output = (note + ("\n\n" + o.output if o.output else ""))[-4000:]

    files = {g.target.path for g in generated}
    executed = sum(len(d["executed"]) for p, d in result.get("coverage", {}).items() if p in files)
    missing = sum(len(d["missing"]) for p, d in result.get("coverage", {}).items() if p in files)
    total_cov = round(executed / (executed + missing) * 100, 1) if executed + missing else None
    return out, total_cov
