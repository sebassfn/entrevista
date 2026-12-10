"""Decisiones del grafo. Funciones puras sobre el estado: fáciles de testear."""

from __future__ import annotations

from typing import Literal

from config import Settings
from graph.state import OnboardingState

ESCALATE = "call_escalate_to_human"


def route_after_identity(state: OnboardingState) -> Literal["call_check_risk_lists", "call_escalate_to_human"]:
    return ESCALATE if state.get("escalation_reason") else "call_check_risk_lists"


def route_after_risk(state: OnboardingState) -> Literal["call_prepare_documentation", "call_escalate_to_human"]:
    return ESCALATE if state.get("escalation_reason") else "call_prepare_documentation"


def route_after_documentation(state: OnboardingState) -> Literal["compose_response", "call_escalate_to_human"]:
    return ESCALATE if state.get("escalation_reason") else "compose_response"


def make_route_after_reply_review(settings: Settings):
    def route_after_reply_review(
        state: OnboardingState,
    ) -> Literal["finalize", "compose_response", "fallback_template"]:
        if not state.get("reply_violations"):
            return "finalize"
        if state.get("compose_attempts", 0) < settings.max_compose_attempts:
            return "compose_response"  # siguiente intento, ya con el tier robusto
        return "fallback_template"

    return route_after_reply_review
