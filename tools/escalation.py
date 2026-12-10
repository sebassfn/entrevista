from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from tools import _simulation as sim


@tool
async def escalate_to_human(case: dict[str, Any]) -> dict[str, Any]:
    """Envía a revisión humana toda la información que recolectó el orquestador.

    En producción es la llamada al API de la cola de analistas; hoy sólo
    devuelve un ticket simulado.
    """
    sim.record_call("escalate_to_human", str(case.get("case_id", "")))
    return {
        "ticket_id": f"HUM-{str(case.get('case_id', ''))[:8].upper()}",
        "queue": "onboarding-compliance",
        "status": "pending_review",
    }
