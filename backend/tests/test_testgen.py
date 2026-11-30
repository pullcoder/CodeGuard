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
    def area(self):
        return 1
""",
    "app/web.py": """from fastapi import APIRouter

router = APIRouter()


@router.get("/x")
def handler():
    return {}
""",
    "tests/test_existing.py": "def test_a():\n    assert True\n",
}


def test_select_targets_skips_methods_routes_and_tests():
    idx = context.build_index(PROJECT)
    names = [t.func.qualname for t in testgen.select_targets(idx, {"app/calc.py": {2}}, 10)]
    assert names == ["page_count", "clamp"]  # 이슈가 있는 함수가 먼저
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
            name = re.search(r"^함수: (\w+)", user, re.M).group(1)
            if name == "page_count":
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
    assert set(by_fn) == {"page_count", "clamp"}
    # page_count: 10//3 은 3 이므로 test_normal 실패, size=0 은 ZeroDivisionError 라 test_zero_size 실패 → 결함 검출
    pc = by_fn["page_count"]
    assert pc["status"] == "failed" and pc["testsTotal"] == 2 and pc["testsFailed"] == 2
    assert "ZeroDivisionError" in pc["output"]
    cl = by_fn["clamp"]
    assert cl["status"] == "passed" and cl["testsPassed"] == 2
    assert 0 < cl["coverage"] < 100  # x > hi 분기는 실행되지 않음
    s = tests["summary"]
    assert s["generated"] == 2 and s["passed"] == 1 and s["failed"] == 1 and s["coverage"] is not None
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
