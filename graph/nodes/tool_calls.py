"""Nodos que invocan las tools.

Cada uno se registra en el grafo con `RetryPolicy` (graph/policies.py): si la
tool falla con 429/503/5xx/timeout, el nodo entero se reintenta con backoff.
Antes de re-levantar se respeta el `Retry-After` que haya mandado el servicio.
Estos nodos NO interpretan la respuesta: eso lo hacen los `review_*`.
"""

from __future__ import annotations

import logging
from typing import Any

from langchain_core.tools import BaseTool

from config import Settings
from graph.state import OnboardingState
from llm.errors import respect_retry_after
from tools import check_risk_lists, escalate_to_human, prepare_documentation, verify_identity

logger = logging.getLogger("onboarding.tools")


async def _invoke(tool: BaseTool, args: dict[str, Any], settings: Settings) -> dict[str, Any]:
    try:
        return await tool.ainvoke(args)
    except Exception as exc:
        logger.warning("tool %s falló: %s", tool.name, exc)
        await respect_retry_after(exc, cap=settings.retry_after_cap)
        raise


def make_call_verify_identity(settings: Settings):
    async def call_verify_identity(state: OnboardingState) -> dict[str, Any]:
        req = state["request"]
        raw = await _invoke(
            verify_identity,
            {"prospect_name": req["prospect_name"], "document_id": req["document_id"]},
            settings,
        )
        return {"identity_raw": raw}

    return call_verify_identity


def make_call_check_risk_lists(settings: Settings):
    async def call_check_risk_lists(state: OnboardingState) -> dict[str, Any]:
        req = state["request"]
        raw = await _invoke(
            check_risk_lists,
            {"name": req["prospect_name"], "document_id": req["document_id"]},
            settings,
        )
        return {"risk_raw": raw}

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
        raw = await _invoke(prepare_documentation, {"product": req["product"], "client_data": client_data}, settings)
        return {"documentation_raw": raw}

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
        raw = await _invoke(escalate_to_human, {"case": case}, settings)
        logger.info("caso %s escalado a humano: %s", state["case_id"], state.get("escalation_reason"))
        return {"escalation": raw}

    return call_escalate_to_human
