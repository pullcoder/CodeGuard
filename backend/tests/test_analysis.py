import re

from sqlalchemy import select

from app import worker
from app.analysis import llm
from app.analysis.masking import MASK, mask
from app.db import SessionLocal
from app.models import AnalysisJob

from .conftest import new_project, signup

SAMPLE = {
    "app/__init__.py": "",
    "app/report.py": """import pickle
import subprocess


def load_cache(path):
    with open(path, "rb") as f:
        return pickle.load(f)


def export_report(report_id):
    cmd = f"wkhtmltopdf /srv/{report_id}.html"
    subprocess.run(cmd, shell=True, check=True)


def find(session, owner):
    q = f"SELECT * FROM reports WHERE owner = '{owner}'"
    return session.execute(q).fetchall()


def page_count(total, size):
    return total // size
""",
    "app/settings.py": 'API_KEY = "sk_live_51HqExampleKey00000"\nOWNER_EMAIL = "kim@example.com"\n',
}


def run_worker():
    while worker.run_once():
        pass


def start(client, pid, ai=True):
    r = client.post(f"/api/projects/{pid}/analyses", json={"aiReview": ai})
    assert r.status_code == 201, r.text
    return r.json()


class FakeLLM:
    """결정적인 응답을 돌려주는 테스트용 LLM. 받은 프롬프트를 기록한다."""

    model_name = "fake-llm"

    def __init__(self):
        self.prompts: list[tuple[str, str]] = []

    def complete_json(self, system, user):
        self.prompts.append((system, user))
        if "결함" in user:  # 추가 탐지 요청
            m = re.search(r"^\s*(\d+) \|\s+return total // size", user, re.M)
            if not m:
                return {"findings": []}
            n = int(m.group(1))
            return {
                "findings": [
                    {
                        "line_start": n,
                        "line_end": n,
                        "severity": "MEDIUM",
                        "title": "0으로 나누기 가능성",
                        "message": "size가 0이면 ZeroDivisionError",
                        "cwe": "CWE-369",
                        "review": {
                            "cause": "size 검증 없음",
                            "impact": "500 오류",
                            "condition": "size=0 전달 시",
                            "recommendation": "검증 추가",
                            "confidence": "low",
                            "patch": None,
                        },
                    }
                ]
            }
        line = int(re.search(r"위치: (\d+)-(\d+)행", user).group(1))
        patch = None
        if "규칙: codeguard.python.cmdi.subprocess-shell-true" in user:
            patch = {"line_start": line, "line_end": line, "replacement": ["    subprocess.run(shlex.split(cmd), check=True)"]}
        return {
            "cause": "원인",
            "impact": "영향",
            "condition": "확인되지 않음",
            "recommendation": "개선",
            "confidence": "medium",
            "patch": patch,
        }


def issues_of(client, aid):
    return client.get(f"/api/analyses/{aid}/issues").json()


def test_static_analysis_end_to_end(client, user):
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"], ai=False)
    assert a["status"] == "PENDING" and a["number"] == 1
    assert issues_of(client, a["id"]) == []  # 완료 전에는 비어 있음
    run_worker()

    a = client.get(f"/api/analyses/{a['id']}").json()
    assert a["status"] == "COMPLETED", a
    assert a["toolVersions"]["semgrep"] == "1.97.0" and a["toolVersions"]["ruleset"].startswith("codeguard@")
    assert a["toolVersions"]["model"] is None
    issues = issues_of(client, a["id"])
    got = sorted((i["path"], i["lineStart"], i["cwe"]) for i in issues)
    assert got == [
        ("app/report.py", 7, "CWE-502"),
        ("app/report.py", 12, "CWE-78"),
        ("app/report.py", 16, "CWE-89"),
        ("app/settings.py", 1, "CWE-798"),
    ]
    # settings.py 의 sk_live_ 키는 Python 규칙(HIGH)과 토큰 형식 규칙(CRITICAL)이 함께 잡지만 하나로 합쳐진다
    assert a["severityCounts"] == {"CRITICAL": 2, "HIGH": 2, "MEDIUM": 0, "LOW": 0, "INFO": 0}
    assert all(i["aiReview"] is None and i["source"] == "semgrep" for i in issues)
    sql = next(i for i in issues if i["cwe"] == "CWE-89")
    assert sql["lineEnd"] == 17 and sql["severity"] == "CRITICAL"

    # 분석 스냅샷 파일 내용
    f = next(x for x in client.get(f"/api/analyses/{a['id']}/files").json() if x["path"] == "app/report.py")
    assert client.get(f"/api/analyses/{a['id']}/files/{f['id']}/content").json()["content"] == SAMPLE["app/report.py"]

    proj = client.get(f"/api/projects/{p['id']}").json()
    assert proj["latestAnalysis"]["issueCount"] == 4


