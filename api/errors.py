"""Excepciones del servicio -> respuestas HTTP."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from contracts import ErrorResponse
from service import IdempotencyConflictError, OnboardingFailedError, OnboardingUnavailableError

logger = logging.getLogger("onboarding.api")


def _json(status: int, body: ErrorResponse, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=body.model_dump(), headers=headers)


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(OnboardingUnavailableError)
    async def _unavailable(_: Request, exc: OnboardingUnavailableError) -> JSONResponse:
        return _json(
            503,
            ErrorResponse(
                error="dependency_unavailable",
                detail="Un servicio requerido no está disponible. Reintente con la misma Idempotency-Key.",
                case_id=exc.case_id,
            ),
            headers={"Retry-After": str(exc.retry_after)},
        )

    @app.exception_handler(OnboardingFailedError)
    async def _failed(_: Request, exc: OnboardingFailedError) -> JSONResponse:
        return _json(500, ErrorResponse(error="onboarding_failed", detail=exc.detail, case_id=exc.case_id))

    @app.exception_handler(IdempotencyConflictError)
    async def _conflict(_: Request, exc: IdempotencyConflictError) -> JSONResponse:
        return _json(409, ErrorResponse(error="idempotency_conflict", detail=exc.detail))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("error no controlado: %s", exc)
        return _json(500, ErrorResponse(error="internal_error", detail="Error interno."))
