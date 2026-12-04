"""Aplicación, ciclo de vida, errores sanitizados y comprobación del servicio."""

import logging
from contextlib import asynccontextmanager
from uuid import uuid4

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import make_engine
from app.routes import router
from app.materials.routes import router as materials_router
from app.inventory.routes import router as inventory_router
from app.purchasing.routes import router as purchasing_router
from app.adjustments.routes import router as adjustments_router
from app.production.routes import router as production_router
from app.production.plans import router as production_plans_router
from app.production.changes import router as production_changes_router
from app.replenishment.routes import router as replenishment_router
from app.replenishment.tracking import router as replenishment_tracking_router
from app.notifications.routes import router as notifications_router

logger = logging.getLogger("inventario")


def create_app(settings: Settings | None = None, *, engine=None) -> FastAPI:
    settings = settings or Settings()
    app_engine = engine if engine is not None else make_engine(settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if engine is None:
            app_engine.dispose()

    app = FastAPI(title="Inventario Inteligente", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = app_engine

    @app.middleware("http")
    async def correlate(request: Request, call_next):
        request.state.request_id = str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            # No registrar traceback con posibles datos sensibles de excepciones.
            logger.error("unexpected_error request_id=%s", request.state.request_id)
            response = JSONResponse(status_code=500, content={"detail": "Error interno", "request_id": request.state.request_id})
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # FastAPI incluye por defecto input: puede contener passwords o tokens.
        details = [{"loc": e["loc"], "type": e["type"], "msg": e["msg"]}
                   for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": details})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        logger.error("database_error request_id=%s", request.state.request_id)
        return JSONResponse(status_code=503, content={"detail": "Servicio de datos no disponible"})

    @app.get("/health", tags=["Sistema"], responses={503: {"description": "BD o esquema no listo"}})
    def health():
        try:
            with app_engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                current = MigrationContext.configure(connection).get_current_revision()
                expected = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
                if not current or current != expected:
                    return JSONResponse(status_code=503, content={"status": "unavailable", "database": "schema_pending"})
        except SQLAlchemyError:
            logger.warning("health_database_unavailable")
            return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unavailable"})
        return {"status": "ok", "database": "ok"}

    app.include_router(router)
    app.include_router(materials_router)
    app.include_router(inventory_router)
    app.include_router(purchasing_router)
    app.include_router(adjustments_router)
    app.include_router(production_router)
    app.include_router(production_plans_router)
    app.include_router(production_changes_router)
    app.include_router(replenishment_router)
    app.include_router(replenishment_tracking_router)
    app.include_router(notifications_router)
    return app