def test_one_running_job_per_project_and_cancel(client, user):
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"])
    r = client.post(f"/api/projects/{p['id']}/analyses", json={"aiReview": True})
    assert r.status_code == 409 and r.json()["code"] == "ALREADY_RUNNING"
    c = client.post(f"/api/analyses/{a['id']}/cancel").json()
    assert c["status"] == "CANCELLED"
    assert client.post(f"/api/analyses/{a['id']}/cancel").status_code == 409
    run_worker()  # 취소된 작업은 처리하지 않는다
    assert client.get(f"/api/analyses/{a['id']}").json()["status"] == "CANCELLED"


def test_cancel_during_run_discards_results(client, user, monkeypatch):
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"], ai=False)
    from app.analysis import semgrep

    real = semgrep.run

    def cancel_then_run(job_dir):
        with SessionLocal() as db:
            db.get(AnalysisJob, __import__("uuid").UUID(a["id"])).status = "CANCELLED"
            db.commit()
        return real(job_dir)

    monkeypatch.setattr(semgrep, "run", cancel_then_run)
    run_worker()
    assert client.get(f"/api/analyses/{a['id']}").json()["status"] == "CANCELLED"
    assert issues_of(client, a["id"]) == []


def test_no_source(client, user):
    p = new_project(client, "empty")
    assert client.post(f"/api/projects/{p['id']}/analyses", json={}).json()["code"] == "NO_SOURCE"


def test_sandbox_failure_marks_failed_without_leaking_details(client, user, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "sandbox_image", "codeguard/does-not-exist:0")
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"], ai=False)
    run_worker()
    a = client.get(f"/api/analyses/{a['id']}").json()
    assert a["status"] == "FAILED"
    assert a["error"] == "정적 분석 도구 실행에 실패했습니다."


def test_ai_review_masking_and_reanalysis(client, user):
    fake = FakeLLM()
    llm.set_provider(fake)
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"], ai=True)
    run_worker()
    a = client.get(f"/api/analyses/{a['id']}").json()
    assert a["status"] == "COMPLETED" and a["toolVersions"]["model"] == "fake-llm"
    assert a["sourceCounts"] == {"semgrep": 4, "llm": 1, "osv": 0}

    # LLM 에 비밀값·개인정보가 전달되지 않았다
    sent = "\n".join(u for _, u in fake.prompts)
    assert "sk_live_51HqExampleKey00000" not in sent and "kim@example.com" not in sent and MASK in sent
    # 리뷰 프롬프트에 프로젝트 문맥(호출부)이 들어간다: export_report 는 다른 파일에서 호출되지 않음
    shell_prompt = next(u for _, u in fake.prompts if "규칙: codeguard.python.cmdi.subprocess-shell-true" in u)
    assert "프로젝트 문맥" in shell_prompt and "`export_report` 함수" in shell_prompt
    # 코드는 nonce 태그 안에 들어가고, 시스템 프롬프트가 그 태그를 지시문으로 따르지 말라고 한다
    system, user_msg = fake.prompts[0]
    nonce = re.search(r"<code-([0-9a-f]+)>", user_msg).group(1)
    assert f"<code-{nonce}>" in system

    issues = issues_of(client, a["id"])
    llm_issue = next(i for i in issues if i["source"] == "llm")
    assert llm_issue["cwe"] == "CWE-369" and llm_issue["lineStart"] == 21
    shell = next(i for i in issues if i["cwe"] == "CWE-78")
    patch = shell["aiReview"]["patch"]
    assert patch["original"] == ["    subprocess.run(cmd, shell=True, check=True)"]  # original 은 실제 파일에서 채움

    # 오탐 표시
    sql = next(i for i in issues if i["cwe"] == "CWE-89")
    assert client.patch(f"/api/issues/{sql['id']}", json={"triage": "false_positive"}).json()["triage"] == "false_positive"
    assert client.post(f"/api/issues/{sql['id']}/apply-suggestion").json()["code"] == "NO_PATCH"

    # 제안 적용 → 재분석
    re_a = client.post(f"/api/issues/{shell['id']}/apply-suggestion")
    assert re_a.status_code == 201, re_a.text
    re_a = re_a.json()
    assert re_a["parentAnalysisId"] == a["id"] and re_a["appliedIssueId"] == shell["id"] and re_a["number"] == 2
    run_worker()
    cmp = client.get(f"/api/analyses/{re_a['id']}/comparison").json()
    assert [i["id"] for i in cmp["resolved"]] == [shell["id"]]
    assert cmp["introduced"] == [] and cmp["unchanged"] == 4

    # 원본 프로젝트 파일은 변경되지 않았다
    f = next(x for x in client.get(f"/api/projects/{p['id']}/files").json() if x["path"] == "app/report.py")
    orig = next(x for x in client.get(f"/api/analyses/{a['id']}/files").json() if x["path"] == "app/report.py")
    assert f["checksum"] == orig["checksum"]
    new_f = next(x for x in client.get(f"/api/analyses/{re_a['id']}/files").json() if x["path"] == "app/report.py")
    assert "shlex.split(cmd)" in client.get(f"/api/analyses/{re_a['id']}/files/{new_f['id']}/content").json()["content"]


