from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from tools import _simulation as sim


@tool
async def check_risk_lists(name: str, document_id: str) -> dict[str, Any]:
    """Consulta listas de riesgo (sanciones, PEP, listas restrictivas).

    Retorna {"risk_level": "low" | "medium" | "high", "matches": [...]}.
    """
    call_number = sim.record_call("check_risk_lists", document_id)
    sim.maybe_fail("check_risk_lists", document_id, call_number)

    if document_id.endswith("9"):
        return {
            "risk_level": "high",
            "matches": [{"list": "OFAC-SDN", "name": name, "score": 0.97}],
        }
    if document_id.endswith("5"):
        return {
            "risk_level": "medium",
            "matches": [{"list": "PEP-local", "name": name, "score": 0.61}],
        }
    return {"risk_level": "low", "matches": []}
