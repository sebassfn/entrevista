"""APIs simuladas: Registro Civil, Buró de Crédito y cola de escalamiento a humano.

Las tools hacen peticiones HTTP reales con `httpx.AsyncClient`; lo único simulado
es el SERVIDOR, que se enchufa como `httpx.MockTransport`. Para conectar los
servicios reales basta con no pasar `transport` y usar la URL real: el código de
la tool (petición, `raise_for_status`, validación Pydantic) no cambia.

Registro Civil — `GET /ciudadanos/{document_id}`
    Devuelve `{"nombre": ..., "document_id": ...}`. Para las pruebas el nombre
    registrado es el mismo que llegó a la tool y el `document_id` el consultado.

Buró de Crédito — `POST /consultas` con `{"nombre", "document_id"}`
    Devuelve `{"risk_level": ..., "matches": [...]}` según `document_id`:

| document_id                 | respuesta                                         |
|-----------------------------|---------------------------------------------------|
| termina en 9 (1722222229)   | high, coincidencia en OFAC-SDN                    |
| termina en 8 (1733333338)   | medium, coincidencia en PEP-local                 |
| cualquier otro (1712345675) | low, sin coincidencias                            |
| 1700000423                  | 429 (Retry-After: 1) en 1 de cada 2 llamadas      |
| 1700000506                  | 503 en 2 de cada 3 llamadas                       |
| 1700000530                  | 503 (Retry-After: 5) siempre                      |

Todas son cédulas válidas, así que pasan la verificación de identidad y llegan al
Buró. Los patrones de falla son cíclicos para que cada request vea la misma
secuencia: falla, reintento, éxito.

Cola de analistas — `POST /casos` con el caso completo
    Devuelve `201 {"ticket_id", "queue", "status"}`.
"""

from __future__ import annotations

import json
from collections import Counter

import httpx

REGISTRO_CIVIL_URL = "https://registro-civil.simulado.local/api/v1"
BURO_URL = "https://buro-credito.simulado.local/api/v1"
ESCALAMIENTO_URL = "https://analistas.simulado.local/api/v1"

DOC_RATE_LIMITED = "1700000423"
DOC_FLAKY_503 = "1700000506"
DOC_ALWAYS_503 = "1700000530"

CALLS: Counter[tuple[str, str]] = Counter()
"""Peticiones recibidas por (api, document_id o case_id). Las pruebas lo leen para verificar reintentos."""


def reset() -> None:
    CALLS.clear()


def _error(status_code: int, message: str, retry_after: int | None = None) -> httpx.Response:
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else {}
    return httpx.Response(status_code, json={"error": message}, headers=headers)


# -- Registro Civil -------------------------------------------------------------


def registro_civil_transport(nombre_registrado: str) -> httpx.MockTransport:
    """Servidor simulado del Registro Civil que tiene registrado a `nombre_registrado`."""

    def handler(request: httpx.Request) -> httpx.Response:
        *_, resource, document_id = request.url.path.rstrip("/").split("/")
        if request.method != "GET" or resource != "ciudadanos":
            return _error(404, "recurso inexistente")
        CALLS[("registro_civil", document_id)] += 1
        return httpx.Response(200, json={"nombre": nombre_registrado, "document_id": document_id})

    return httpx.MockTransport(handler)


# -- Buró de Crédito ------------------------------------------------------------


def _buro_handler(request: httpx.Request) -> httpx.Response:
    if request.method != "POST" or not request.url.path.endswith("/consultas"):
        return _error(404, "recurso inexistente")
    try:
        body = json.loads(request.content)
        nombre, document_id = body["nombre"], body["document_id"]
    except (ValueError, KeyError, TypeError):
        return _error(400, "se esperan 'nombre' y 'document_id'")

    CALLS[("buro", document_id)] += 1
    call_number = CALLS[("buro", document_id)]

    if document_id == DOC_RATE_LIMITED and call_number % 2 == 1:
        return _error(429, "Too Many Requests", retry_after=1)
    if document_id == DOC_FLAKY_503 and call_number % 3 != 0:
        return _error(503, "Service Unavailable")
    if document_id == DOC_ALWAYS_503:
        return _error(503, "Service Unavailable", retry_after=5)

    if document_id.endswith("9"):
        return httpx.Response(
            200, json={"risk_level": "high", "matches": [{"list": "OFAC-SDN", "name": nombre, "score": 0.97}]}
        )
    if document_id.endswith("8"):
        return httpx.Response(
            200, json={"risk_level": "medium", "matches": [{"list": "PEP-local", "name": nombre, "score": 0.61}]}
        )
    return httpx.Response(200, json={"risk_level": "low", "matches": []})


def buro_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_buro_handler)


# -- Cola de escalamiento a humano ----------------------------------------------


def _escalamiento_handler(request: httpx.Request) -> httpx.Response:
    if request.method != "POST" or not request.url.path.endswith("/casos"):
        return _error(404, "recurso inexistente")
    try:
        case_id = str(json.loads(request.content)["case_id"])
    except (ValueError, KeyError, TypeError):
        return _error(400, "se espera 'case_id'")

    CALLS[("escalamiento", case_id)] += 1
    return httpx.Response(
        201,
        json={"ticket_id": f"HUM-{case_id[:8].upper()}", "queue": "onboarding-compliance", "status": "pending_review"},
    )


def escalamiento_transport() -> httpx.MockTransport:
    return httpx.MockTransport(_escalamiento_handler)