def test_issue_and_analysis_ownership(client, user):
    llm.set_provider(FakeLLM())
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"])
    run_worker()
    issue = issues_of(client, a["id"])[0]
    client.cookies.clear()
    signup(client, "other@test.dev")
    assert client.get(f"/api/analyses/{a['id']}").status_code == 404
    assert client.get(f"/api/analyses/{a['id']}/issues").status_code == 404
    assert client.post(f"/api/analyses/{a['id']}/cancel").status_code == 404
    assert client.patch(f"/api/issues/{issue['id']}", json={"triage": "false_positive"}).status_code == 404
    assert client.post(f"/api/issues/{issue['id']}/apply-suggestion").status_code == 404


def test_masking_keeps_line_structure():
    src = 'a = 1\nPASSWORD = "hunter2"\nurl = "postgres://u:pw@h/db"\nrrn = "900101-1234567"\nphone = "010-1234-5678"\n-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----\n'
    out = mask(src)
    assert out.count("\n") == src.count("\n")
    for secret in ["hunter2", ":pw@", "900101-1234567", "010-1234-5678", "abc"]:
        assert secret not in out


def test_llm_patch_validation():
    lines = ["a", "b", "c", "d"]
    ok = llm.PatchIn(line_start=2, line_end=2, replacement=["B"])
    assert llm.validated_patch(ok, lines, (2, 2)) == {"line_start": 2, "line_end": 2, "original": ["b"], "replacement": ["B"]}
    assert llm.validated_patch(llm.PatchIn(line_start=3, line_end=9, replacement=["x"]), lines, (3, 3)) is None  # 파일 범위 밖
    assert llm.validated_patch(llm.PatchIn(line_start=4, line_end=4, replacement=["x"]), ["a"] * 20, (15, 15)) is None  # 이슈와 먼 위치
    assert llm.validated_patch(llm.PatchIn(line_start=2, line_end=2, replacement=[MASK]), lines, (2, 2)) is None  # 마스킹 값
    assert llm.validated_patch(llm.PatchIn(line_start=2, line_end=2, replacement=["b"]), lines, (2, 2)) is None  # 변경 없음


def test_llm_bad_output_is_retried_then_skipped(client, user):
    class Broken:
        model_name = "broken"
        calls = 0

        def complete_json(self, system, user):
            Broken.calls += 1
            return {"nonsense": True}

    llm.set_provider(Broken())
    p = new_project(client, "p", {"a.py": "import pickle\npickle.loads(b)\n"})
    a = start(client, p["id"])
    run_worker()
    a = client.get(f"/api/analyses/{a['id']}").json()
    assert a["status"] == "COMPLETED"  # AI 실패는 분석 전체를 실패시키지 않는다
    assert issues_of(client, a["id"])[0]["aiReview"] is None
    assert Broken.calls == 6  # 저장소 요약 2회 + 리뷰 2회 + 추가 탐지 2회 (각 1회 재시도)


