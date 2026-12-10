"""Ejecución de un onboarding sobre el grafo compilado.

`thread_id` del checkpointer:
- con header `Idempotency-Key`: `idem:<key>`. Repetir el request con la misma key
  devuelve la misma respuesta si el caso terminó, o REANUDA desde el último nodo
  completado si falló a mitad (p. ej. un 503 tras agotar reintentos): las tools
  que ya respondieron no se vuelven a llamar.
- sin key: el `case_id` (uuid nuevo); el checkpoint queda como registro del caso.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from langgraph.graph.state import CompiledStateGraph

from config import Settings
from contracts import OnboardingStartRequest, OnboardingStartResponse
from llm.errors import TransientError, classify

logger = logging.getLogger("onboarding.service")


@dataclass
class OnboardingUnavailableError(Exception):
    """Una dependencia siguió fallando de forma transitoria tras los reintentos."""

    case_id: str
    retry_after: int
    detail: str


@dataclass
class OnboardingFailedError(Exception):
    case_id: str
    detail: str


@dataclass
class IdempotencyConflictError(Exception):
    detail: str


async def run_onboarding(
    graph: CompiledStateGraph,
    body: OnboardingStartRequest,
    settings: Settings,
    *,
    idempotency_key: str | None = None,
) -> OnboardingStartResponse:
    request_data = body.model_dump(mode="json")
    case_id = str(uuid.uuid4())
    thread_id = case_id
    inputs: dict | None = {"case_id": case_id, "request": request_data, "review_issues": []}

    if idempotency_key:
        thread_id = f"idem:{idempotency_key}"
        snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
        previous = snapshot.values or {}
        if previous:
            if previous.get("request") != request_data:
                raise IdempotencyConflictError("La Idempotency-Key ya se usó con un body distinto.")
            case_id = previous["case_id"]
            if previous.get("response") and not snapshot.next:
                logger.info("caso %s: respuesta repetida por Idempotency-Key", case_id)
                return OnboardingStartResponse.model_validate(previous["response"])
            if snapshot.next:
                logger.info("caso %s: se reanuda desde %s", case_id, snapshot.next)
                inputs = None  # None = continuar desde el último checkpoint

    config = {"configurable": {"thread_id": thread_id}}
    try:
        final_state = await graph.ainvoke(inputs, config)
    except Exception as exc:
        error = classify(exc)
        if isinstance(error, TransientError):
            retry_after = int(error.retry_after or settings.unavailable_retry_after_seconds)
            logger.error("caso %s: dependencia no disponible tras reintentos: %s", case_id, exc)
            raise OnboardingUnavailableError(case_id, retry_after, str(error)) from exc
        logger.exception("caso %s: falla no recuperable", case_id)
        raise OnboardingFailedError(case_id, type(error).__name__) from exc

    return OnboardingStartResponse.model_validate(final_state["response"])
