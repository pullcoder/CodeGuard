"""프로젝트 구조 문맥. 함수·import·호출 관계를 색인해 LLM에 '이 코드를 누가 부르는가'를 알려준다.

Python 은 AST, JavaScript/TypeScript·Java 는 context_clike 의 경량 색인을 쓴다.
코드는 실행하지 않고 파싱만 한다. 파싱할 수 없는 파일은 건너뛴다.
"""

import ast
from dataclasses import dataclass, field

from .masking import mask

MAX_CALLERS = 5
CALLER_CONTEXT = 3  # 호출 줄 앞뒤 줄 수
ROUTE_HINTS = ("route", "get", "post", "put", "patch", "delete", "api_route", "websocket")
JAVA_ENTRY = {"getmapping", "postmapping", "putmapping", "deletemapping", "patchmapping", "requestmapping", "path", "webservlet"}


@dataclass
class Func:
    path: str
    name: str
    qualname: str
    start: int
    end: int
    decorators: list[str]

    @property
    def is_entrypoint(self) -> bool:
        """웹 프레임워크 라우트 등 외부 입력을 받는 진입점으로 보이는지."""
        for d in self.decorators:
            last = d.split("(")[0].rsplit(".", 1)[-1]
            if last in ROUTE_HINTS or last.lower() in JAVA_ENTRY or last == "RequestParam":
                return True
        return False


@dataclass
class Call:
    path: str
    line: int
    callee: str  # 호출된 이름 (마지막 속성명)
    caller: Func | None


@dataclass
class ProjectIndex:
    files: dict[str, list[str]] = field(default_factory=dict)  # path -> lines
    funcs: list[Func] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    imports: dict[str, set[str]] = field(default_factory=dict)  # path -> imported module names (Python)
    links: dict[str, set[str]] = field(default_factory=dict)  # path -> 의존하는 파일 경로 (JS/TS·Java)

    def enclosing(self, path: str, line: int) -> Func | None:
        best = None
        for f in self.funcs:
            if f.path == path and f.start <= line <= f.end and (best is None or f.start >= best.start):
                best = f
        return best

    def callers_of(self, func: Func) -> list[Call]:
        module = module_name(func.path)
        out = []
        for c in self.calls:
            if c.callee != func.name or (c.path == func.path and c.caller is func):
                continue
            if not func.path.endswith(".py"):
                # JS/TS·Java: 같은 파일이거나, 호출한 파일이 정의 파일에 의존할 때만
                if c.path == func.path or func.path in self.links.get(c.path, set()):
                    out.append(c)
                continue
            # 다른 파일이면 그 파일이 정의 모듈을 import 할 때만 (이름만 같은 함수 오탐 줄이기)
            if c.path != func.path and not any(
                module == m or module.endswith("." + m) or m.endswith("." + module.rsplit(".", 1)[-1]) for m in self.imports.get(c.path, set())
            ):
                continue
            out.append(c)
        return out[:MAX_CALLERS]

    def importers_of(self, path: str) -> list[str]:
        if not path.endswith(".py"):
            return sorted(p for p, deps in self.links.items() if path in deps)
        module = module_name(path)
        short = module.rsplit(".", 1)[-1]
        return sorted(p for p, ms in self.imports.items() if p != path and any(m == module or m.endswith("." + short) or m == short for m in ms))


def module_name(path: str) -> str:
    mod = path.removesuffix(".py").replace("/", ".")
    return mod.removesuffix(".__init__")


def _decorator_text(d: ast.expr) -> str:
    try:
        return ast.unparse(d)
    except Exception:  # noqa: BLE001
        return ""


