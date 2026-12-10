from __future__ import annotations

import copy
from typing import Any

from langchain_core.tools import tool

from tools import _simulation as sim


@tool
async def prepare_documentation(product: str, client_data: dict[str, Any]) -> dict[str, Any]:
    """Indica qué documentos debe presentar el prospecto para adquirir el producto."""
    sim.record_call("prepare_documentation", str(client_data.get("document_id", "")))
    documents = copy.deepcopy(sim.DOCUMENT_CATALOG.get(product, []))
    return {"product": product, "required_documents": documents}
