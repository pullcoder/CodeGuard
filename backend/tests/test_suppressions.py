"""오탐 기억(프로젝트별 억제)과 AI 오탐 판단."""

import re

from app import worker
from app.analysis import llm
from app.analysis.pipeline import clean_extra

from .conftest import new_project, signup, upload

SRC = {
    "app/__init__.py": "",
    "app/tasks.py": 'import subprocess\nimport hashlib\n\n\ndef cleanup():\n    subprocess.run("rm -rf /var/cache/app", shell=True)\n\n\ndef etag(body):\n    return hashlib.md5(body).hexdigest()\n\n\ndef run(cmd):\n    subprocess.run(cmd, shell=True)\n',
}


def analyze(client, pid, ai=False):
    aid = client.post(f"/api/projects/{pid}/analyses", json={"aiReview": ai}).json()["id"]
    while worker.run_once():
        pass
    return client.get(f"/api/analyses/{aid}").json(), client.get(f"/api/analyses/{aid}/issues").json()


def by_line(issues, line):
    return next(i for i in issues if i["lineStart"] == line)


def test_false_positive_is_remembered_in_next_analysis(client, user):
    p = new_project(client, "p", SRC)
    a1, issues = analyze(client, p["id"])
    cleanup = by_line(issues, 6)
    r = client.patch(f"/api/issues/{cleanup['id']}", json={"triage": "false_positive"})
    assert r.json()["triage"] == "false_positive" and r.json()["triageBy"] == "user"
    a1 = client.get(f"/api/analyses/{a1['id']}").json()
    assert a1["falsePositiveCount"] == 1 and a1["issueCount"] == len(issues) - 1  # 요약은 열린 이슈만

    a2, issues2 = analyze(client, p["id"])
    again = by_line(issues2, 6)
    assert again["triage"] == "false_positive" and again["triageBy"] == "memory"
    assert by_line(issues2, 14)["triage"] == "open"  # 같은 규칙의 다른 줄은 그대로
    assert a2["falsePositiveCount"] == 1

    sup = client.get(f"/api/projects/{p['id']}/suppressions").json()
    assert [(s["kind"], s["path"]) for s in sup] == [("issue", "app/tasks.py")]
    # 기억 삭제 → 기억으로 처리됐던 이슈가 다시 열린다
    assert client.delete(f"/api/projects/{p['id']}/suppressions/{sup[0]['id']}").status_code == 204
    assert by_line(client.get(f"/api/analyses/{a2['id']}/issues").json(), 6)["triage"] == "open"


def test_reopen_forgets(client, user):
    p = new_project(client, "p", SRC)
    _, issues = analyze(client, p["id"])
    iid = by_line(issues, 6)["id"]
    client.patch(f"/api/issues/{iid}", json={"triage": "false_positive"})
    client.patch(f"/api/issues/{iid}", json={"triage": "open"})
    assert client.get(f"/api/projects/{p['id']}/suppressions").json() == []
    _, issues2 = analyze(client, p["id"])
    assert by_line(issues2, 6)["triage"] == "open"


def test_suppress_rule_for_project(client, user):
    p = new_project(client, "p", SRC)
    _, issues = analyze(client, p["id"])
    target = by_line(issues, 6)
    changed = client.post(f"/api/issues/{target['id']}/suppress-rule").json()
    assert {i["lineStart"] for i in changed} == {6, 14} and all(i["triageBy"] == "rule" for i in changed)
    _, issues2 = analyze(client, p["id"])
    assert all(i["triage"] == "false_positive" for i in issues2 if i["ruleId"] == target["ruleId"])
    assert by_line(issues2, 10)["triage"] == "open"  # 다른 규칙은 영향 없음


def test_suppressions_are_per_project_and_owner(client, user):
    p = new_project(client, "p", SRC)
    _, issues = analyze(client, p["id"])
    client.patch(f"/api/issues/{by_line(issues, 6)['id']}", json={"triage": "false_positive"})
    q = new_project(client, "q", SRC)
    _, other = analyze(client, q["id"])
    assert by_line(other, 6)["triage"] == "open"  # 다른 프로젝트에는 적용되지 않음
    client.cookies.clear()
    signup(client, "x@test.dev")
    assert client.get(f"/api/projects/{p['id']}/suppressions").status_code == 404


