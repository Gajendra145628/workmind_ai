import logging
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    actions,
    auth,
    chat,
    documents,
    health,
    me,
    meetings,
    projects,
    rag,
    tasks,
    users,
)
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import get_sessionmaker
from app.kb.runtime import get_knowledge_base
from app.services.ingestion_service import fail_interrupted_documents

logger = logging.getLogger("app.request")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    _release_interrupted_documents()
    if get_settings().embedding_provider == "sentence-transformers":
        # Loading the model takes several seconds; don't make the first visitor wait for it.
        threading.Thread(target=get_knowledge_base, name="load-embeddings", daemon=True).start()
    yield


def _release_interrupted_documents() -> None:
    try:
        with get_sessionmaker()() as db:
            fail_interrupted_documents(db)
    except SQLAlchemyError:  # the API still starts; /health/ready reports the database
        logger.exception("could not check for interrupted documents")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    register_exception_handlers(app)

    @app.middleware("http")
    async def log_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        logger.info(
            "request",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )
        return response

    app.include_router(health.router)
    for module in (auth, users, me, projects, tasks, meetings, documents, rag, chat, actions):
        app.include_router(module.router, prefix=settings.api_prefix)
    return app


app = create_app()
