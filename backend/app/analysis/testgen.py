"""AI 테스트 코드 생성과 격리 실행.

1. 대상 선택: Python 모듈 최상위 함수와 최상위 클래스의 공개 메서드, JavaScript/TypeScript 의 export 된 함수.
   이슈가 있는 것 우선, 테스트·진입점(라우트) 제외
2. LLM 으로 함수별 테스트 파일 생성 (Python: pytest, JS/TS: Jest. 민감정보 마스킹, 형식 검증)
3. 테스트 러너 샌드박스 컨테이너에서 실행 (네트워크 차단·읽기 전용·자원 제한).
   설치되지 않은 의존성은 러너가 가짜 모듈로 대체하고, 대체 목록을 결과에 남긴다.
4. junit 결과와 coverage 를 함수별로 집계

생성 코드는 신뢰하지 않는다. 호스트에서 실행하지 않으며, docker 샌드박스가 없으면 실행하지 않는다.
"""

import ast
import json
import logging
import re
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
    cls: str | None = None  # 메서드면 클래스 이름
    class_context: str = ""  # 클래스 선언부·__init__ (인스턴스 생성 방법을 알려주기 위해)
    framework: str = "pytest"  # pytest | jest
    import_line: str = ""  # Jest: 테스트에서 대상 함수를 가져오는 문장
    exported: str = ""  # Jest: export 된 이름
    import_root: str = ""  # pytest: 모듈을 가져올 기준 폴더 (프로젝트 루트 기준, 빈 값이면 루트)


def python_import(path: str, paths: set[str] | dict) -> tuple[str, str]:
    """테스트에서 대상 파일을 가져올 (모듈 이름, 기준 폴더).
    패키지(__init__.py 가 있는 폴더) 안의 파일은 가장 바깥 패키지의 부모 폴더를 기준으로 한다. 코드가 스스로를
    가져오는 방식과 같고, 상위 폴더 이름이 설치된 모듈(예: `py`, `test`)과 겹쳐도 깨지지 않는다.
    패키지가 아니면 프로젝트 루트 기준 경로 이름을 그대로 쓴다(네임스페이스 패키지)."""
    parts = path.split("/")[:-1]
    i = len(parts)
    while i > 0 and "/".join(parts[:i]) + "/__init__.py" in paths:
        i -= 1
    if i == len(parts):
        return context.module_name(path), ""
    root = "/".join(parts[:i])
    rel = path[len(root) + 1 :] if root else path
    return context.module_name(rel), root


JS_EXTENSIONS = (".js", ".mjs", ".cjs", ".ts")


def is_js_target_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return name.endswith(JS_EXTENSIONS) and not name.endswith((".d.ts", ".min.js")) and ".config." not in name


def _js_exports(content: str) -> dict[str, tuple[str, str]]:
    """로컬 이름 → (export 이름, 방식). 방식: esm | cjs | cjs-default"""
    out: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r"^\s*export\s+(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)", content, re.M):
        out[m.group(1)] = (m.group(1), "esm")
    for m in re.finditer(r"^\s*export\s+(?:const|let|var)\s+([A-Za-z_$][\w$]*)", content, re.M):
        out[m.group(1)] = (m.group(1), "esm")
    for m in re.finditer(r"^\s*export\s*\{([^}]*)\}", content, re.M):
        for part in m.group(1).split(","):
            bits = part.strip().split(" as ")
            if bits[0].strip():
                local = bits[0].strip()
                out[local] = (bits[-1].strip(), "esm")
    for m in re.finditer(r"module\.exports\s*=\s*\{([^}]*)\}", content):
        for part in m.group(1).split(","):
            bits = [b.strip() for b in part.split(":")]
            if len(bits) == 1 and re.fullmatch(r"[A-Za-z_$][\w$]*", bits[0]):
                out[bits[0]] = (bits[0], "cjs")
            elif len(bits) == 2 and re.fullmatch(r"[A-Za-z_$][\w$]*", bits[1]):
                out[bits[1]] = (bits[0].strip("'\""), "cjs")
    for m in re.finditer(r"(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=\s*([A-Za-z_$][\w$]*)?", content):
        local = m.group(2) if m.group(2) not in (None, "function", "async", "class", "new") else m.group(1)
        out[local] = (m.group(1), "cjs")
    m = re.search(r"module\.exports\s*=\s*([A-Za-z_$][\w$]*)\s*;?\s*$", content, re.M)
    if m:
        out[m.group(1)] = (m.group(1), "cjs-default")
    return out


