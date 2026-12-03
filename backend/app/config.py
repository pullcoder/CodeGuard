from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """환경 변수(CG_ 접두사) 또는 backend/.env 로 설정한다. 비밀값은 코드에 두지 않는다."""

    model_config = SettingsConfigDict(env_prefix="CG_", env_file=BACKEND_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://codeguard:devpass@localhost:5432/codeguard"

    # 인증
    session_ttl_hours: int = 12
    cookie_secure: bool = False  # 운영(HTTPS)에서는 반드시 true
    login_max_failures: int = 5
    login_lock_minutes: int = 10
    consent_version: str = "2026-12"  # 개인정보 처리 안내·처리방침 버전
    # IP 단위 요청 제한
    login_ip_max_failures: int = 20  # 10분 동안
    register_ip_max: int = 10  # 1시간 동안
    # 보관 기간 (워커가 주기적으로 정리). 0 이면 삭제하지 않음
    auth_log_retention_days: int = 365
    analysis_retention_days: int = 0

    # 업로드 제한 (프론트 lib/validation.ts 와 동일)
    max_zip_bytes: int = 50 * 1024 * 1024
    max_entries: int = 2000
    max_total_bytes: int = 200 * 1024 * 1024
    max_file_bytes: int = 1024 * 1024
    git_clone_timeout: int = 90

    # 분석 실행 환경
    work_dir: Path = BACKEND_DIR / ".work"
    rules_dir: Path = BACKEND_DIR / "rules"
    sandbox_mode: Literal["docker", "local"] = "docker"
    sandbox_image: str = "semgrep/semgrep:1.97.0"
    # 워커가 컨테이너 안에서 돌 때: work_dir 를 담은 docker 볼륨 이름
    sandbox_work_volume: str | None = None
    sandbox_timeout: int = 180
    sandbox_memory: str = "1g"
    sandbox_cpus: str = "1"
    sandbox_pids: int = 256

    # 테스트 생성·실행 (LLM 필요, docker 샌드박스에서만 실행)
    testrunner_image: str = "codeguard-testrunner:1"
    testgen_max_functions: int = 8
    testrunner_timeout: int = 180

    # LLM (none 이면 AI 단계를 건너뛴다)
    llm_provider: Literal["none", "openai_compatible"] = "none"
    llm_base_url: str = "http://localhost:11434/v1"
    llm_model: str = ""
    llm_api_key: SecretStr | None = None
    llm_timeout: int = 120
    llm_max_reviews: int = 40
    llm_max_scan_files: int = 20

    # 알려진 취약점(CVE) 조회: 의존성 이름·버전을 공개 DB(osv.dev)로 보낸다. 기본 꺼짐
    cve_lookup: bool = False
    osv_url: str = "https://api.osv.dev"
    osv_timeout: int = 20
    osv_max_vulns: int = 200

    worker_poll_seconds: float = 1.0
    stale_job_minutes: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
