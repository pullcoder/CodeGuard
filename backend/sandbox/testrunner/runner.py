"""샌드박스 안에서 생성된 테스트를 실행하고 결과를 JSON 한 줄로 출력한다.

입력: /job/src (프로젝트 스냅샷, 읽기 전용), /job/tests (생성된 테스트, 읽기 전용)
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


def main() -> None:
    os.makedirs(TMP, exist_ok=True)
    with open(f"{TMP}/cg_stub.py", "w") as fh:
        fh.write(STUB_PLUGIN)
    paths = [SRC] + ([f"{SRC}/src"] if os.path.isdir(f"{SRC}/src") else []) + [TMP]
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
    proc = subprocess.run(cmd, cwd=TMP, env=env, capture_output=True, text=True, timeout=int(os.environ.get("CG_TIMEOUT", "150")))
    subprocess.run([sys.executable, "-m", "coverage", "json", "-q", "-o", f"{TMP}/cov.json"], cwd=TMP, env=env, capture_output=True)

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
    print(MARK + json.dumps({"exit": proc.returncode, "cases": cases, "coverage": coverage, "stubs": stubs, "log": (proc.stdout + proc.stderr)[-6000:]}))


if __name__ == "__main__":
    main()
