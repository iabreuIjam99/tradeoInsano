import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

import app.models  # noqa: F401  (register every table before create_all)
from app.core.config import settings
from app.core.db import init_db
from app.llm.client import LLMNotConfigured
from app.services.scheduler import build_scheduler

logger = logging.getLogger(__name__)


async def _llm_not_configured_handler(request, exc):
    return JSONResponse(
        status_code=422, content={"detail": "LLM not configured"}
    )


async def _db_unavailable_handler(request, exc):
    """Report a degraded API when the database connection/availability fails.

    Only ``OperationalError`` and ``InterfaceError`` are registered; other
    ``DBAPIError`` subclasses (e.g. ``IntegrityError``, ``ProgrammingError``)
    keep surfacing as real bugs. The body matches the dashboard degraded
    contract and never includes the failing SQL statement, parameters or DSN.
    """
    logger.error(
        "Database unavailable while handling %s %s",
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=503,
        content={
            "api": "degraded",
            "db": "error",
            "detail": "La base de datos no respondió.",
        },
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    init_db()

    scheduler = None
    if os.environ.get("TRADEO_ENABLE_SCHEDULER", "1") != "0":
        scheduler = build_scheduler()
        scheduler.start()
        logger.info("Scheduler started (daily cycle Mon-Fri 18:15)")
    app.state.scheduler = scheduler

    try:
        yield
    finally:
        if scheduler is not None and scheduler.running:
            scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    app = FastAPI(
        title="TradeoInsano Backend",
        description="Autonomous investment guide backend",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_exception_handler(
        LLMNotConfigured, _llm_not_configured_handler
    )
    # Connection/availability failures only: IntegrityError, ProgrammingError
    # and other DBAPIError subclasses must keep surfacing as real bugs.
    app.add_exception_handler(OperationalError, _db_unavailable_handler)
    app.add_exception_handler(InterfaceError, _db_unavailable_handler)

    from app.api import alerts as alerts_router
    from app.api import analysis, audit, auth, dashboard, health
    from app.api import backtest as backtest_router
    from app.api import market as market_router
    from app.api import mesa as mesa_router
    from app.api import mission as mission_router
    from app.api import portfolio as portfolio_router
    from app.api import real_portfolio as real_portfolio_router
    from app.api import reports as reports_router
    from app.api import settings as settings_router
    from app.api import signals as signals_router
    from app.api import watchlist as watchlist_router

    app.include_router(health.router, prefix="/api")
    app.include_router(auth.router, prefix="/api")
    app.include_router(settings_router.router, prefix="/api")
    app.include_router(dashboard.router, prefix="/api")
    app.include_router(dashboard.scheduler_router, prefix="/api")
    app.include_router(market_router.router, prefix="/api")
    app.include_router(watchlist_router.router, prefix="/api")
    app.include_router(mission_router.router, prefix="/api")
    app.include_router(backtest_router.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    app.include_router(analysis.alias_router, prefix="/api")
    app.include_router(mesa_router.router, prefix="/api")
    app.include_router(portfolio_router.router, prefix="/api")
    app.include_router(real_portfolio_router.router, prefix="/api")
    app.include_router(signals_router.router, prefix="/api")
    app.include_router(alerts_router.router, prefix="/api")
    app.include_router(reports_router.router, prefix="/api")
    app.include_router(reports_router.export_router, prefix="/api")
    app.include_router(audit.router)

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)