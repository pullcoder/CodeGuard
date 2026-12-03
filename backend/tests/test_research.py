import re
from pathlib import Path

from app.research import evaluate as ev
from app.research import testgen_eval as tg

DATASET = Path(__file__).resolve().parents[2] / "research" / "datasets" / "codeguard-mini"


def test_score_one_finding_one_label():
    meta = {"line_tolerance": 2, "labels": [{"path": "a.py", "line": 8, "cwe": "CWE-377"}, {"path": "a.py", "line": 9, "cwe": "CWE-78"}], "negatives": []}
    r = ev.ModeResult("x", [ev.Finding("a.py", 9, 9, "r", "CWE-78", "semgrep")])
    ev.score(r, meta)
    assert (r.tp, r.fp, r.fn) == (1, 0, 1) and r.matched_labels == [1]  # 같은 CWE 라벨에만 매칭
    r = ev.ModeResult(
        "x", [ev.Finding("a.py", 9, 9, "r", "CWE-78", "s"), ev.Finding("a.py", 9, 9, "r2", "CWE-78", "s"), ev.Finding("b.py", 1, 1, "r", None, "s")]
    )
    ev.score(r, meta)
    assert (r.tp, r.fp, r.fn) == (2, 1, 0)  # 두 번째 탐지는 남은 라벨에 매칭, b.py 는 FP
    assert round(r.precision, 3) == 0.667 and r.recall == 1.0


def test_semgrep_baseline_on_dataset():
    meta, results = ev.evaluate(DATASET, ["semgrep"], None)
    r = results[0]
    assert len(meta["labels"]) == 17
    assert r.tp == 8 and r.negatives_flagged == 2  # 고정 명령 shell=True, 파일 지문 MD5 는 정적 규칙의 오탐


class OracleLLM:
    """정적 분석의 오탐을 알아보고 논리 결함 일부를 찾는 가상의 LLM (결합 방식 계산 검증용)."""

    model_name = "oracle"

    def complete_json(self, system, user):
        if "결함" in user or "모두 찾아라" in user:
            found = []
            for pat in (r"return count // size", r"return sum\(values\) / len\(values\)$"):
                m = re.search(rf"^\s*(\d+) \|\s+{pat}", user, re.M)
                if m:
                    n = int(m.group(1))
                    found.append({"line_start": n, "line_end": n, "severity": "MEDIUM", "title": "0으로 나누기", "message": "m", "cwe": "CWE-369"})
            return {"findings": found}
        fp = "rm -rf /var/cache" in user.split("교체 대상 원본")[1] or "hashlib.md5(data)" in user.split("교체 대상 원본")[1]
        return {"cause": "c", "impact": "i", "condition": "c", "recommendation": "r", "confidence": "medium", "is_false_positive_likely": fp, "patch": None}


def test_combined_keeps_protected_findings_and_adds_logic_findings():
    meta, results = ev.evaluate(DATASET, ["semgrep", "llm", "combined"], OracleLLM())
    by = {r.mode: r for r in results}
    # 명령 실행(CWE-78)·약한 해시(CWE-327)는 AI 가 오탐이라 해도 지우지 않는다
    assert by["combined"].fp == by["semgrep"].fp and by["combined"].negatives_flagged == by["semgrep"].negatives_flagged
    assert by["combined"].tp == by["semgrep"].tp + 2
    assert by["llm"].tp == 2
    md = ev.to_markdown(meta, results, "oracle")
    assert "C. Semgrep + LLM" in md and "| 17 |" in md


def test_mutants():
    src = "def is_pos(x):\n    return x > 0\n\n\ndef other():\n    return 1 + 2\n"
    ms = tg.mutants(src, "is_pos", 10)
    assert [d for d, _ in ms] == ["2행 Gt → GtE", "2행 상수 0 → 1"]
    assert "x >= 0" in ms[0][1] and "return 1 + 2" in ms[0][1]  # 다른 함수는 그대로


class FakeTests:
    model_name = "fake"

    def complete_json(self, system, user):
        name = re.search(r"^함수: (\w+)", user, re.M).group(1)
        body = {
            "add": "def test_add():\n    assert add(2, 3) == 5\n",
            "is_pos": "def test_pos():\n    assert is_pos(1)\n\n\ndef test_neg():\n    assert not is_pos(-1)\n",
        }[name]
        return {"code": f"from calc import {name}\n\n\n{body}", "rationale": "r"}


