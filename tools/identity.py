from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from tools import _simulation as sim


@tool
async def verify_identity(prospect_name: str, document_id: str) -> dict[str, Any]:
    """Verifica la identidad del prospecto a partir de su nombre y número de cédula."""
    sim.record_call("verify_identity", document_id)
    if document_id.endswith("7"):
        return {"verified": False, "matched_name": None, "reason": "document_not_found"}
    return {"verified": True, "matched_name": prospect_name, "reason": None}
