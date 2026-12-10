"""`create_app()`: la aplicación FastAPI. Aquí se crea el ÚNICO agente.

En el lifespan (una vez por proceso): Settings -> checkpointer -> LLMRouter ->
grafo compilado en `app.state.graph`. Al apagar se cierra el checkpointer.

    uvicorn api.app:create_app --factory --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from api.errors import install_exception_handlers
from api.routes import router as onboarding_router
from config import Settings
from graph.builder import build_graph
from llm.router import LLMRouter
from persistence.checkpointer import open_checkpointer

REQUEST_ID_HEADER = "X-Request-ID"


def create_app(settings: Settings | None = None, *, llm_router: LLMRouter | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        logging.basicConfig(
            level=settings.log_level,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        router = llm_router or LLMRouter(settings)
        router.warm_up()  # sin clave de OpenRouter, falla el arranque, no el primer request
        async with open_checkpointer(settings) as checkpointer:
            app.state.settings = settings
            app.state.graph = build_graph(settings, router, checkpointer)
            yield

    app = FastAPI(
        title="Onboarding Orchestrator",
        version="0.1.0",
        description="Orquestador de onboarding: identidad, listas de riesgo, documentación y escalamiento a humano.",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next):
        rid = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = rid
        return response

    app.include_router(onboarding_router)
    install_exception_handlers(app)
    return app
