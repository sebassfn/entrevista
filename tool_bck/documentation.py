"""Tool `prepare_documentation`: documentos que el prospecto debe presentar.

Consulta el catálogo `documentos_requeridos` (hoy la base simulada de
`_simulated_db.py`), valida cada fila con `DocumentRow` y devuelve un
`DocumentationRequirements` con la misma forma que espera el orquestador
(`schemas.tools.DocumentationResult`).

Un producto sin documentos en el catálogo devuelve `required_documents=[]`; la
revisión del orquestador lo rechaza y escala el caso.
"""

from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.tools import tool

from tool_bck import _simulated_db as db
from tool_bck.schemas import DocumentationRequirements, DocumentRow, RequiredDocument


async def get_required_documents(product: str) -> DocumentationRequirements:
    # El driver es síncrono: la consulta corre en un hilo para no bloquear el event loop.
    rows = await asyncio.to_thread(db.fetch_required_documents, product)
    documents = [DocumentRow.model_validate(row) for row in rows]
    return DocumentationRequirements(
        product=product,
        required_documents=[
            RequiredDocument(name=d.nombre, description=d.descripcion, mandatory=d.obligatorio) for d in documents
        ],
    )


@tool
async def prepare_documentation(product: str, client_data: dict[str, Any]) -> dict[str, Any]:
    """Indica qué documentos debe presentar el prospecto para adquirir el producto.

    `product` es el código del producto (`cuenta_ahorros`, `cuenta_corriente`).
    `client_data` son los datos del prospecto; el catálogo actual no varía por
    cliente, pero se recibe para requisitos que dependan de él.
    """
    result = await get_required_documents(product)
    return result.model_dump()
