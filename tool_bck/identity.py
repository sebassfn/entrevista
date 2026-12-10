"""Tool `verify_identity`: cédula ecuatoriana + consulta al Registro Civil.

Flujo:

1. Valida la cédula con el algoritmo módulo 10 (`tool_bck/cedula.py`). Si no es
   válida, NO se consulta al Registro Civil: `{"verified": false, "confidence": 0.0}`.
2. Consulta `GET /ciudadanos/{document_id}` al Registro Civil (simulado) y valida
   la respuesta con `RegistroCivilResponse`.
3. Compara el nombre registrado con el informado; la similitud es la
   `confidence`, y `verified` es `confidence >= VERIFICATION_THRESHOLD`.

Fallas HTTP (429/5xx/timeouts) se re-levantan tal cual: `httpx.HTTPStatusError`
trae `response.status_code` y `Retry-After`, así que `llm/errors.classify()` las
clasifica y el `RetryPolicy` del nodo reintenta. Un JSON que no valida levanta
`pydantic.ValidationError` (no se reintenta).
"""

from __future__ import annotations

import logging
import unicodedata
from difflib import SequenceMatcher
from typing import Any

import httpx
from langchain_core.tools import tool

from tool_bck import _simulated_apis as sim
from tool_bck.cedula import validate_cedula
from tool_bck.schemas import IdentityVerification, RegistroCivilResponse

logger = logging.getLogger("onboarding.tool_bck.identity")

VERIFICATION_THRESHOLD = 0.85
REQUEST_TIMEOUT_SECONDS = 10.0

registro_civil_transport: httpx.AsyncBaseTransport | None = None
"""Transporte HTTP a usar. `None` = servidor simulado que devuelve el mismo nombre
recibido. Las pruebas lo reemplazan para simular otras respuestas."""


def _tokens(name: str) -> list[str]:
    decomposed = unicodedata.normalize("NFKD", name)
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return plain.casefold().split()


def name_similarity(informed: str, registered: str) -> float:
    """Similitud 0.0-1.0 entre el nombre informado y el registrado.

    Ignora tildes, mayúsculas y el ORDEN de las palabras (el Registro Civil
    entrega "APELLIDOS NOMBRES"). Si todas las palabras informadas (al menos dos)
    están en el nombre registrado, como "Juan Pérez" en "PÉREZ LÓPEZ JUAN
    CARLOS", se considera la misma persona con nombre incompleto: 0.9.
    """
    informed_tokens, registered_tokens = _tokens(informed), _tokens(registered)
    if not informed_tokens or not registered_tokens:
        return 0.0
    if sorted(informed_tokens) == sorted(registered_tokens):
        return 1.0

    ratio = SequenceMatcher(None, " ".join(sorted(informed_tokens)), " ".join(sorted(registered_tokens))).ratio()
    contained = len(informed_tokens) >= 2 and set(informed_tokens) <= set(registered_tokens)
    return max(ratio, 0.9 if contained else 0.0)


async def consultar_registro_civil(prospect_name: str, document_id: str) -> RegistroCivilResponse | None:
    """`None` si el Registro Civil no tiene la cédula (404)."""
    transport = registro_civil_transport or sim.registro_civil_transport(nombre_registrado=prospect_name)
    async with httpx.AsyncClient(
        base_url=sim.REGISTRO_CIVIL_URL, transport=transport, timeout=REQUEST_TIMEOUT_SECONDS
    ) as client:
        response = await client.get(f"/ciudadanos/{document_id}")
    if response.status_code == httpx.codes.NOT_FOUND:
        return None
    response.raise_for_status()
    return RegistroCivilResponse.model_validate(response.json())


@tool
async def verify_identity(prospect_name: str, document_id: str) -> dict[str, Any]:
    """Verifica la identidad del prospecto: valida la cédula ecuatoriana y la
    contrasta con el Registro Civil.

    Retorna {"verified": true/false, "confidence": 0.0-1.0}.
    """
    cedula = validate_cedula(document_id)
    if not cedula.valid:
        logger.info("verify_identity: cédula inválida (%s)", cedula.reason)
        return IdentityVerification(verified=False, confidence=0.0).model_dump()

    registro = await consultar_registro_civil(prospect_name, document_id)
    if registro is None:
        logger.info("verify_identity: cédula no registrada en el Registro Civil")
        return IdentityVerification(verified=False, confidence=0.0).model_dump()
    if registro.document_id != document_id:
        logger.warning("verify_identity: el Registro Civil respondió por otra cédula")
        return IdentityVerification(verified=False, confidence=0.0).model_dump()

    confidence = round(name_similarity(prospect_name, registro.nombre), 2)
    verified = confidence >= VERIFICATION_THRESHOLD
    logger.info("verify_identity: verified=%s confidence=%.2f", verified, confidence)
    return IdentityVerification(verified=verified, confidence=confidence).model_dump()