def _js_import(path: str, exported: str, style: str) -> str:
    spec = "@src/" + re.sub(r"\.(m|c)?[jt]s$", "", path)
    if style == "esm":
        return f"import {{ {exported} }} from '{spec}'"
    if style == "cjs-default":
        return f"const {exported} = require('{spec}')"
    return f"const {{ {exported} }} = require('{spec}')"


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
    name = parts[-1]
    return (
        any(p in ("tests", "test", "__tests__", "spec") for p in parts[:-1])
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
        or re.search(r"\.(test|spec)\.[cm]?[jt]sx?$", name) is not None
    )


METHOD_DECORATORS = {"staticmethod", "classmethod"}
MAX_CLASS_CONTEXT = 3000


@dataclass
class _Members:
    funcs: set[str]  # 모듈 최상위 함수 이름
    classes: dict[str, ast.ClassDef]  # 모듈 최상위 클래스


def _members(lines: list[str]) -> _Members:
    try:
        tree = ast.parse("\n".join(lines))
    except SyntaxError:
        return _Members(set(), {})
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
    classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
    return _Members(funcs, classes)


def class_context(lines: list[str], node: ast.ClassDef) -> str:
    """클래스 선언부(첫 메서드 전까지)와 __init__ 만 잘라 보여준다."""
    methods = [n for n in node.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    head_end = (methods[0].lineno - 1 if methods else node.end_lineno) or node.lineno
    if methods and methods[0].decorator_list:
        head_end = methods[0].decorator_list[0].lineno - 1
    parts = ["\n".join(lines[node.lineno - 1 : head_end]).rstrip()]
    init = next((m for m in methods if m.name == "__init__"), None)
    if init:
        start = init.decorator_list[0].lineno if init.decorator_list else init.lineno
        parts.append("\n".join(lines[start - 1 : init.end_lineno]))
    text = "\n".join(p for p in parts if p)
    return text[:MAX_CLASS_CONTEXT]


def select_targets(index: context.ProjectIndex, issue_lines: dict[str, set[int]], limit: int) -> list[Target]:
    cands = []
    members: dict[str, _Members] = {}
    js_exports: dict[str, dict[str, tuple[str, str]]] = {}
    for f in index.funcs:
        if f.name.startswith("_") or f.is_entrypoint or is_test_path(f.path):
            continue  # 비공개·매직 메서드·라우트·테스트는 제외
        lines = index.files[f.path]
        if is_js_target_file(f.path):
            if f.path not in js_exports:
                js_exports[f.path] = _js_exports("\n".join(lines))
            exp = js_exports[f.path].get(f.name)
            if exp is None or "." in f.qualname or f.decorators:
                continue  # export 되지 않은 함수는 테스트에서 가져올 수 없다
            source = "\n".join(lines[f.start - 1 : f.end])
            if len(source) > 6000:
                continue
            hits = sum(1 for n in issue_lines.get(f.path, ()) if f.start <= n <= f.end)
            t = Target(f.path, "@src/" + f.path, f, source, framework="jest", import_line=_js_import(f.path, exp[0], exp[1]), exported=exp[0])
            cands.append((hits, False, f.end - f.start, t))
            continue
        if not f.path.endswith(".py"):
            continue
        if f.path not in members:
            members[f.path] = _members(lines)
        m = members[f.path]
        parts = f.qualname.split(".")
        if len(parts) == 1:
            if f.decorators or f.name not in m.funcs:
                continue  # 데코레이터 함수·중첩 함수는 단독 호출이 어려움
            cls, ctx = None, ""
        elif len(parts) == 2 and parts[0] in m.classes:
            node = m.classes[parts[0]]
            own = next((n for n in node.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name == f.name and n.lineno <= f.start), None)
            if own is None or any(d.split("(")[0].rsplit(".", 1)[-1] not in METHOD_DECORATORS for d in f.decorators):
                continue  # property·라우트 등 다른 데코레이터가 붙은 메서드는 제외
            cls, ctx = parts[0], class_context(lines, node)
        else:
            continue  # 중첩 클래스
        source = "\n".join(lines[f.start - 1 : f.end])
        if len(source) > 6000:
            continue
        hits = sum(1 for n in issue_lines.get(f.path, ()) if f.start <= n <= f.end)
        module, root = python_import(f.path, index.files)
        cands.append((hits, cls is not None, f.end - f.start, Target(f.path, module, f, source, cls, ctx, import_root=root)))
    # 이슈가 있는 것 → 함수 → 본문이 긴 것 순
    cands.sort(key=lambda c: (-c[0], c[1], -c[2], c[3].path, c[3].func.start))
    return [c[3] for c in cands[:limit]]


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

METHOD_PROMPT = """다음 Python 클래스 메서드에 대한 pytest 테스트 파일을 작성하라.

모듈: {module}
클래스: {cls}
메서드: {name} ({path}:{start}-{end}행)

클래스 선언부와 생성자:
{class_fenced}

메서드:
{fenced}

규칙:
- `from {module} import {cls}` 로 가져온다. 파일 하나로 완결되어야 한다.
- 인스턴스는 생성자에 맞는 간단한 값으로 만든다. 생성자가 외부 자원(DB·네트워크·파일)을 받으면 unittest.mock.MagicMock 을 넘긴다.
  staticmethod·classmethod 는 클래스에서 바로 호출한다.
- 정상 입력, 경계값, 예외 상황을 각각 포함한다. 테스트는 최대 8개.
- 표준 라이브러리와 pytest 만 사용한다. 외부 패키지·DB·네트워크·파일 쓰기가 필요하면 unittest.mock 또는 monkeypatch 로 대체한다.
- 메서드에 버그가 있으면, 버그를 그대로 통과시키지 말고 기대해야 할 올바른 동작을 테스트한다.
- ***MASKED*** 값은 사용하지 않는다.

JSON 하나만 출력: {{"code": "테스트 파일 전체 코드", "rationale": "어떤 경우를 왜 테스트했는지 1~3문장"}}"""


JEST_PROMPT = """다음 {language} 함수에 대한 Jest 테스트 파일을 작성하라.

파일: {path} ({start}-{end}행)
함수: {name}
{fenced}

규칙:
- 대상은 정확히 이 문장으로 가져온다: {import_line}
- 파일 하나로 완결되어야 한다. test() 또는 it() 와 expect() 를 사용한다. 테스트는 최대 8개.
- 정상 입력, 경계값, 예외 상황을 각각 포함한다.
- 외부 패키지·DB·네트워크·파일 쓰기·타이머가 필요하면 jest.fn(), jest.mock() 으로 대체한다. 브라우저 DOM 은 없다(node 환경).
- 함수에 버그가 있으면, 버그를 그대로 통과시키지 말고 기대해야 할 올바른 동작을 테스트한다.
- ***MASKED*** 값은 사용하지 않는다.

JSON 하나만 출력: {{"code": "테스트 파일 전체 코드", "rationale": "어떤 경우를 왜 테스트했는지 1~3문장"}}"""


def validate_test_code(code: str, target: Target) -> str | None:
    """문제 있으면 사유를, 정상이면 None."""
    if MASK in code:
        return "마스킹 값 포함"
    if target.framework == "jest":
        if not re.search(r"\b(test|it)\s*\(", code) or "expect(" not in code:
            return "테스트 함수 없음"
        if target.exported not in code or "@src/" not in code:
            return "대상 함수를 사용하지 않음"
        return None
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "문법 오류"
    if not any(isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef) and n.name.startswith("test") for n in ast.walk(tree)):
        return "테스트 함수 없음"
    if target.func.name not in code or (target.cls and target.cls not in code):
        return "대상 함수를 사용하지 않음"
    return None