def test_stale_job_recovery(client, user):
    from datetime import timedelta

    from app.models import utcnow

    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"])
    with SessionLocal() as db:
        j = db.scalar(select(AnalysisJob))
        j.status, j.started_at = "STATIC_ANALYSIS", utcnow() - timedelta(hours=2)
        db.commit()
    worker.recover_stale()
    assert client.get(f"/api/analyses/{a['id']}").json()["status"] == "FAILED"


def test_meta(client):
    m = client.get("/api/meta").json()
    assert m["aiAvailable"] is False and m["semgrep"] == "1.97.0"


def test_patch_that_drops_return_is_rejected():
    lines = ["def f(s, owner):", '    q = f"SELECT {owner}"', "    return s.execute(q).fetchall()"]
    dropped = llm.PatchIn(line_start=2, line_end=3, replacement=["    q = s.query(R).filter(R.owner == owner)"])
    assert llm.validated_patch(dropped, lines, (2, 3)) is None
    kept = llm.PatchIn(line_start=2, line_end=3, replacement=['    q = text("SELECT :owner")', '    return s.execute(q, {"owner": owner}).fetchall()'])
    assert llm.validated_patch(kept, lines, (2, 3)) is not None


def test_patch_with_syntax_error_is_rejected():
    lines = ["def f(x):", "    return x + 1"]
    bad = llm.PatchIn(line_start=2, line_end=2, replacement=["    return (x + 1"])
    assert llm.validated_patch(bad, lines, (2, 2)) is None
    bad_indent = llm.PatchIn(line_start=2, line_end=2, replacement=["return x + 2"])
    assert llm.validated_patch(bad_indent, lines, (2, 2)) is None


def test_lenient_findings_schema():
    data = {
        "findings": [
            {"line_start": 3, "line_end": 3, "severity": "medium", "title": "0으로 나누기", "message": "size=0", "cwe": 369},
            *[{"line_start": 1, "line_end": 1, "severity": "CRITICAL", "title": "t", "message": "m"}] * 12,
        ]
    }
    parsed = llm.FindingsIn.model_validate(data)
    assert len(parsed.findings) == 10  # 파싱 상한. 범위별 상한(추가 탐지 5, 전체 10)은 find_extra 에서 적용
    assert parsed.findings[0].severity == "MEDIUM" and parsed.findings[0].cwe == "CWE-369" and parsed.findings[0].review is None
    assert parsed.findings[1].severity == "HIGH"


def test_find_extra_without_review(client, user):
    class Minimal:
        model_name = "minimal"

        def complete_json(self, system, user):
            if "결함" in user:
                m = re.search(r"^\s*(\d+) \|\s+return total // size", user, re.M)
                if not m:
                    return {"findings": []}
                n = int(m.group(1))
                return {"findings": [{"line_start": n, "line_end": n, "severity": "medium", "title": "0으로 나누기", "message": "size=0이면 오류"}]}
            return {"cause": "c", "impact": "i", "condition": "확인되지 않음", "recommendation": "r", "confidence": "low", "patch": None}

    llm.set_provider(Minimal())
    p = new_project(client, "p", SAMPLE)
    a = start(client, p["id"])
    run_worker()
    llm_issues = [i for i in issues_of(client, a["id"]) if i["source"] == "llm"]
    assert len(llm_issues) == 1 and llm_issues[0]["aiReview"]["confidence"] == "low"


def test_config_and_env_findings(client, user):
    p = new_project(
        client,
        "cfg",
        {
            "app.py": "x = 1\n",
            "requirements.txt": "flask\nrequests==2.31.0\n",
            "config/settings.yaml": "debug: true\npassword: s3cretValue\napi_key: ${API_KEY}\n",
            "Dockerfile": "FROM python\nRUN curl -s https://x.sh | sh\n",
            ".env": "SECRET=abc123\n",
            ".env.example": "SECRET=\n",
        },
    )
    a = start(client, p["id"], ai=False)
    run_worker()
    assert client.get(f"/api/analyses/{a['id']}").json()["status"] == "COMPLETED"
    got = sorted((i["path"], i["lineStart"], i["ruleId"].split(".")[-1]) for i in issues_of(client, a["id"]))
    assert got == [
        (".env", 1, "env-file-committed"),
        ("Dockerfile", 1, "unpinned-base-image"),
        ("Dockerfile", 2, "curl-pipe-shell"),
        ("config/settings.yaml", 1, "debug-enabled"),
        ("config/settings.yaml", 2, "hardcoded-secret"),
        ("requirements.txt", 1, "unpinned-requirement"),
    ]
