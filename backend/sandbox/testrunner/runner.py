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


def main() -> None:
    os.makedirs(TMP, exist_ok=True)
    paths = [SRC] + ([f"{SRC}/src"] if os.path.isdir(f"{SRC}/src") else [])
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": "/tmp",
        "PYTHONPATH": os.pathsep.join(paths),
        "PYTHONDONTWRITEBYTECODE": "1",
        "COVERAGE_FILE": f"{TMP}/.coverage",
    }
    junit = f"{TMP}/junit.xml"
    cmd = [
        sys.executable, "-m", "coverage", "run", f"--source={SRC}", "--omit=*/tests/*,*/test_*.py",
        "-m", "pytest", TESTS, "-q", "-p", "no:cacheprovider", "--timeout=10", "--continue-on-collection-errors",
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

    print(MARK + json.dumps({"exit": proc.returncode, "cases": cases, "coverage": coverage, "log": (proc.stdout + proc.stderr)[-6000:]}))


if __name__ == "__main__":
    main()
