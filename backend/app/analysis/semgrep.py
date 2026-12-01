"""Semgrep 실행. 기본은 격리된 Docker 컨테이너에서 실행한다.

컨테이너 제한: 네트워크 차단, 읽기 전용 루트 파일시스템, 비특권 사용자(nobody), 모든 capability 제거,
no-new-privileges, CPU·메모리·프로세스 수·실행 시간 제한, 작업 디렉터리 읽기 전용 마운트.
Docker 소켓은 분석 컨테이너에 마운트하지 않는다.
"""

import hashlib
import json
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ..config import get_settings


@dataclass
class Finding:
    rule_id: str
    path: str
    line_start: int
    line_end: int
    message: str
    severity: str
    cwe: str | None
    title: str


class SandboxError(Exception):
    pass


@lru_cache
def ruleset_version() -> str:
    rules = sorted(get_settings().rules_dir.glob("*.yml"))
    h = hashlib.sha256()
    for r in rules:
        h.update(r.read_bytes().replace(b"\r\n", b"\n"))  # Windows 체크아웃(CRLF)에서도 같은 버전
    return f"codeguard@{h.hexdigest()[:12]}"


@lru_cache
def semgrep_version() -> str:
    s = get_settings()
    if s.sandbox_mode == "docker":
        return s.sandbox_image.rsplit(":", 1)[-1]
    try:
        return subprocess.run(["semgrep", "--version"], capture_output=True, text=True, timeout=60).stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"


SEMGREP_ARGS = ["semgrep", "scan", "--json", "--metrics", "off", "--disable-version-check", "--no-git-ignore", "--timeout", "30"]
SEVERITY_FALLBACK = {"ERROR": "HIGH", "WARNING": "MEDIUM", "INFO": "LOW"}


def prepare_job_dir(job_dir: Path) -> None:
    """src/ 는 호출 측이 채운다. 규칙을 복사하고 nobody 사용자가 읽을 수 있게 한다."""
    rules = job_dir / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    for r in get_settings().rules_dir.glob("*.yml"):
        shutil.copy(r, rules / r.name)
    for p in [job_dir, *job_dir.rglob("*")]:
        p.chmod(0o755 if p.is_dir() else 0o644)


def build_command(job_dir: Path, container_name: str) -> list[str]:
    s = get_settings()
    if s.sandbox_mode == "local":
        return [*SEMGREP_ARGS, "--config", str(job_dir / "rules"), str(job_dir / "src")]
    return container_command(job_dir, container_name, s.sandbox_image, [*SEMGREP_ARGS, "--config", "/job/rules", "/job/src"], {"SEMGREP_SEND_METRICS": "off"})


def container_command(job_dir: Path, container_name: str, image: str, args: list[str], env: dict[str, str] | None = None) -> list[str]:
    """격리 컨테이너 실행 명령. 작업 디렉터리를 /job 에 읽기 전용으로 마운트한다."""
    s = get_settings()
    if s.sandbox_work_volume:
        rel = job_dir.relative_to(s.work_dir).as_posix()
        mount = ["--mount", f"type=volume,src={s.sandbox_work_volume},dst=/job,readonly,volume-subpath={rel}"]
    else:
        mount = ["--mount", f"type=bind,src={job_dir},dst=/job,readonly"]
    return [
        "docker", "run", "--rm", "--name", container_name,
        "--network", "none",
        "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",  # noqa: S108 (컨테이너 내부 tmpfs)
        "--user", "65534:65534", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", s.sandbox_memory, "--memory-swap", s.sandbox_memory, "--cpus", s.sandbox_cpus,
        "--pids-limit", str(s.sandbox_pids),
        "-e", "HOME=/tmp",
        *[x for k, v in (env or {}).items() for x in ("-e", f"{k}={v}")],
        *mount,
        image,
        *args,
    ]  # fmt: skip


def normalize_rule_id(check_id: str) -> str:
    # 설정 경로가 접두사로 붙는다 (예: job.rules.codeguard.python...).
    i = check_id.find("codeguard.")
    return check_id[i:] if i >= 0 else check_id


def parse_output(raw: str, src_prefix: str) -> list[Finding]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        raise SandboxError("정적 분석 결과를 해석할 수 없습니다.") from None
    fatal = [e for e in data.get("errors", []) if e.get("level") == "error" and e.get("type") != "Syntax error"]
    if fatal and not data.get("results"):
        raise SandboxError("정적 분석 도구 실행 중 오류가 발생했습니다.")
    out: list[Finding] = []
    for r in data.get("results", []):
        meta = r.get("extra", {}).get("metadata", {}) or {}
        path = r["path"]
        path = path[len(src_prefix) :].lstrip("/") if path.startswith(src_prefix) else path
        cwe = meta.get("cwe")
        if isinstance(cwe, list):
            cwe = cwe[0] if cwe else None
        if isinstance(cwe, str):
            cwe = cwe.split(":")[0].strip()[:20]
        sev = meta.get("cg_severity") or SEVERITY_FALLBACK.get(r.get("extra", {}).get("severity", ""), "LOW")
        out.append(
            Finding(
                rule_id=normalize_rule_id(r["check_id"]),
                path=path,
                line_start=int(r["start"]["line"]),
                line_end=int(r["end"]["line"]),
                message=str(r.get("extra", {}).get("message", ""))[:2000],
                severity=sev if sev in {"CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"} else "LOW",
                cwe=cwe,
                title=str(meta.get("title") or r["check_id"].split(".")[-1])[:200],
            )
        )
    return out


def run(job_dir: Path) -> list[Finding]:
    s = get_settings()
    prepare_job_dir(job_dir)
    name = f"cg-sbx-{uuid.uuid4().hex[:12]}"
    cmd = build_command(job_dir, name)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=s.sandbox_timeout, check=False)
    except subprocess.TimeoutExpired:
        if s.sandbox_mode == "docker":
            subprocess.run(["docker", "kill", name], capture_output=True, check=False)
        raise SandboxError("정적 분석 시간이 초과되었습니다.") from None
    except FileNotFoundError:
        raise SandboxError("정적 분석 실행 환경(docker 또는 semgrep)을 찾을 수 없습니다.") from None
    # semgrep: 0 = 정상, 1 = 결과 있음(--error 사용 시). 그 외는 실패.
    if proc.returncode not in (0, 1) or not proc.stdout.strip():
        raise SandboxError("정적 분석 도구 실행에 실패했습니다.")
    prefix = str(job_dir / "src") if s.sandbox_mode == "local" else "/job/src"
    return parse_output(proc.stdout, prefix)
