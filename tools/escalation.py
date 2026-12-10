"""Tool `escalate_to_human`: envía el caso a la cola de analistas (simulada).

`POST /casos` con todo lo que recolectó el orquestador; valida la respuesta con
`EscalationReceipt`. Mismo patrón que las otras tools: fallas HTTP (429/5xx) se
re-levantan como `httpx.HTTPStatusError` para que el `RetryPolicy` del nodo
reintente; una respuesta que no valida levanta `pydantic.ValidationError`.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from langchain_core.tools import tool

from tools import _simulated_apis as sim
from tools.schemas import EscalationReceipt

logger = logging.getLogger("onboarding.tools.escalation")

REQUEST_TIMEOUT_SECONDS = 10.0

escalamiento_transport: httpx.AsyncBaseTransport | None = None
"""Transporte HTTP a usar. `None` = servidor simulado."""


@tool
async def escalate_to_human(case: dict[str, Any]) -> dict[str, Any]:
    """Envía a revisión humana toda la información que recolectó el orquestador.

    Retorna {"ticket_id", "queue", "status"}.
    """
    transport = escalamiento_transport or sim.escalamiento_transport()
    async with httpx.AsyncClient(
        base_url=sim.ESCALAMIENTO_URL, transport=transport, timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        response = await client.post("/casos", json=case)
    response.raise_for_status()
    receipt = EscalationReceipt.model_validate(response.json())
    logger.info("escalate_to_human: caso %s -> ticket %s", case.get("case_id"), receipt.ticket_id)
    return receipt.model_dump()
