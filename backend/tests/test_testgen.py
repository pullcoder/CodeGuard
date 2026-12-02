import re

from app import worker
from app.analysis import context, llm, testgen

from .conftest import new_project

PROJECT = {
    "app/__init__.py": "",
    "app/calc.py": """def page_count(total, size):
    return total // size


def clamp(x, lo, hi):
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


class Box:
    # 상자

    kind = "box"

    def __init__(self, w, h):
        self.w = w
        self.h = h

    def area(self):
        return self.w * self.h

    @staticmethod
    def unit():
        return Box(1, 1)

    @property
    def wide(self):
        return self.w > self.h

    def _hidden(self):
        return 0


def outer():
    def inner():
        return 1
    return inner()
""",
    "app/web.py": """from fastapi import APIRouter

router = APIRouter()


@router.get("/x")
def handler():
    return {}
""",
    "tests/test_existing.py": "def test_a():\n    assert True\n",
}


def test_select_targets_functions_then_methods():
    idx = context.build_index(PROJECT)
    targets = testgen.select_targets(idx, {"app/calc.py": {2}}, 10)
    # 이슈가 있는 함수 → 함수 → 공개 메서드(staticmethod 포함). 중첩 함수·property·비공개·__init__·라우트·테스트 제외
    assert [t.func.qualname for t in targets] == ["page_count", "clamp", "outer", "Box.area", "Box.unit"]
    area = targets[3]
    assert area.cls == "Box" and "def __init__" in area.class_context and 'kind = "box"' in area.class_context
    assert "def area" not in area.class_context
    assert targets[0].cls is None and targets[0].class_context == ""
    assert testgen.select_targets(idx, {}, 1)[0].module == "app.calc"


def test_validate_test_code():
    t = testgen.select_targets(context.build_index(PROJECT), {}, 1)[0]
    assert testgen.validate_test_code("def test_x(:\n", t) == "문법 오류"
    assert testgen.validate_test_code("def helper():\n    pass\n", t) == "테스트 함수 없음"
    assert testgen.validate_test_code("def test_x():\n    assert 1\n", t) == "대상 함수를 사용하지 않음"
    assert testgen.validate_test_code(f"from app.calc import {t.func.name}\n\ndef test_x():\n    assert {t.func.name}\n", t) is None


class FakeTestLLM:
    model_name = "fake-tests"

    def complete_json(self, system, user):
        if "pytest 테스트 파일" in user:
            module = re.search(r"^모듈: (\S+)", user, re.M).group(1)
            method = re.search(r"^메서드: (\w+)", user, re.M)
            name = method.group(1) if method else re.search(r"^함수: (\w+)", user, re.M).group(1)
            if method and name == "area":
                assert "def __init__" in user  # 생성자를 보고 인스턴스를 만들 수 있어야 한다
                code = f"""from {module} import Box


def test_area():
    assert Box(2, 3).area() == 6
"""
            elif name == "page_count":
                code = f"""import pytest
from {module} import {name}


def test_normal():
    assert {name}(10, 3) == 4


def test_zero_size():
    with pytest.raises(ValueError):
        {name}(1, 0)
"""
            elif name == "clamp":
                code = f"""from {module} import {name}


def test_inside():
    assert {name}(5, 0, 10) == 5


def test_below():
    assert {name}(-1, 0, 10) == 0
"""
            else:
                code = "this is not python ("
            return {"code": code, "rationale": "정상·경계·예외"}
        if "결함" in user:
            return {"findings": []}
        return {"cause": "c", "impact": "i", "condition": "c", "recommendation": "r", "confidence": "low", "patch": None}


