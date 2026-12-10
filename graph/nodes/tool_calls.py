"""Nodos que invocan las tools.

Cada uno se registra en el grafo con `RetryPolicy` (graph/policies.py). Qué pasa
según la falla de la tool (clasificada con `llm/errors.classify()`):

- Transitoria (429/503/5xx/timeout): se respeta el `Retry-After` y se re-levanta
  -> el `RetryPolicy` repite el nodo con backoff.
- Respuesta inválida del servicio (`pydantic.ValidationError` -> OutputError) u
  otro 4xx (BadRequestError): NO se reintenta. El nodo deja la respuesta en `None`
  y anota el problema; el `review_*` siguiente escala el caso a un humano. Un
  dato que no se pudo leer nunca se convierte en un valor por defecto.
- Fatal (401/403, error desconocido): se re-levanta -> HTTP 500.

`call_escalate_to_human` no tolera respuestas inválidas: si no se pudo escalar,
el caso no puede terminar; el error sube (500) y el checkpoint queda guardado.

Estos nodos NO interpretan la respuesta: eso lo hacen los `review_*`.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import BaseTool

from config import Settings
from graph.state import OnboardingState
from llm.errors import BadRequestError, OutputError, classify, respect_retry_after
from tools import check_risk_lists, escalate_to_human, prepare_documentation, verify_identity

logger = logging.getLogger("onboarding.tools")


async def _invoke(
    tool: BaseTool, args: dict[str, Any], settings: Settings, *, tolerate_invalid: bool = True
) -> tuple[dict[str, Any] | None, list[str]]:
    """(respuesta, issues). Respuesta `None` = el servicio respondió algo inutilizable."""
    try:
        return await tool.ainvoke(args), []
    except Exception as exc:
        error = classify(exc)
        if tolerate_invalid and isinstance(error, (OutputError, BadRequestError)):
            logger.warning("tool %s devolvió una respuesta inutilizable: %s", tool.name, exc)
            return None, [f"{tool.name}: respuesta inutilizable del servicio ({type(error).__name__})"]
        logger.warning("tool %s falló (%s): %s", tool.name, type(error).__name__, exc)
        await respect_retry_after(exc, cap=settings.retry_after_cap)
        raise


def make_call_verify_identity(settings: Settings):
    async def call_verify_identity(state: OnboardingState) -> dict[str, Any]:
        req = state["request"]
        raw, issues = await _invoke(
            verify_identity,
            {"prospect_name": req["prospect_name"], "document_id": req["document_id"]},
            settings,
        )
        return {"identity_raw": raw, "review_issues": issues}

    return call_verify_identity


def make_call_check_risk_lists(settings: Settings):
    async def call_check_risk_lists(state: OnboardingState) -> dict[str, Any]:
        req = state["request"]
        raw, issues = await _invoke(
            check_risk_lists,
            {"name": req["prospect_name"], "document_id": req["document_id"]},
            settings,
        )
        return {"risk_raw": raw, "review_issues": issues}

    return call_check_risk_lists


def make_call_prepare_documentation(settings: Settings):
    async def call_prepare_documentation(state: OnboardingState) -> dict[str, Any]:
        req = state["request"]
        client_data = {
            "prospect_name": req["prospect_name"],
            "document_id": req["document_id"],
            "identity_verified": (state.get("identity") or {}).get("verified"),
            "risk_level": (state.get("risk") or {}).get("risk_level"),
        }
        raw, issues = await _invoke(
            prepare_documentation, {"product": req["product"], "client_data": client_data}, settings
        )
        return {"documentation_raw": raw, "review_issues": issues}

    return call_prepare_documentation


def make_call_escalate_to_human(settings: Settings):
    async def call_escalate_to_human(state: OnboardingState) -> dict[str, Any]:
        # Todo lo recolectado, crudo: el analista tiene que ver lo mismo que vio el orquestador.
        case = {
            "case_id": state["case_id"],
            "reason": state.get("escalation_reason"),
            "request": state["request"],
            "identity": state.get("identity_raw"),
            "risk": state.get("risk_raw"),
            "documentation": state.get("documentation_raw"),
            "review_issues": state.get("review_issues", []),
        }
        raw, _ = await _invoke(escalate_to_human, {"case": case}, settings, tolerate_invalid=False)
        logger.info("caso %s escalado a humano: %s", state["case_id"], state.get("escalation_reason"))
        return {"escalation": raw}

    return call_escalate_to_human
