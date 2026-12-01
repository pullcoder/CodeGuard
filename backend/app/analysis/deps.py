"""의존성 파일에서 (생태계, 패키지, 버전)을 뽑는다. 코드는 실행하지 않고 텍스트만 읽는다.

정확한 버전을 알 수 있는 것만 조회한다. ^1.2.3·~1.2.3 처럼 하한이 있는 범위는 하한 버전으로 조회하고
ranged=True 로 표시한다 (실제 설치 버전은 더 높을 수 있다). >=, *, latest, git 주소 등은 건너뛴다.
"""

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass
class Dependency:
    ecosystem: str  # PyPI | npm | Maven
    name: str
    version: str
    path: str
    line: int
    ranged: bool = False


def _line_of(lines: list[str], *needles: str) -> int:
    for i, line in enumerate(lines, 1):
        if all(n in line for n in needles):
            return i
    return 1


# ---------- Python ----------
PEP508 = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(===?)\s*([A-Za-z0-9.+!_-]+)\s*(?:;.*)?$")


def pep503(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _pep508(spec: str) -> tuple[str, str] | None:
    m = PEP508.match(spec.split("#", 1)[0])
    if not m or "*" in m.group(3):
        return None
    return pep503(m.group(1)), m.group(3)


def parse_requirements(path: str, content: str) -> list[Dependency]:
    out = []
    for i, line in enumerate(content.split("\n"), 1):
        s = line.strip()
        if not s or s.startswith(("#", "-")):
            continue
        r = _pep508(s)
        if r:
            out.append(Dependency("PyPI", r[0], r[1], path, i))
    return out


def _caret(spec: str) -> tuple[str, bool] | None:
    """'1.2.3' → 정확, '^1.2.3'·'~1.2.3'·'~=1.2' → 하한. 그 밖의 범위는 None."""
    s = spec.strip()
    if s.startswith("v") and s[1:2].isdigit():
        s = s[1:]
    if s.startswith("=") and not s.startswith("=="):
        s = s[1:].strip()
    ranged = False
    for p in ("^", "~=", "~"):
        if s.startswith(p):
            s, ranged = s[len(p) :].strip(), True
            break
    if s.startswith("=="):
        s = s[2:].strip()
    if not re.fullmatch(r"\d+(\.\d+)*([-.+][0-9A-Za-z.-]+)?", s) or "x" in s.lower().split("-")[0]:
        return None
    return s, ranged


def parse_pyproject(path: str, content: str) -> list[Dependency]:
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError:
        return []
    lines = content.split("\n")
    out = []
    project = data.get("project", {})
    specs = list(project.get("dependencies", []) or [])
    for group in (project.get("optional-dependencies", {}) or {}).values():
        specs += list(group or [])
    for spec in specs:
        if isinstance(spec, str) and (r := _pep508(spec)):
            out.append(Dependency("PyPI", r[0], r[1], path, _line_of(lines, spec.split("=")[0].strip())))
    poetry = data.get("tool", {}).get("poetry", {})
    for key in ("dependencies", "dev-dependencies"):
        for name, spec in (poetry.get(key, {}) or {}).items():
            if name.lower() == "python":
                continue
            v = spec.get("version") if isinstance(spec, dict) else spec
            if isinstance(v, str) and (r2 := _caret(v)):
                out.append(Dependency("PyPI", pep503(name), r2[0], path, _line_of(lines, name), r2[1]))
    return out


# ---------- JavaScript ----------
def parse_package_json(path: str, content: str) -> list[Dependency]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    lines = content.split("\n")
    out = []
    for key in ("dependencies", "devDependencies", "optionalDependencies"):
        deps = data.get(key)
        if not isinstance(deps, dict):
            continue
        for name, spec in deps.items():
            if not isinstance(spec, str) or (r := _caret(spec)) is None:
                continue
            out.append(Dependency("npm", name, r[0], path, _line_of(lines, f'"{name}"'), r[1]))
    return out


# ---------- Java ----------
DEP_BLOCK = re.compile(r"<dependency>(.*?)</dependency>", re.S)
PROP_BLOCK = re.compile(r"<properties>(.*?)</properties>", re.S)


def _tag(block: str, tag: str) -> str | None:
    m = re.search(rf"<{tag}>\s*([^<]+?)\s*</{tag}>", block)
    return m.group(1) if m else None


def parse_pom(path: str, content: str) -> list[Dependency]:
    props: dict[str, str] = {}
    for pb in PROP_BLOCK.findall(content):
        props.update({k: v.strip() for k, v in re.findall(r"<([\w.-]+)>([^<]*)</\1>", pb)})
    lines = content.split("\n")
    out = []
    for m in DEP_BLOCK.finditer(content):
        block = m.group(1)
        g, a, v = _tag(block, "groupId"), _tag(block, "artifactId"), _tag(block, "version")
        if not (g and a and v):
            continue
        pm = re.fullmatch(r"\$\{([\w.-]+)\}", v)
        if pm:
            v = props.get(pm.group(1), "")
        if not v or "$" in v or v[0] in "[(" or v.upper() in ("LATEST", "RELEASE"):
            continue
        line = content[: m.start()].count("\n") + 1 + block[: block.find(a)].count("\n")
        out.append(Dependency("Maven", f"{g}:{a}", v, path, min(line, len(lines))))
    return out


GRADLE = re.compile(r"""['"]([\w.-]+):([\w.-]+):([0-9][\w.-]*)['"]""")


def parse_gradle(path: str, content: str) -> list[Dependency]:
    out = []
    for i, line in enumerate(content.split("\n"), 1):
        if line.strip().startswith("//"):
            continue
        for g, a, v in GRADLE.findall(line):
            if "+" not in v:
                out.append(Dependency("Maven", f"{g}:{a}", v, path, i))
    return out


def parse(path: str, content: str) -> list[Dependency]:
    name = PurePosixPath(path).name.lower()
    if re.fullmatch(r"requirements[\w.-]*\.(txt|in)", name):
        return parse_requirements(path, content)
    if name == "pyproject.toml":
        return parse_pyproject(path, content)
    if name == "package.json":
        return parse_package_json(path, content)
    if name == "pom.xml":
        return parse_pom(path, content)
    if name in ("build.gradle", "build.gradle.kts"):
        return parse_gradle(path, content)
    return []


def collect(files: dict[str, str]) -> list[Dependency]:
    """테스트·예제용 node_modules 등은 수집 단계에서 이미 빠져 있다. 같은 파일의 중복은 한 번만."""
    seen: set[tuple] = set()
    out = []
    for path in sorted(files):
        for d in parse(path, files[path]):
            key = (d.ecosystem, d.name, d.version, d.path)
            if key not in seen:
                seen.add(key)
                out.append(d)
    return out
