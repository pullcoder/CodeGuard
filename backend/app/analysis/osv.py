"""공개 취약점 DB(OSV, https://osv.dev) 조회.

전송하는 값: 생태계(PyPI·npm·Maven), 패키지 이름, 버전. 소스코드·파일 경로·사용자 정보는 보내지 않는다.
CG_CVE_LOOKUP=true 일 때만 사용한다.
"""

import logging
import re
from dataclasses import dataclass, field

import httpx

from ..config import get_settings
from .deps import Dependency

log = logging.getLogger(__name__)

BATCH = 500  # OSV querybatch 한 번에 보낼 수 있는 최대 질의 수 (1000) 보다 작게
SEVERITY = {"CRITICAL": "CRITICAL", "HIGH": "HIGH", "MODERATE": "MEDIUM", "MEDIUM": "MEDIUM", "LOW": "LOW"}
RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


class OsvError(Exception):
    pass


@dataclass
class Vuln:
    id: str
    aliases: list[str]
    summary: str
    severity: str
    cwe: str | None
    fixed: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        """CVE 번호가 있으면 CVE, 없으면 OSV/GHSA ID."""
        cves = [a for a in [self.id, *self.aliases] if a.startswith("CVE-")]
        return cves[0] if cves else self.id


def _client() -> httpx.Client:
    s = get_settings()
    return httpx.Client(base_url=s.osv_url, timeout=s.osv_timeout, headers={"User-Agent": "codeguard"})


def _severity(v: dict) -> str:
    raw = str((v.get("database_specific") or {}).get("severity", "")).upper()
    if raw in SEVERITY:
        return SEVERITY[raw]
    for s in v.get("severity") or []:
        score = str(s.get("score", ""))
        m = re.search(r"\b(\d+(?:\.\d+)?)$", score)  # 숫자 점수로 주는 경우
        if m:
            x = float(m.group(1))
            return "CRITICAL" if x >= 9 else "HIGH" if x >= 7 else "MEDIUM" if x >= 4 else "LOW"
    return "MEDIUM"  # 심각도 정보가 없으면 중간으로 본다


def _fixed(v: dict, dep: Dependency) -> list[str]:
    out = []
    for aff in v.get("affected") or []:
        pkg = aff.get("package") or {}
        if pkg.get("ecosystem") != dep.ecosystem or pkg.get("name", "").lower() != dep.name.lower():
            continue
        for r in aff.get("ranges") or []:
            out += [e["fixed"] for e in r.get("events") or [] if "fixed" in e]
    return out


def _to_vuln(v: dict, dep: Dependency) -> Vuln:
    cwes = (v.get("database_specific") or {}).get("cwe_ids") or []
    summary = (v.get("summary") or (v.get("details") or "").strip().split("\n")[0])[:200]
    return Vuln(
        id=str(v.get("id", "")),
        aliases=[str(a) for a in v.get("aliases") or []],
        summary=summary,
        severity=_severity(v),
        cwe=str(cwes[0]) if cwes and re.fullmatch(r"CWE-\d{1,5}", str(cwes[0])) else None,
        fixed=_fixed(v, dep),
    )


def query(deps: list[Dependency], client: httpx.Client | None = None) -> dict[int, list[Vuln]]:
    """deps 의 인덱스 → 알려진 취약점 목록. 네트워크·응답 오류는 OsvError."""
    if not deps:
        return {}
    s = get_settings()
    own = client is None
    c = client or _client()
    try:
        ids: dict[int, list[str]] = {}
        for start in range(0, len(deps), BATCH):
            chunk = deps[start : start + BATCH]
            body = {"queries": [{"package": {"ecosystem": d.ecosystem, "name": d.name}, "version": d.version} for d in chunk]}
            r = c.post("/v1/querybatch", json=body)
            r.raise_for_status()
            results = r.json().get("results") or []
            for i, res in enumerate(results[: len(chunk)]):
                vs = [str(v["id"]) for v in (res or {}).get("vulns") or [] if v.get("id")]
                if vs:
                    ids[start + i] = vs
        details: dict[str, dict] = {}
        for vid in dict.fromkeys(x for vs in ids.values() for x in vs):
            if len(details) >= s.osv_max_vulns:
                log.warning("OSV 상세 조회 상한(%d) 도달", s.osv_max_vulns)
                break
            if not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", vid):
                continue
            r = c.get(f"/v1/vulns/{vid}")
            r.raise_for_status()
            details[vid] = r.json()
        return {i: [_to_vuln(details[v], deps[i]) for v in vs if v in details] for i, vs in ids.items()}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        raise OsvError(type(e).__name__) from e
    finally:
        if own:
            c.close()


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.+-]", v))


def describe(dep: Dependency, vulns: list[Vuln]) -> tuple[str, str, str, str | None]:
    """(severity, title, message, cwe)"""
    vulns = sorted(vulns, key=lambda v: RANK[v.severity])
    worst = vulns[0]
    severity = worst.severity
    if dep.ranged and RANK[severity] < RANK["LOW"]:
        severity = "LOW"  # 범위 지정 버전은 실제 설치 버전이 더 높을 수 있다
    title = f"알려진 취약점이 있는 의존성: {dep.name}@{dep.version}"
    items = "; ".join(f"{v.label}({v.severity}) {v.summary}".strip() for v in vulns[:5])
    more = f" 외 {len(vulns) - 5}건" if len(vulns) > 5 else ""
    fixed = [f for v in vulns for f in v.fixed]
    upgrade = f" {max(fixed, key=_vkey)} 이상으로 올리세요." if fixed else " 수정 버전 정보가 없습니다. 대체 라이브러리를 검토하세요."
    note = f" (버전 범위 '{dep.version}' 의 하한 기준. 실제 설치 버전은 다를 수 있음)" if dep.ranged else ""
    message = f"{dep.ecosystem} 공개 취약점 {len(vulns)}건: {items}{more}.{upgrade}{note}"
    return severity, title[:200], message[:2000], worst.cwe
