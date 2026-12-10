"""Nodos de entrada y salida del grafo."""

from __future__ import annotations

from typing import Any

from contracts import (
    PRODUCT_LABELS,
    EscalationInfo,
    OnboardingStartResponse,
    OnboardingStatus,
    OnboardingTrace,
    RequiredDocumentOut,
)
from graph.nodes.text import first_name
from graph.state import OnboardingState


def intake(state: OnboardingState) -> dict[str, Any]:
    """Inicializa los campos de control. La validación de la entrada ya la hizo
    FastAPI con `OnboardingStartRequest`."""
    return {
        "escalation_reason": None,
        "compose_attempts": 0,
        "fallback_used": False,
        "reply_violations": [],
        "draft": None,
        "llm_tier": None,
        "response": None,
    }


def finalize(state: OnboardingState) -> dict[str, Any]:
    req = state["request"]
    identity = state.get("identity") or {}
    risk = state.get("risk") or {}
    trace = OnboardingTrace(
        identity_verified=identity.get("verified"),
        risk_level=risk.get("risk_level"),
        llm_tier_used=state.get("llm_tier"),
        llm_attempts=state.get("compose_attempts", 0),
        fallback_used=state.get("fallback_used", False),
        review_issues=state.get("review_issues", []),
    )
    label = PRODUCT_LABELS.get(req["product"], req["product"])

    if state.get("escalation_reason"):
        # Texto fijo: al prospecto no se le explica el motivo (puede ser riesgo).
        ticket = state.get("escalation") or {}
        response = OnboardingStartResponse(
            case_id=state["case_id"],
            status=OnboardingStatus.ESCALATED_TO_HUMAN,
            message=(
                f"Hola {first_name(req['prospect_name'])}, gracias por tu interés en la {label}. "
                "Tu solicitud necesita una revisión adicional por parte de uno de nuestros asesores; "
                "te contactaremos pronto para continuar."
            ),
            next_steps=["Un asesor revisará tu solicitud y te contactará."],
            escalation=EscalationInfo(ticket_id=ticket.get("ticket_id", ""), reason=state["escalation_reason"]),
            trace=trace,
        )
    else:
        draft = state["draft"]
        response = OnboardingStartResponse(
            case_id=state["case_id"],
            status=OnboardingStatus.DOCUMENTATION_REQUIRED,
            message=draft["message"].strip(),
            # Los documentos salen de la tool (ya revisada), nunca del LLM.
            required_documents=[
                RequiredDocumentOut(name=d["name"], description=d.get("description", ""), mandatory=d["mandatory"])
                for d in state["documentation"]["required_documents"]
            ],
            next_steps=[step.strip() for step in draft["next_steps"]],
            trace=trace,
        )
    return {"response": response.model_dump(mode="json")}