def test_testgen_eval_mutation_score(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n\n\ndef is_pos(x):\n    return x > 0\n")
    (tmp_path / "labels.json").write_text('{"name": "t", "labels": []}')
    res = {r.function: r for r in tg.evaluate(tmp_path, FakeTests(), 5, 5)}
    assert res["add"].tests_passed == 1 and res["add"].mutants == 1 and res["add"].killed == 1
    # is_pos: x >= 0 변이는 경계값(0) 테스트가 없어 못 잡고, 상수 0→1 변이는 is_pos(1) 이 거짓이 되어 잡는다
    assert res["is_pos"].mutants == 2 and res["is_pos"].killed == 1 and res["is_pos"].mutation_score == 0.5
    md = tg.to_markdown("t", "fake", list(res.values()))
    assert "변이 점수 2/3" in md
    assert res["add"].test_code and res["add"].failures == [] and "실패 테스트 판정" not in md


def test_testgen_eval_records_failures_for_judgement():
    result = {
        "cases": [
            {"name": "test_ok", "outcome": "passed", "message": ""},
            {
                "name": "test_split",
                "outcome": "failed",
                "message": "def test_split():\n>   assert split_fee(10, 0) == 0\nE   ZeroDivisionError: division by zero\n",
            },
        ]
    }
    fs = tg.failures(result)
    assert [f["name"] for f in fs] == ["test_split"]
    assert tg.failures({"error": "테스트 러너를 실행하지 못했습니다."})[0]["outcome"] == "error"
    diff = "def test_x():\n>       assert last([1, 2, 3], 1) == [3]\nE       assert [2, 3] == [3]\nE         Use -v to get more diff\n"
    assert tg._key_line(diff) == "assert [2, 3] == [3]"
    r = tg.FunctionResult("split_fee", "a.py", True, 2, 1, failures=fs)
    md = tg.to_markdown("t", "fake", [r])
    assert "## 실패 테스트 판정" in md and "| `split_fee` | `test_split` | failed | ZeroDivisionError: division by zero | |" in md


WEB = Path(__file__).resolve().parents[2] / "research" / "datasets" / "codeguard-mini-web"


def test_web_dataset_semgrep_baseline():
    meta, results = ev.evaluate(WEB, ["semgrep"], None)
    r = results[0]
    assert len(meta["labels"]) == 19 and r.tp == 12 and r.negatives_flagged == 1  # ETag 용 MD5 는 규칙의 오탐


class WebOracle:
    model_name = "oracle"

    def __init__(self):
        self.languages = set()

    def complete_json(self, system, user):
        m = re.search(r"\(언어: (\w+)\)", user)
        if m:
            self.languages.add(m.group(1))
        if "모두 찾아라" in user or "결함" in user:
            found = []
            for pat in (r"return Math\.floor\(total / size\);", r"return total / size;"):
                m = re.search(rf"^\s*(\d+) \|\s+{pat}", user, re.M)
                if m:
                    n = int(m.group(1))
                    found.append({"line_start": n, "line_end": n, "severity": "MEDIUM", "title": "0으로 나누기", "message": "m", "cwe": "CWE-369"})
            return {"findings": found}
        return {"cause": "c", "impact": "i", "condition": "c", "recommendation": "r", "confidence": "low", "patch": None}


def test_web_dataset_llm_modes_cover_js_and_java():
    o = WebOracle()
    _, results = ev.evaluate(WEB, ["semgrep", "combined"], o)
    by = {r.mode: r for r in results}
    assert by["combined"].tp == by["semgrep"].tp + 2
    assert {"javascript", "java"} <= o.languages


def test_holdout_dataset_is_valid_and_baseline_recorded():
    holdout = DATASET.parent / "codeguard-holdout"
    files, meta = ev.load_dataset(holdout)
    for item in meta["labels"] + meta["negatives"]:
        assert 1 <= item["line"] <= len(files[item["path"]].split("\n")) and files[item["path"]].split("\n")[item["line"] - 1].strip()
    _, results = ev.evaluate(holdout, ["semgrep"], None)
    r = results[0]
    # docs/RESEARCH.md 의 기준선과 같아야 한다. 규칙이 바뀌어 달라지면 문서도 갱신한다 (이 데이터셋으로 규칙을 조정하지 않는다)
    assert (len(meta["labels"]), r.tp, r.fp, r.negatives_flagged) == (29, 14, 5, 5)
