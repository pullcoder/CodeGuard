"""샌드박스 안에서 생성된 테스트를 실행하고 결과를 JSON 한 줄로 출력한다.

입력: /job/src (프로젝트 스냅샷, 읽기 전용), /job/tests (생성된 테스트, 읽기 전용)
     Python 은 test_*.py (pytest), JavaScript/TypeScript 는 *.test.js|ts (Jest)
출력: 표준 출력의 '@@CG_RESULT@@' 뒤 JSON
"""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

SRC, TESTS, TMP = "/job/src", "/job/tests", "/tmp/cg"
MARK = "@@CG_RESULT@@"

# 격리 환경은 네트워크가 없어 프로젝트 의존성을 설치할 수 없다.
# 찾을 수 없는 모듈은 MagicMock 으로 채운 가짜 모듈로 대체해, 함수 자체의 로직은 테스트할 수 있게 한다.
# 다른 모든 import 방법이 실패했을 때만 동작하며, 대체한 모듈 이름을 결과에 남긴다.
STUB_PLUGIN = r"""
import importlib.abc
import importlib.machinery
import json
import sys
import types
from unittest import mock

STUBBED = set()


class _StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        value = mock.MagicMock(name=f"{self.__name__}.{name}")
        setattr(self, name, value)
        return value


class _StubLoader(importlib.abc.Loader):
    def create_module(self, spec):
        m = _StubModule(spec.name)
        m.__path__ = []
        return m

    def exec_module(self, module):
        pass


class _StubFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        for finder in sys.meta_path:
            if finder is self:
                continue
            try:
                if finder.find_spec(fullname, path, target) is not None:
                    return None
            except Exception:
                continue
        STUBBED.add(fullname)
        return importlib.machinery.ModuleSpec(fullname, _StubLoader(), is_package=True)


sys.meta_path.append(_StubFinder())


def pytest_sessionfinish(session, exitstatus):
    with open("/tmp/cg/stubs.json", "w") as fh:
        json.dump(sorted(STUBBED), fh)
"""


JS_RUNNER = "/opt/codeguard/js"


def run_jest(env: dict) -> tuple[list, dict, list, str]:
    """Jest 실행. (cases, coverage, stubs, log)"""
    out = f"{TMP}/jest.json"
    cmd = [
        "node", f"{JS_RUNNER}/node_modules/jest/bin/jest.js", "--config", f"{JS_RUNNER}/jest.config.js",
        "--ci", "--runInBand", "--coverage", "--json", f"--outputFile={out}", "--passWithNoTests",
    ]  # fmt: skip
    try:
        proc = subprocess.run(cmd, cwd=TMP, env=env, capture_output=True, text=True, timeout=int(os.environ.get("CG_TIMEOUT", "150")))
        log = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired:
        return [], {}, [], "jest timeout"
    cases = []
    try:
        with open(out) as fh:
            report = json.load(fh)
    except (OSError, ValueError):
        report = {}
    for suite in report.get("testResults", []):
        stem = os.path.basename(suite.get("name", "")).split(".")[0]
        results = suite.get("assertionResults") or []
        for a in results:
            status = a.get("status")
            cases.append({
                "file": stem,
                "name": a.get("fullName") or a.get("title", ""),
                "outcome": "passed" if status == "passed" else "failed" if status == "failed" else "skipped",
                "time": (a.get("duration") or 0) / 1000,
                "message": "\n".join(a.get("failureMessages") or [])[-1500:],
            })  # fmt: skip
        if not results and suite.get("status") == "failed":  # 문법 오류·import 실패로 파일 전체가 실행되지 않음
            cases.append({"file": stem, "name": "(suite)", "outcome": "error", "time": 0, "message": (suite.get("message") or "")[-1500:]})
    coverage = {}
    try:
        with open(f"{TMP}/js-coverage/coverage-final.json") as fh:
            for path, data in json.load(fh).items():
                hit: dict[int, bool] = {}
                for sid, loc in (data.get("statementMap") or {}).items():
                    line = loc["start"]["line"]
                    hit[line] = hit.get(line, False) or bool((data.get("s") or {}).get(sid))
                coverage[os.path.relpath(path, SRC)] = {
                    "executed": sorted(n for n, h in hit.items() if h),
                    "missing": sorted(n for n, h in hit.items() if not h),
                }
    except (OSError, ValueError, KeyError):
        pass
    stubs = []
    try:
        with open(f"{TMP}/js-stubs.txt") as fh:
            stubs = sorted({x.strip() for x in fh if x.strip()})
    except OSError:
        pass
    return cases, coverage, stubs, log


