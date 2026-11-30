"""보관 기간 정리. 워커가 주기적으로 실행하며, 수동 실행도 가능하다: python -m app.maintenance"""

import logging
from datetime import timedelta

from sqlalchemy import delete, select

from .config import get_settings
from .db import SessionLocal
from .models import AnalysisJob, AuthEvent, UserSession, utcnow
from .schemas import RUNNING
from .services.sources import delete_orphan_blobs

log = logging.getLogger("codeguard.maintenance")


def run_cleanup() -> dict[str, int]:
    s = get_settings()
    now = utcnow()
    out = {"sessions": 0, "auth_events": 0, "analyses": 0}
    with SessionLocal() as db:
        out["sessions"] = db.execute(delete(UserSession).where(UserSession.expires_at <= now)).rowcount
        if s.auth_log_retention_days > 0:
            cutoff = now - timedelta(days=s.auth_log_retention_days)
            out["auth_events"] = db.execute(delete(AuthEvent).where(AuthEvent.created_at < cutoff)).rowcount
        if s.analysis_retention_days > 0:
            cutoff = now - timedelta(days=s.analysis_retention_days)
            # 다른 분석이 부모로 참조해도 parent_id 는 SET NULL 이다
            old = select(AnalysisJob.id).where(AnalysisJob.created_at < cutoff, AnalysisJob.status.not_in(RUNNING))
            out["analyses"] = db.execute(delete(AnalysisJob).where(AnalysisJob.id.in_(old))).rowcount
        delete_orphan_blobs(db)
        db.commit()
    if any(out.values()):
        log.info("cleanup: %s", out)
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(run_cleanup())
