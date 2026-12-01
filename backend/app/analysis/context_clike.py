"""JavaScript/TypeScript, Java 구조 색인 (중괄호 언어).

별도 파서 없이, 주석·문자열을 공백으로 지운 뒤 정규식과 중괄호 짝 맞추기로
함수·메서드 범위, 호출, 파일 의존(import/require/클래스 참조), 웹 요청 진입점을 찾는다.
완벽한 파서가 아니므로 결과는 AI 에게 주는 '참고 문맥'으로만 쓴다. 코드는 실행하지 않는다.
"""

import posixpath
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .context import ProjectIndex

JS_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
KEYWORDS = {
    "if", "for", "while", "switch", "catch", "function", "return", "typeof", "new", "await", "super", "this",
    "synchronized", "else", "do", "try", "finally", "throw", "case", "import", "require", "export", "class", "sizeof",
}  # fmt: skip

JS_FUNC_RES = [
    re.compile(r"(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\("),
    re.compile(r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;]+)?=\s*(?:async\s+)?(?:function\b[^(]*\(|(?:<[^>]*>)?\([^)]*\)\s*(?::[^=;{]+)?=>|[A-Za-z_$][\w$]*\s*=>)"),
    re.compile(
        r"^[ \t]*(?:(?:public|private|protected|static|async|readonly|override|get|set)\s+)*"
        r"([A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\([^)]*\)\s*(?::[^{;]+)?\{",
        re.M,
    ),
]  # fmt: skip
JS_ROUTE_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\.(get|post|put|patch|delete|all|options|head)\s*\(\s*(['\"`])([^'\"`]*)\3\s*,", re.I)
JS_ROUTE_NAMED_RE = re.compile(
    r"\b[A-Za-z_$][\w$]*\.(?:get|post|put|patch|delete|all)\s*\(\s*['\"`][^'\"`]*['\"`]\s*,\s*(?:[A-Za-z_$][\w$.]*\s*,\s*)*([A-Za-z_$][\w$]*)\s*\)"
)
JS_IMPORT_RE = re.compile(r"""(?:\bfrom\s*|\brequire\s*\(\s*|\bimport\s*\(\s*)['"](\.{1,2}/[^'"]+)['"]""")
NEXT_ROUTE_RE = re.compile(r"(^|/)pages/api/|(^|/)app/(.+/)?route\.(t|j)sx?$")
NEXT_HANDLER_RE = re.compile(r"^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|handler)$")

JAVA_METHOD_RE = re.compile(
    r"^[ \t]*(?:(?:public|protected|private|static|final|synchronized|abstract|native|default)\s+)*(?:<[^>]+>\s*)?"
    r"[\w<>\[\],.? ]+?\s+(\w+)\s*\(([^)]*)\)\s*(?:throws\s+[\w.,\s]+)?\{",
    re.M,
)
JAVA_CLASS_RE = re.compile(r"\b(?:class|interface|enum|record)\s+(\w+)")
JAVA_ENTRY_ANNOTATIONS = {
    "getmapping", "postmapping", "putmapping", "deletemapping", "patchmapping", "requestmapping",
    "path", "get", "post", "put", "delete", "webservlet",
}  # fmt: skip
JAVA_PARAM_INPUT_RE = re.compile(r"@(RequestParam|PathVariable|RequestBody|RequestHeader|QueryParam|PathParam|FormParam|CookieValue)\b")
CALL_RE = re.compile(r"\b([A-Za-z_$][\w$]*)\s*\(")


def blank(text: str, language: str) -> str:
    """주석과 문자열 내용을 공백으로 바꾼다 (줄 수·위치 유지)."""
    out = list(text)
    i, n = 0, len(text)
    quotes = "'\"`" if language != "java" else "'\""
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = text.find("\n", i)
            j = n if j < 0 else j
            for k in range(i, j):
                out[k] = " "
            i = j
        elif c == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if text[k] != "\n":
                    out[k] = " "
            i = j
        elif c in quotes:
            j = i + 1
            while j < n and text[j] != c:
                if text[j] == "\\":
                    j += 1
                elif text[j] == "\n" and c != "`":
                    break
                j += 1
            for k in range(i + 1, min(j, n)):
                if text[k] != "\n":
                    out[k] = " "
            i = j + 1
        else:
            i += 1
    return "".join(out)


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _block_end(clean: str, start: int) -> int:
    """start 이후 첫 '{' 부터 짝이 맞는 '}' 위치. 없으면 그 줄 끝."""
    brace = clean.find("{", start)
    semi = clean.find(";", start)
    nl = clean.find("\n", start)
    if brace < 0 or (semi >= 0 and semi < brace and "=>" not in clean[start:brace]):
        return nl if nl >= 0 else len(clean)
    depth = 0
    for k in range(brace, len(clean)):
        if clean[k] == "{":
            depth += 1
        elif clean[k] == "}":
            depth -= 1
            if depth == 0:
                return k
    return len(clean)


def _resolve_js(base: str, spec: str, paths: set[str]) -> str | None:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(base), spec))
    cands = [target, *(target + e for e in JS_EXT), *(f"{target}/index{e}" for e in JS_EXT)]
    if target.endswith((".js", ".jsx")):  # TS 프로젝트의 .js 표기 import
        cands += [target.rsplit(".", 1)[0] + e for e in (".ts", ".tsx")]
    return next((c for c in cands if c in paths), None)


def index_js(index: "ProjectIndex", path: str, text: str, paths: set[str]) -> None:
    from .context import Func

    clean = blank(text, "javascript")
    funcs: list[Func] = []
    seen: set[tuple[int, str]] = set()
    for rx in JS_FUNC_RES:
        for m in rx.finditer(clean):
            name = m.group(1)
            if name in KEYWORDS:
                continue
            start = _line_of(clean, m.start(1))
            if (start, name) in seen:
                continue
            seen.add((start, name))
            funcs.append(Func(path, name, name, start, _line_of(clean, _block_end(clean, m.end() - 1)), []))
    # Express 등: app.get('/x', (req, res) => {...}) 의 익명 핸들러
    for m in JS_ROUTE_RE.finditer(text):
        start = _line_of(text, m.start())
        end = _line_of(clean, _block_end(clean, m.end()))
        label = f"{m.group(1)}.{m.group(2).lower()}"
        funcs.append(Func(path, f"{label} {m.group(4)}", f"{label}('{m.group(4)}')", start, end, [label]))
    named_handlers = {m.group(1) for m in JS_ROUTE_NAMED_RE.finditer(text)}
    is_next_route = bool(NEXT_ROUTE_RE.search(path))
    for f in funcs:
        if f.name in named_handlers:
            f.decorators.append("route")
        if is_next_route and NEXT_HANDLER_RE.match(f.name):
            f.decorators.append("nextjs.route")
    index.funcs.extend(funcs)
    _index_calls(index, path, clean, funcs)
    index.links[path] = {r for m in JS_IMPORT_RE.finditer(text) if (r := _resolve_js(path, m.group(1), paths))}


def index_java(index: "ProjectIndex", path: str, text: str, class_files: dict[str, str]) -> None:
    from .context import Func

    clean = blank(text, "java")
    lines = text.split("\n")
    cls = (JAVA_CLASS_RE.search(clean) or [None, ""])[1]
    funcs: list[Func] = []
    for m in JAVA_METHOD_RE.finditer(clean):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        start = _line_of(clean, m.start(1))
        # 바로 위 줄들의 어노테이션
        annotations = []
        k = start - 2
        while k >= 0 and lines[k].strip().startswith("@"):
            annotations.append(lines[k].strip()[1:].split("(")[0])
            k -= 1
        annotations += re.findall(r"@(\w+)", lines[start - 1].split(name)[0])
        decorators = [a for a in annotations if a.lower() in JAVA_ENTRY_ANNOTATIONS]
        if JAVA_PARAM_INPUT_RE.search(text[m.start(2) : m.end(2)]):
            decorators.append("RequestParam")
        funcs.append(Func(path, name, f"{cls}.{name}" if cls else name, start, _line_of(clean, _block_end(clean, m.end() - 1)), decorators))
    index.funcs.extend(funcs)
    _index_calls(index, path, clean, funcs)
    index.links[path] = {p for c, p in class_files.items() if p != path and re.search(rf"\b{re.escape(c)}\b", clean)}


def _index_calls(index: "ProjectIndex", path: str, clean: str, funcs: list) -> None:
    from .context import Call

    defs = {(f.start, f.name) for f in funcs}
    for m in CALL_RE.finditer(clean):
        name = m.group(1)
        if name in KEYWORDS:
            continue
        line = _line_of(clean, m.start())
        if (line, name) in defs:
            continue
        caller = None
        for f in funcs:
            if f.start <= line <= f.end and (caller is None or f.start >= caller.start):
                caller = f
        index.calls.append(Call(path, line, name, caller))