def import_roots() -> list[str]:
    """패키지 기준 폴더(CG_IMPORT_ROOTS, 프로젝트 루트 기준 상대 경로). 소스 폴더 밖은 무시한다."""
    out = []
    for r in os.environ.get("CG_IMPORT_ROOTS", "").split(":"):
        full = os.path.realpath(os.path.join(SRC, r)) if r else ""
        if full and full.startswith(os.path.realpath(SRC) + os.sep) and os.path.isdir(full):
            out.append(full)
    return out


def main() -> None:
    os.makedirs(TMP, exist_ok=True)
    names = os.listdir(TESTS)
    has_py = any(n.endswith(".py") for n in names)
    has_js = any(".test." in n for n in names)
    with open(f"{TMP}/cg_stub.py", "w") as fh:
        fh.write(STUB_PLUGIN)
    paths = [SRC] + ([f"{SRC}/src"] if os.path.isdir(f"{SRC}/src") else []) + import_roots() + [TMP]
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": "/tmp",
        "PYTHONPATH": os.pathsep.join(paths),
        "PYTHONDONTWRITEBYTECODE": "1",
        "COVERAGE_FILE": f"{TMP}/.coverage",
    }
    junit = f"{TMP}/junit.xml"
    cmd = [
        sys.executable, "-m", "coverage", "run", f"--source={SRC}", "--omit=*/tests/*,*/test_*.py,/tmp/*",
        "-m", "pytest", TESTS, "-q", "-p", "no:cacheprovider", "-p", "cg_stub", "--timeout=10", "--continue-on-collection-errors",
        f"--junitxml={junit}", "-o", "junit_family=xunit1", f"--rootdir={TESTS}",
    ]  # fmt: skip
    exit_code, log = 0, ""
    if has_py:
        proc = subprocess.run(cmd, cwd=TMP, env=env, capture_output=True, text=True, timeout=int(os.environ.get("CG_TIMEOUT", "150")))
        subprocess.run([sys.executable, "-m", "coverage", "json", "-q", "-o", f"{TMP}/cov.json"], cwd=TMP, env=env, capture_output=True)
        exit_code, log = proc.returncode, proc.stdout + proc.stderr

    cases = []
    if os.path.exists(junit):
        for tc in ET.parse(junit).getroot().iter("testcase"):
            outcome, message = "passed", ""
            for tag in ("failure", "error", "skipped"):
                el = tc.find(tag)
                if el is not None:
                    outcome = {"failure": "failed", "error": "error", "skipped": "skipped"}[tag]
                    message = (el.get("message") or "") + "\n" + (el.text or "")
                    break
            cases.append({
                "file": (tc.get("file") or tc.get("classname") or "").replace("/", "."),
                "name": tc.get("name", ""),
                "outcome": outcome,
                "time": float(tc.get("time") or 0),
                "message": message[-1500:],
            })  # fmt: skip

    coverage = {}
    try:
        with open(f"{TMP}/cov.json") as fh:
            for path, data in json.load(fh).get("files", {}).items():
                rel = os.path.relpath(path, SRC)
                coverage[rel] = {"executed": data.get("executed_lines", []), "missing": data.get("missing_lines", [])}
    except (OSError, ValueError):
        pass

    stubs = []
    try:
        with open(f"{TMP}/stubs.json") as fh:
            stubs = json.load(fh)
    except (OSError, ValueError):
        pass
    if has_js:
        js_cases, js_cov, js_stubs, js_log = run_jest(env)
        cases += js_cases
        coverage.update(js_cov)
        stubs = sorted(set(stubs) | set(js_stubs))
        log += js_log
    print(MARK + json.dumps({"exit": exit_code, "cases": cases, "coverage": coverage, "stubs": stubs, "log": log[-6000:]}))


if __name__ == "__main__":
    main()
