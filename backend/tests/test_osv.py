"""의존성 파싱과 OSV 취약점 조회 (네트워크는 가짜 응답으로 대체)."""

import json

import httpx
import pytest

from app import worker
from app.analysis import deps, osv
from app.config import get_settings

from .conftest import new_project

REQ = "flask==0.12\n# 주석\nrequests>=2.0\nDjango[bcrypt]==3.2.0 ; python_version>'3.8'\n-r other.txt\n"
PKG = json.dumps(
    {"dependencies": {"lodash": "4.17.4", "express": "^4.16.0", "left-pad": "*", "x": "git+https://e/x.git"}, "devDependencies": {"jest": "~29.0.0"}},
    indent=2,
)
POM = """<project>
  <properties><jackson.version>2.9.8</jackson.version></properties>
  <dependencies>
    <dependency>
      <groupId>com.fasterxml.jackson.core</groupId>
      <artifactId>jackson-databind</artifactId>
      <version>${jackson.version}</version>
    </dependency>
    <dependency>
      <groupId>junit</groupId><artifactId>junit</artifactId><version>[4.0,5.0)</version>
    </dependency>
  </dependencies>
</project>
"""
GRADLE = "dependencies {\n  implementation 'org.apache.logging.log4j:log4j-core:2.14.1'\n  // implementation 'a:b:1.0'\n  implementation \"c:d:1.+\"\n}\n"
PYPROJECT = '[project]\nname = "x"\ndependencies = ["pyyaml==5.3", "click>=8"]\n[tool.poetry.dependencies]\npython = "^3.12"\nurllib3 = "^1.26.4"\n'


def test_parsers():
    r = deps.parse("requirements.txt", REQ)
    assert [(d.name, d.version, d.line) for d in r] == [("flask", "0.12", 1), ("django", "3.2.0", 4)]
    p = deps.parse("web/package.json", PKG)
    assert {(d.name, d.version, d.ranged) for d in p} == {("lodash", "4.17.4", False), ("express", "4.16.0", True), ("jest", "29.0.0", True)}
    assert next(d for d in p if d.name == "lodash").line == 3
    m = deps.parse("pom.xml", POM)
    assert [(d.name, d.version) for d in m] == [("com.fasterxml.jackson.core:jackson-databind", "2.9.8")]
    assert "jackson-databind" in POM.split("\n")[m[0].line - 1]
    g = deps.parse("build.gradle", GRADLE)
    assert [(d.name, d.version, d.line) for d in g] == [("org.apache.logging.log4j:log4j-core", "2.14.1", 2)]
    y = deps.parse("pyproject.toml", PYPROJECT)
    assert {(d.name, d.version, d.ranged) for d in y} == {("pyyaml", "5.3", False), ("urllib3", "1.26.4", True)}
    assert deps.parse("README.md", "flask==1.0") == []


VULN = {
    "id": "GHSA-aaaa-bbbb-cccc",
    "aliases": ["CVE-2019-10744"],
    "summary": "Prototype Pollution in lodash",
    "database_specific": {"severity": "CRITICAL", "cwe_ids": ["CWE-1321"]},
    "affected": [{"package": {"ecosystem": "npm", "name": "lodash"}, "ranges": [{"type": "SEMVER", "events": [{"introduced": "0"}, {"fixed": "4.17.12"}]}]}],
}
VULN2 = {
    "id": "GHSA-dddd",
    "summary": "Command injection",
    "database_specific": {"severity": "HIGH"},
    "affected": [{"package": {"ecosystem": "npm", "name": "lodash"}, "ranges": [{"events": [{"fixed": "4.17.21"}]}]}],
}
EXPRESS = {"id": "GHSA-eeee", "summary": "Open redirect", "database_specific": {"severity": "MODERATE"}}


