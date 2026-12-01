import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse

from .analysis import llm, semgrep
from .config import get_settings
from .errors import install_handlers
from .routers import analyses, auth, projects
from .schemas import MetaOut


class _SkipHealthLog(logging.Filter):
    """상태 확인 요청은 접근 로그에서 제외한다 (로그가 묻히지 않도록)."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/api/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_SkipHealthLog())

CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "codeguard"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def create_app() -> FastAPI:
    app = FastAPI(title="CodeGuard API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    install_handlers(app)

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # 쿠키 인증 + SameSite=Lax 에 더해, 상태 변경 요청은 사용자 정의 헤더를 요구한다.
        # (다른 사이트의 폼 전송은 이 헤더를 붙일 수 없고, fetch 는 CORS 사전 요청에서 막힌다.)
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
                return JSONResponse({"code": "CSRF", "message": "허용되지 않은 요청입니다."}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    api = APIRouter(prefix="/api")
    api.include_router(auth.router)
    api.include_router(projects.router)
    api.include_router(analyses.router)

    @api.get("/meta", tags=["meta"])
    def meta() -> MetaOut:
        s = get_settings()
        return MetaOut(
            ai_available=llm.get_provider() is not None,
            model=s.llm_model or None if s.llm_provider != "none" else None,
            semgrep=semgrep.semgrep_version(),
            ruleset=semgrep.ruleset_version(),
            consent_version=s.consent_version,
            cve_lookup=s.cve_lookup,
        )

    @api.get("/health", tags=["meta"])
    def health() -> dict:
        return {"ok": True}

    app.include_router(api)
    return app


app = create_app()
