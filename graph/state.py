"""Estado del grafo de onboarding.

Sólo tipos serializables (dicts, strings, listas): el checkpointer persiste un
snapshot después de cada nodo y debe poder hacerlo en SQLite hoy y en CosmosDB
mañana sin serializadores especiales.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class OnboardingState(TypedDict, total=False):
    # Entrada
    case_id: str
    request: dict[str, Any]  # OnboardingStartRequest.model_dump(mode="json")

    # Respuestas de las tools: crudas (tal cual llegaron) y ya revisadas
    identity_raw: dict[str, Any] | None
    identity: dict[str, Any] | None
    risk_raw: dict[str, Any] | None
    risk: dict[str, Any] | None
    documentation_raw: dict[str, Any] | None
    documentation: dict[str, Any] | None

    # Hallazgos de las revisiones (se acumulan entre nodos)
    review_issues: Annotated[list[str], operator.add]

    # Escalamiento a humano
    escalation_reason: str | None
    escalation: dict[str, Any] | None

    # Redacción con LLM
    llm_tier: str | None
    compose_attempts: int
    draft: dict[str, Any] | None
    reply_violations: list[str]
    fallback_used: bool

    # Salida: OnboardingStartResponse.model_dump(mode="json")
    response: dict[str, Any] | None