def fake_osv(calls: list):
    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, req.content.decode()))
        if req.url.path == "/v1/querybatch":
            body = json.loads(req.content)
            out = []
            for q in body["queries"]:
                name = q["package"]["name"]
                out.append(
                    {"vulns": [{"id": "GHSA-aaaa-bbbb-cccc"}, {"id": "GHSA-dddd"}]}
                    if name == "lodash"
                    else {"vulns": [{"id": "GHSA-eeee"}]}
                    if name == "express"
                    else {}
                )
            return httpx.Response(200, json={"results": out})
        vid = req.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, json={"GHSA-aaaa-bbbb-cccc": VULN, "GHSA-dddd": VULN2, "GHSA-eeee": EXPRESS}[vid])

    return httpx.Client(base_url="https://osv.test", transport=httpx.MockTransport(handler))


def test_query_and_describe():
    calls: list = []
    ds = deps.parse("package.json", PKG)
    res = osv.query(ds, fake_osv(calls))
    lodash = next(i for i, d in enumerate(ds) if d.name == "lodash")
    sev, title, msg, cwe = osv.describe(ds[lodash], res[lodash])
    assert sev == "CRITICAL" and cwe == "CWE-1321" and "lodash@4.17.4" in title
    assert "CVE-2019-10744" in msg and "4.17.21 이상" in msg
    express = next(i for i, d in enumerate(ds) if d.name == "express")
    sev2, _, msg2, _ = osv.describe(ds[express], res[express])
    assert sev2 == "LOW" and "하한 기준" in msg2  # 범위 지정 버전은 낮춰서 표시
    # 보내는 내용은 생태계·이름·버전뿐
    sent = json.loads(calls[0][2])
    assert set(sent["queries"][0]) == {"package", "version"} and set(sent["queries"][0]["package"]) == {"ecosystem", "name"}


def test_query_error():
    c = httpx.Client(base_url="https://osv.test", transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(osv.OsvError):
        osv.query(deps.parse("package.json", PKG), c)


@pytest.fixture
def cve_on(monkeypatch):
    calls: list = []
    monkeypatch.setattr(get_settings(), "cve_lookup", True)
    monkeypatch.setattr(osv, "_client", lambda: fake_osv(calls))
    return calls


def run(client, pid):
    aid = client.post(f"/api/projects/{pid}/analyses", json={"aiReview": False}).json()["id"]
    while worker.run_once():
        pass
    return client.get(f"/api/analyses/{aid}").json(), client.get(f"/api/analyses/{aid}/issues").json()


SRC = {"app.js": "module.exports = 1;\n", "package.json": PKG}


def test_pipeline_reports_vulnerable_dependencies(client, user, cve_on):
    p = new_project(client, "p", SRC)
    a, issues = run(client, p["id"])
    osv_issues = [i for i in issues if i["source"] == "osv"]
    assert {i["title"].split(": ")[1] for i in osv_issues} == {"lodash@4.17.4", "express@4.16.0"}
    assert a["depScan"] == {"status": "ok", "packages": 3, "vulnerable": 2}
    assert a["sourceCounts"]["osv"] == 2
    assert all(i["path"] == "package.json" and i["aiReview"] is None for i in osv_issues)
    assert not any("app.js" in c[2] for c in cve_on)  # 소스코드·경로는 보내지 않는다


def test_pipeline_cve_off_by_default(client, user):
    p = new_project(client, "p", SRC)
    a, issues = run(client, p["id"])
    assert a["depScan"] is None and not [i for i in issues if i["source"] == "osv"]
    assert client.get("/api/meta").json()["cveLookup"] is False


def test_pipeline_osv_failure_keeps_analysis(client, user, monkeypatch):
    monkeypatch.setattr(get_settings(), "cve_lookup", True)
    monkeypatch.setattr(osv, "_client", lambda: httpx.Client(base_url="https://osv.test", transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    p = new_project(client, "p", SRC)
    a, _ = run(client, p["id"])
    assert a["status"] == "COMPLETED" and a["depScan"]["status"] == "failed"