class _Visitor(ast.NodeVisitor):
    def __init__(self, path: str, index: ProjectIndex):
        self.path = path
        self.index = index
        self.stack: list[Func] = []
        self.class_stack: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    def _func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        qual = ".".join([*self.class_stack, node.name])
        f = Func(self.path, node.name, qual, node.lineno, node.end_lineno or node.lineno, [_decorator_text(d) for d in node.decorator_list])
        self.index.funcs.append(f)
        self.stack.append(f)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = _func
    visit_AsyncFunctionDef = _func

    def visit_Call(self, node: ast.Call) -> None:
        name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else None
        if name:
            self.index.calls.append(Call(self.path, node.lineno, name, self.stack[-1] if self.stack else None))
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            self.index.imports.setdefault(self.path, set()).add(a.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = node.module or ""
        if node.level:  # 상대 import: 현재 패키지 기준으로 절대 이름을 만든다
            pkg = module_name(self.path).split(".")
            pkg = pkg[: len(pkg) - node.level] if not self.path.endswith("__init__.py") else pkg[: len(pkg) - node.level + 1]
            base = ".".join([*pkg, base] if base else pkg)
        mods = self.index.imports.setdefault(self.path, set())
        if base:
            mods.add(base)
        for a in node.names:  # from app.services import report → app.services.report
            mods.add(f"{base}.{a.name}" if base else a.name)


def build_index(files: dict[str, str]) -> ProjectIndex:
    from . import context_clike

    index = ProjectIndex()
    paths = set(files)
    class_files: dict[str, str] = {}
    for path in paths:
        if path.endswith(".java"):
            m = context_clike.JAVA_CLASS_RE.search(context_clike.blank(files[path], "java"))
            if m:
                class_files[m.group(1)] = path
    for path, content in files.items():
        if path.endswith(".py"):
            index.files[path] = content.split("\n")
            try:
                tree = ast.parse(content)
            except (SyntaxError, ValueError):
                continue
            _Visitor(path, index).visit(tree)
        elif path.endswith(context_clike.JS_EXT):
            index.files[path] = content.split("\n")
            context_clike.index_js(index, path, content, paths)
        elif path.endswith(".java"):
            index.files[path] = content.split("\n")
            context_clike.index_java(index, path, content, class_files)
    return index


def _snippet(index: ProjectIndex, path: str, line: int) -> str:
    lines = mask("\n".join(index.files[path])).split("\n")
    lo, hi = max(1, line - CALLER_CONTEXT), min(len(lines), line + CALLER_CONTEXT)
    return "\n".join(f"{n:>5} | {lines[n - 1]}" for n in range(lo, hi + 1))


def caller_context(index: ProjectIndex, path: str, line: int) -> str:
    """이슈가 있는 함수와, 그 함수를 호출하는 곳(최대 2단계)을 설명한다. 없으면 빈 문자열."""
    func = index.enclosing(path, line)
    if func is None:
        return "이 코드는 함수 밖(모듈 최상위)에 있다."
    parts = [f"이 코드는 `{func.qualname}` 함수({path}:{func.start}) 안에 있다."]
    if func.is_entrypoint:
        parts.append(f"이 함수 자체가 웹 요청 진입점이다 (데코레이터/어노테이션: {', '.join(func.decorators)}). 함수 인자는 외부 입력이다.")
    callers = index.callers_of(func)
    if not callers:
        parts.append("프로젝트 안에서 이 함수를 호출하는 곳을 찾지 못했다 (외부에서 호출되거나 사용되지 않을 수 있음).")
        return "\n".join(parts)
    for c in callers:
        who = f"`{c.caller.qualname}`" if c.caller else "모듈 최상위"
        entry = ""
        if c.caller and c.caller.is_entrypoint:
            entry = f" — 이 호출자는 웹 요청 진입점이다 ({', '.join(c.caller.decorators)}), 인자는 외부 입력이다"
        elif c.caller:
            upper = [x for x in index.callers_of(c.caller) if x.caller and x.caller.is_entrypoint]
            if upper:
                u = upper[0]
                entry = f" — 이 호출자는 다시 웹 요청 진입점 `{u.caller.qualname}`({u.path}:{u.line})에서 호출된다"  # type: ignore[union-attr]
        parts.append(f"\n호출부: {c.path}:{c.line} ({who}){entry}\n{_snippet(index, c.path, c.line)}")
    return "\n".join(parts)


def project_overview(index: ProjectIndex, all_paths: list[str], limit: int = 60) -> str:
    shown = sorted(all_paths)[:limit]
    more = f"\n... 외 {len(all_paths) - limit}개" if len(all_paths) > limit else ""
    return "\n".join(shown) + more


def file_context(index: ProjectIndex, path: str) -> str:
    importers = index.importers_of(path)
    entries = [f"{f.qualname}({f.start}행)" for f in index.funcs if f.path == path and f.is_entrypoint]
    lines = [f"이 파일을 import 하는 파일: {', '.join(importers) if importers else '없음'}"]
    if entries:
        lines.append(f"이 파일의 웹 요청 진입점: {', '.join(entries)}")
    return "\n".join(lines)
