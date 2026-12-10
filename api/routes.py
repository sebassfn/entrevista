"""El único endpoint del servicio."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Request

from contracts import ErrorResponse, OnboardingStartRequest, OnboardingStartResponse
from service import run_onboarding

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


@router.post(
    "/start",
    response_model=OnboardingStartResponse,
    responses={
        409: {"model": ErrorResponse, "description": "Idempotency-Key reutilizada con otro body."},
        500: {"model": ErrorResponse},
        503: {"model": ErrorResponse, "description": "Dependencia no disponible; ver header Retry-After."},
    },
)
async def start_onboarding(
    body: OnboardingStartRequest,
    request: Request,
    idempotency_key: Annotated[
        str | None,
        Header(alias="Idempotency-Key", max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
    ] = None,
) -> OnboardingStartResponse:
    """Inicia el onboarding: verifica identidad, consulta listas de riesgo y, si
    corresponde, devuelve los documentos requeridos; si no, escala a un humano."""
    return await run_onboarding(
        request.app.state.graph,
        body,
        request.app.state.settings,
        idempotency_key=idempotency_key,
    )
