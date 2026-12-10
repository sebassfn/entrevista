"""Tool `check_risk_lists`: consulta al Buró de Crédito (simulado).

Envía `POST /consultas` con `{"nombre", "document_id"}` y valida la respuesta con
`BuroResponse` antes de devolverla. Si el Buró responde algo que no valida
(nivel de riesgo desconocido, `matches` mal formados, score fuera de 0-1...), se
levanta `pydantic.ValidationError`: un riesgo que no se pudo leer nunca se
convierte en "low" por defecto.

Fallas HTTP (429/5xx/timeouts) se re-levantan como `httpx.HTTPStatusError`, que
`llm/errors.classify()` reconoce, así el `RetryPolicy` del nodo reintenta
respetando el `Retry-After` del Buró.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
from langchain_core.tools import tool

from tool_bck import _simulated_apis as sim
from tool_bck.schemas import BuroResponse, RiskAssessment

logger = logging.getLogger("onboarding.tool_bck.risk")

REQUEST_TIMEOUT_SECONDS = 10.0

buro_transport: httpx.AsyncBaseTransport | None = None
"""Transporte HTTP a usar. `None` = servidor simulado. Las pruebas lo reemplazan
para simular respuestas inválidas."""


async def consultar_buro(name: str, document_id: str) -> BuroResponse:
    transport = buro_transport or sim.buro_transport()
    async with httpx.AsyncClient(base_url=sim.BURO_URL, transport=transport, timeout=REQUEST_TIMEOUT_SECONDS) as client:
        response = await client.post("/consultas", json={"nombre": name, "document_id": document_id})
    response.raise_for_status()
    return BuroResponse.model_validate(response.json())


@tool
async def check_risk_lists(name: str, document_id: str) -> dict[str, Any]:
    """Consulta al Buró de Crédito las listas de riesgo (sanciones, PEP, listas
    restrictivas) del prospecto.

    Retorna {"risk_level": "low" | "medium" | "high", "matches": [...]}.
    """
    buro = await consultar_buro(name, document_id)
    logger.info("check_risk_lists: risk_level=%s matches=%d", buro.risk_level, len(buro.matches))
    return RiskAssessment(risk_level=buro.risk_level, matches=buro.matches).model_dump(by_alias=True)