def generate(provider: llm.Provider, target: Target, index_no: int) -> Generated | None:
    nonce = secrets.token_hex(6)
    masked = mask(target.source)
    fields = {
        "module": target.module,
        "name": target.func.name,
        "path": target.path,
        "start": target.func.start,
        "end": target.func.end,
        "fenced": llm.fenced(masked, nonce),
    }
    if target.framework == "jest":
        lang = "TypeScript" if target.path.endswith(".ts") else "JavaScript"
        user = JEST_PROMPT.format(language=lang, import_line=target.import_line, **fields)
    elif target.cls:
        user = METHOD_PROMPT.format(cls=target.cls, class_fenced=llm.fenced(mask(target.class_context), nonce), **fields)
    else:
        user = PROMPT.format(**fields)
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
            ext = ".py" if target.framework == "pytest" else ".test.ts" if target.path.endswith(".ts") else ".test.js"
            return Generated(target, code, data.rationale.strip(), f"test_cg_{index_no}{ext}")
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
    roots = sorted({g.target.import_root for g in generated if g.target.import_root})
    env = {"CG_TIMEOUT": str(max(30, s.testrunner_timeout - 20)), "CG_IMPORT_ROOTS": ":".join(roots)}
    cmd = container_command(job_dir, name, s.testrunner_image, [], env)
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
        stem = g.file_name.split(".", 1)[0]
        cases = [c for c in result.get("cases", []) if c["file"].removesuffix(".py").split(".")[-1] == stem]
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
        note = f"설치되지 않은 의존성은 가짜 모듈(Python: MagicMock, JS: jest.fn)로 대체해 실행했습니다: {', '.join(stubs[:20])}"
        for o in out.values():
            o.output = (note + ("\n\n" + o.output if o.output else ""))[-4000:]

    files = {g.target.path for g in generated}
    executed = sum(len(d["executed"]) for p, d in result.get("coverage", {}).items() if p in files)
    missing = sum(len(d["missing"]) for p, d in result.get("coverage", {}).items() if p in files)
    total_cov = round(executed / (executed + missing) * 100, 1) if executed + missing else None
    return out, total_cov