def test_generate_and_run_in_sandbox(client, user):
    llm.set_provider(FakeTestLLM())
    p = new_project(client, "tg", PROJECT)
    r = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True, "generateTests": True})
    assert r.status_code == 201 and r.json()["options"]["generateTests"] is True
    aid = r.json()["id"]
    while worker.run_once():
        pass
    a = client.get(f"/api/analyses/{aid}").json()
    assert a["status"] == "COMPLETED", a
    tests = client.get(f"/api/analyses/{aid}/tests").json()
    by_fn = {c["function"]: c for c in tests["cases"]}
    assert set(by_fn) == {"page_count", "clamp", "Box.area"}  # outer·unit 은 형식 오류 응답이라 버려짐
    # page_count: 10//3 은 3 이므로 test_normal 실패, size=0 은 ZeroDivisionError 라 test_zero_size 실패 → 결함 검출
    pc = by_fn["page_count"]
    assert pc["status"] == "failed" and pc["testsTotal"] == 2 and pc["testsFailed"] == 2
    assert "ZeroDivisionError" in pc["output"]
    cl = by_fn["clamp"]
    assert cl["status"] == "passed" and cl["testsPassed"] == 2
    assert 0 < cl["coverage"] < 100  # x > hi 분기는 실행되지 않음
    s = tests["summary"]
    assert by_fn["Box.area"]["status"] == "passed" and by_fn["Box.area"]["coverage"] == 100
    assert s["generated"] == 3 and s["passed"] == 2 and s["failed"] == 1 and s["coverage"] is not None
    assert a["testCoverage"] == s["coverage"]


def test_tests_not_generated_without_option(client, user):
    llm.set_provider(FakeTestLLM())
    p = new_project(client, "tg2", PROJECT)
    aid = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True}).json()["id"]
    while worker.run_once():
        pass
    assert client.get(f"/api/analyses/{aid}/tests").json()["summary"]["generated"] == 0


def test_missing_dependencies_are_stubbed(client, user):
    llm.set_provider(FakeTestLLM())
    project = {
        "app/__init__.py": "",
        "app/calc.py": "import yaml\nfrom app.db import session\n\n\ndef clamp(x, lo, hi):\n    if x < lo:\n        return lo\n    if x > hi:\n        return hi\n    return x\n",
    }
    p = new_project(client, "stub", project)
    aid = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True, "generateTests": True}).json()["id"]
    while worker.run_once():
        pass
    case = client.get(f"/api/analyses/{aid}/tests").json()["cases"][0]
    assert case["status"] == "passed"
    assert "가짜 모듈" in case["output"] and "yaml" in case["output"] and "app.db" in case["output"]


def test_python_import_uses_package_root():
    paths = {
        "py/library/__init__.py",
        "py/library/calc.py",
        "src/pkg/__init__.py",
        "src/pkg/sub/__init__.py",
        "src/pkg/sub/m.py",
        "app/__init__.py",
        "app/x.py",
        "tools/run.py",
    }
    assert testgen.python_import("py/library/calc.py", paths) == ("library.calc", "py")
    assert testgen.python_import("src/pkg/sub/m.py", paths) == ("pkg.sub.m", "src")
    assert testgen.python_import("app/x.py", paths) == ("app.x", "")
    assert testgen.python_import("tools/run.py", paths) == ("tools.run", "")  # 패키지가 아니면 경로 이름 그대로


def test_package_under_installed_module_name_runs(client, user):
    # 상위 폴더 이름 `py` 는 테스트 러너에 설치된 모듈과 겹친다. 패키지 기준으로 가져와야 실행된다
    llm.set_provider(FakeTestLLM())
    project = {
        "py/library/__init__.py": "",
        "py/library/calc.py": "def clamp(x, lo, hi):\n    if x < lo:\n        return lo\n    if x > hi:\n        return hi\n    return x\n",
    }
    p = new_project(client, "pyroot", project)
    aid = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True, "generateTests": True}).json()["id"]
    while worker.run_once():
        pass
    case = client.get(f"/api/analyses/{aid}/tests").json()["cases"][0]
    assert case["status"] == "passed", case["output"]