class JudgeLLM:
    """상수 명령·ETag 해시는 오탐으로, 외부 입력 명령은 실제 문제로 판단하는 가상의 LLM."""

    model_name = "judge"

    def complete_json(self, system, user):
        if "저장소의 개요" in user:
            return {"summary": "s"}
        if "결함" in user:
            return {"findings": []}
        original = user.split("교체 대상 원본")[1]
        fp = "rm -rf /var/cache" in original or "md5(body)" in original
        return {
            "is_false_positive_likely": fp,
            "cause": "c",
            "impact": "i",
            "condition": "상수만 사용" if fp else "외부 입력",
            "recommendation": "r",
            "confidence": "high",
            "patch": None,
        }


def test_ai_false_positive_judgement(client, user):
    llm.set_provider(JudgeLLM())
    p = new_project(client, "p", SRC)
    a, issues = analyze(client, p["id"], ai=True)
    # 명령 실행·약한 해시는 고위험이라 AI 가 오탐이라 해도 열린 채로 두고 의견만 남긴다
    for line in (6, 10):
        assert by_line(issues, line)["triage"] == "open" and by_line(issues, line)["aiReview"]["falsePositiveLikely"]
    assert by_line(issues, 14)["triage"] == "open" and not by_line(issues, 14)["aiReview"]["falsePositiveLikely"]
    assert a["falsePositiveCount"] == 0


def test_ai_may_dismiss_only_low_risk_findings():
    fp = llm.Review("c", "i", "상수만 사용", "r", "high", None, True)
    assert llm.ai_may_dismiss("CWE-396", fp) and llm.ai_may_dismiss(None, fp)
    assert not llm.ai_may_dismiss("CWE-798", fp) and not llm.ai_may_dismiss("CWE-502", fp)
    assert not llm.ai_may_dismiss("CWE-396", llm.Review("c", "i", "c", "r", "low", None, True))
    assert not llm.ai_may_dismiss("CWE-396", llm.Review("c", "i", "c", "r", "high", None, False))


def test_memory_skips_ai_review(client, user):
    calls = []

    class Counting(JudgeLLM):
        def complete_json(self, system, user):
            if "교체 대상 원본" in user:
                calls.append(re.search(r"위치: (\d+)", user).group(1))
            return super().complete_json(system, user)

    p = new_project(client, "p", SRC)
    _, issues = analyze(client, p["id"])
    client.patch(f"/api/issues/{by_line(issues, 14)['id']}", json={"triage": "false_positive"})
    llm.set_provider(Counting())
    analyze(client, p["id"], ai=True)
    assert "14" not in calls and "6" in calls  # 기억된 오탐은 AI 리뷰를 건너뛴다


def test_clean_extra_dedupes_and_fixes():
    lines = ["Scanner sc = new Scanner(System.in);", "", "w = sc.nextInt();", "h = sc.nextInt();"]
    rv = llm.Review("c", "i", "c", "r", "low", None)
    xs = [
        llm.ExtraFinding(2, 2, "MEDIUM", "정수 입력 처리", "실수 입력 가능", "CWE-78", rv, False),
        llm.ExtraFinding(3, 3, "MEDIUM", "정수 입력 처리", "실수 입력 가능", "CWE-78", rv, False),
        llm.ExtraFinding(4, 4, "HIGH", "명령 실행", "exec 로 셸 명령 실행", "CWE-78", rv, True),
        llm.ExtraFinding(4, 4, "MEDIUM", "엉뚱한 분류", "입력 검증 없음", "CWE-89", rv, True),
    ]
    out = clean_extra(xs, lines)
    assert [x.title for x in out] == ["정수 입력 처리", "명령 실행", "엉뚱한 분류"]  # 같은 제목 중복 제거
    first = out[0]
    assert first.line_start in (1, 3) and first.severity == "LOW" and first.cwe is None  # 빈 줄 보정, 리뷰 없음 → LOW·CWE 제거
    assert out[1].cwe == "CWE-78" and out[1].severity == "HIGH"
    assert out[2].cwe is None  # 설명과 맞지 않는 CWE 제거


