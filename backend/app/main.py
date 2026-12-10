"""Smart Krishok backend API — owns the database and every business rule."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import settings
from .db import Base, SessionLocal, engine
from .errors import AppError, to_json
from .routers import admin, ai, auth, catalog, dealer, debug, farmer, orders
from .services import payments
from .services.cbs_client import cbs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("smartkrishok")


def init_db() -> None:
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(engine)


async def _reconcile_loop():
    while True:
        await asyncio.sleep(settings.reconcile_interval_seconds)
        try:
            def run():
                with SessionLocal() as db:
                    return payments.reconcile(db)
            s = await asyncio.to_thread(run)
            if s["checked"]:
                log.info("reconciliation: %s", s)
        except Exception:
            log.exception("reconciliation loop error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(_reconcile_loop()) if settings.reconcile_interval_seconds > 0 else None
    yield
    if task:
        task.cancel()


app = FastAPI(
    title="Smart Krishok API",
    version="1.0.0",
    description=("Traceable, purpose-restricted agricultural subsidy settlement. Farmer-to-authorized-dealer "
                 "transactions with an 8-check rule engine, OTP to the farmer's own phone, idempotent payments "
                 "and an append-only audit log. Errors use the envelope "
                 "`{\"error\": {\"code\", \"message\", ...}}`."),
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["Idempotent-Replay"])


@app.exception_handler(AppError)
async def app_error_handler(_: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content=to_json(exc.body()))


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content=jsonable_encoder(
        {"error": {"code": "VALIDATION_ERROR", "message": "Request body or parameters are invalid",
                   "fields": exc.errors()}}))


@app.get("/health", tags=["health"])
def health():
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    cbs_ok = cbs.balance("__health__").outcome in ("SUCCESS", "NOT_FOUND")
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "cbs": cbs_ok,
            "debug_endpoints": settings.debug_endpoints}


for r in (auth.router, catalog.router, orders.router, farmer.router, dealer.router, admin.router, ai.router):
    app.include_router(r)
if settings.debug_endpoints:
    app.include_router(debug.router)
