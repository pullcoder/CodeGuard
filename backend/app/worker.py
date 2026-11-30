"""분석 워커. PostgreSQL 테이블을 작업 큐로 사용한다 (FOR UPDATE SKIP LOCKED).

실행: python -m app.worker
API 서버와 분리된 프로세스이며, Docker 실행 권한은 이 프로세스만 가진다.
"""

import logging
import signal
import time
import uuid
from datetime import timedelta

from sqlalchemy import select, update

from .analysis import pipeline
from .analysis.semgrep import SandboxError
from .config import get_settings
from .db import SessionLocal
from .maintenance import run_cleanup
from .models import AnalysisJob, utcnow
from .schemas import RUNNING

log = logging.getLogger("codeguard.worker")
_stop = False


def claim_next() -> uuid.UUID | None:
    with SessionLocal() as db:
        job = db.scalar(select(AnalysisJob).where(AnalysisJob.status == "PENDING").order_by(AnalysisJob.created_at).limit(1).with_for_update(skip_locked=True))
        if not job:
            return None
        job.status = "PREPROCESSING"
        job.started_at = utcnow()
        db.commit()
        return job.id


def make_updater(job_id: uuid.UUID) -> pipeline.Update:
    def update(status: str, **fields: object) -> None:
        with SessionLocal() as db:
            cur = db.get(AnalysisJob, job_id, with_for_update=True)
            if cur is None or cur.status == "CANCELLED":
                raise pipeline.Cancelled()
            cur.status = status
            for k, v in fields.items():
                setattr(cur, k, v)
            db.commit()

    return update


def fail(job_id: uuid.UUID, message: str) -> None:
    with SessionLocal() as db:
        db.execute(
            update(AnalysisJob)
            .where(AnalysisJob.id == job_id, AnalysisJob.status.in_(RUNNING))
            .values(status="FAILED", error=message[:500], completed_at=utcnow())
        )
        db.commit()


def process(job_id: uuid.UUID) -> None:
    log.info("job %s start", job_id)
    with SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is None:
            return
        try:
            pipeline.run_job(db, job, make_updater(job_id))
            log.info("job %s completed", job_id)
        except pipeline.Cancelled:
            db.rollback()
            log.info("job %s cancelled", job_id)
        except SandboxError as e:
            db.rollback()
            fail(job_id, str(e))
            log.warning("job %s failed: %s", job_id, e)
        except Exception:
            db.rollback()
            # 내부 오류 상세(경로·코드)는 사용자에게 노출하지 않는다.
            fail(job_id, "분석 중 내부 오류가 발생했습니다.")
            log.exception("job %s crashed", job_id)


def recover_stale() -> None:
    """워커가 비정상 종료되어 멈춘 작업을 실패 처리한다."""
    s = get_settings()
    cutoff = utcnow() - timedelta(minutes=s.stale_job_minutes)
    with SessionLocal() as db:
        n = db.execute(
            update(AnalysisJob)
            .where(AnalysisJob.status.in_(RUNNING - {"PENDING"}), AnalysisJob.started_at < cutoff)
            .values(status="FAILED", error="분석 작업이 중단되었습니다. 다시 실행하세요.", completed_at=utcnow())
        ).rowcount
        db.commit()
    if n:
        log.warning("recovered %d stale jobs", n)


def run_once() -> bool:
    job_id = claim_next()
    if job_id is None:
        return False
    process(job_id)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = get_settings()
    s.work_dir.mkdir(parents=True, exist_ok=True)

    def stop(*_: object) -> None:
        global _stop
        _stop = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker started (sandbox=%s)", s.sandbox_mode)
    last_recover = 0.0
    last_cleanup = 0.0
    while not _stop:
        if time.monotonic() - last_recover > 60:
            recover_stale()
            last_recover = time.monotonic()
        if time.monotonic() - last_cleanup > 3600:
            try:
                run_cleanup()
            except Exception:
                log.exception("cleanup failed")
            last_cleanup = time.monotonic()
        if not run_once():
            time.sleep(s.worker_poll_seconds)


if __name__ == "__main__":
    main()