JS_PROJECT = {
    "lib/math.js": """const _ = require('lodash')

function clamp(x, lo, hi) {
  if (x < lo) return lo
  if (x > hi) return hi
  return x
}

function hidden(a) {
  return a
}

module.exports = { clamp, pick: (o) => _.pick(o, 'a') }
""",
    "lib/fmt.ts": """export function pageCount(total: number, size: number): number {
  return Math.floor(total / size)
}
""",
    "lib/fmt.test.ts": "test('x', () => {})\n",
    "web/app.jsx": "export function App() {\n  return null\n}\n",
}


def test_js_exports():
    ex = testgen._js_exports(
        "export function a() {}\nexport const b = () => 1\nconst c = 1, d = 2\nexport { c, d as e }\n"
        "module.exports = { f, g: h }\nexports.i = j\nmodule.exports.k = function () {}\n"
    )
    assert ex["a"] == ("a", "esm") and ex["b"] == ("b", "esm") and ex["d"] == ("e", "esm")
    assert ex["f"] == ("f", "cjs") and ex["h"] == ("g", "cjs") and ex["j"] == ("i", "cjs") and ex["k"] == ("k", "cjs")
    assert testgen._js_exports("function main() {}\nmodule.exports = main\n")["main"] == ("main", "cjs-default")


def test_select_js_targets():
    targets = testgen.select_targets(context.build_index(JS_PROJECT), {}, 10)
    by = {t.func.name: t for t in targets}
    assert set(by) == {"clamp", "pageCount"}  # export 안 된 함수·테스트 파일·jsx 제외
    assert by["clamp"].framework == "jest" and by["clamp"].import_line == "const { clamp } = require('@src/lib/math')"
    assert by["pageCount"].import_line == "import { pageCount } from '@src/lib/fmt'"
    t = by["clamp"]
    assert testgen.validate_test_code("test('x', () => { expect(1).toBe(1) })", t) == "대상 함수를 사용하지 않음"
    assert testgen.validate_test_code(f"{t.import_line}\ntest('x', () => {{ expect(clamp(1, 0, 2)).toBe(1) }})", t) is None


class FakeJestLLM:
    model_name = "fake-jest"

    def complete_json(self, system, user):
        if "Jest 테스트 파일" in user:
            imp = re.search(r"가져온다: (.+)$", user, re.M).group(1)
            if "clamp" in imp:
                body = "test('inside', () => { expect(clamp(5, 0, 10)).toBe(5) })\ntest('below', () => { expect(clamp(-1, 0, 10)).toBe(0) })\n"
            else:  # pageCount: 올림이어야 한다고 기대 → 결함 검출, 0 나누기도 예외 기대
                body = "test('normal', () => { expect(pageCount(10, 3)).toBe(4) })\ntest('zero', () => { expect(() => pageCount(1, 0)).toThrow() })\n"
            return {"code": f"{imp}\n\n{body}", "rationale": "정상·경계"}
        if "결함" in user:
            return {"findings": []}
        return {"cause": "c", "impact": "i", "condition": "c", "recommendation": "r", "confidence": "low", "patch": None}


def test_generate_and_run_jest_in_sandbox(client, user):
    llm.set_provider(FakeJestLLM())
    p = new_project(client, "jest", JS_PROJECT)
    aid = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True, "generateTests": True}).json()["id"]
    while worker.run_once():
        pass
    tests = client.get(f"/api/analyses/{aid}/tests").json()
    by_fn = {c["function"]: c for c in tests["cases"]}
    assert set(by_fn) == {"clamp", "pageCount"}
    cl, pc = by_fn["clamp"], by_fn["pageCount"]
    assert cl["framework"] == "jest" and cl["status"] == "passed" and cl["testsPassed"] == 2, cl
    assert "lodash" in cl["output"]  # 설치되지 않은 패키지는 가짜 모듈로 대체
    assert cl["coverage"] is not None
    assert pc["status"] == "failed" and pc["testsFailed"] == 2 and "Expected: 4" in pc["output"]