def test_reupload_keeps_memory(client, user):
    p = new_project(client, "p", SRC)
    _, issues = analyze(client, p["id"])
    client.patch(f"/api/issues/{by_line(issues, 6)['id']}", json={"triage": "false_positive"})
    upload(client, p["id"], {**SRC, "app/extra.py": "x = 1\n"})  # 코드를 다시 올려도 같은 줄이면 기억이 적용된다
    _, issues2 = analyze(client, p["id"])
    assert by_line([i for i in issues2 if i["path"] == "app/tasks.py"], 6)["triageBy"] == "memory"


def test_clean_extra_drops_division_by_literal():
    lines = ["surtax = product / 10;", "avg = total / count;", "r = a % (3);"]
    rv = llm.Review("c", "i", "c", "r", "low", None)
    xs = [
        llm.ExtraFinding(1, 1, "MEDIUM", "0으로 나누기 오류", "상품 가격이 0이면 오류", None, rv, False),
        llm.ExtraFinding(2, 2, "MEDIUM", "0으로 나누기", "count 가 0이면 오류", "CWE-369", rv, True),
        llm.ExtraFinding(3, 3, "LOW", "Division by zero", "a may be zero", None, rv, False),
    ]
    out = clean_extra(xs, lines)
    assert [x.line_start for x in out] == [2]  # 제수가 0이 아닌 상수인 줄은 버리고 변수 제수는 유지


class Scripted:
    model_name = "fake"

    def __init__(self, answers):
        self.answers = list(answers)

    def complete_json(self, system, user):
        return self.answers.pop(0)


BASE = {"cause": "원인", "impact": "영향", "condition": "조건", "recommendation": "개선", "confidence": "medium"}


def test_review_placeholder_echo_is_retried_then_rejected():
    echo = {**BASE, "cause": "코드에서 확인되지 않음", "impact": "악용되거나 오동작할 때의 영향"}
    good = {**BASE, "cause": "CDN 스크립트에 integrity 가 없다"}
    rv = llm.review_issue(Scripted([echo, good]), "<script src=x></script>\n", "a.html", 1, 1, "t", "m", "r", language="html")
    assert rv.cause.startswith("CDN")
    try:
        llm.review_issue(Scripted([echo, echo]), "<script src=x></script>\n", "a.html", 1, 1, "t", "m", "r", language="html")
        raise AssertionError("설명문 베끼기 응답이 채택됨")
    except llm.LLMError:
        pass


def test_review_text_saying_safe_sets_false_positive():
    safe = {
        **BASE,
        "cause": "값이 사용자 입력이 아닌 상수로 구성되어 있습니다. 따라서 XSS 공격의 위험이 없습니다.",
        "recommendation": "문제 없이 유지할 수 있습니다.",
    }
    rv = llm.review_issue(Scripted([safe]), "el.innerHTML = '<b>x</b>';\n", "a.js", 1, 1, "t", "m", "r", language="javascript")
    assert rv.false_positive_likely and rv.patch is None
    risky = {**BASE, "cause": "사용자 입력이 포함되어 XSS 공격의 위험이 있습니다."}
    rv2 = llm.review_issue(Scripted([risky]), "el.innerHTML = q;\n", "a.js", 1, 1, "t", "m", "r", language="javascript")
    assert not rv2.false_positive_likely


def test_ruleset_version_ignores_line_endings(tmp_path, monkeypatch):
    from app.analysis import semgrep
    from app.config import get_settings

    (tmp_path / "a.yml").write_bytes(b"rules:\n  - id: x\n")
    monkeypatch.setattr(get_settings(), "rules_dir", tmp_path)
    semgrep.ruleset_version.cache_clear()
    v1 = semgrep.ruleset_version()
    (tmp_path / "a.yml").write_bytes(b"rules:\r\n  - id: x\r\n")
    semgrep.ruleset_version.cache_clear()
    try:
        assert semgrep.ruleset_version() == v1
    finally:
        semgrep.ruleset_version.cache_clear()
