"""Reglas de las respuestas simuladas ("dumb") y fallas HTTP reproducibles.

Comportamiento según `document_id`:

| document_id      | efecto                                                         |
|------------------|----------------------------------------------------------------|
| termina en 7     | verify_identity -> verified=false                              |
| termina en 9     | check_risk_lists -> high                                       |
| termina en 5     | check_risk_lists -> medium                                     |
| 1742900000       | check_risk_lists -> 429 (Retry-After: 1) en 1 de cada 2 llamadas |
| 1750300000       | check_risk_lists -> 503 en 2 de cada 3 llamadas                |
| 1750000000       | check_risk_lists -> 503 siempre                                |

Los IDs de falla terminan en 0 para no chocar con las reglas de identidad/riesgo.

Los patrones de falla son cíclicos (no "sólo la primera vez del proceso") para
que cada request nuevo vea la misma secuencia: falla, reintento, éxito.
`prepare_documentation` sólo tiene catálogo para tres productos; con
`credito_consumo` devuelve una lista vacía, que la revisión rechaza.
"""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

DOC_RATE_LIMITED = "1742900000"
DOC_FLAKY_503 = "1750300000"
DOC_ALWAYS_503 = "1750000000"

CALLS: Counter[tuple[str, str]] = Counter()
"""Llamadas por (tool, clave). Los tests lo leen para verificar reintentos."""


class SimulatedHTTPError(Exception):
    """Imita la forma de un error HTTP de un SDK (`status_code`, `response.headers`)."""

    def __init__(self, status_code: int, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(f"{status_code} {message}")
        self.status_code = status_code
        headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
        self.response = SimpleNamespace(status_code=status_code, headers=headers)


def reset() -> None:
    CALLS.clear()


def record_call(tool: str, key: str) -> int:
    CALLS[(tool, key)] += 1
    return CALLS[(tool, key)]


def maybe_fail(tool: str, document_id: str, call_number: int) -> None:
    if document_id == DOC_RATE_LIMITED and call_number % 2 == 1:
        raise SimulatedHTTPError(429, f"{tool}: Too Many Requests", retry_after=1)
    if document_id == DOC_FLAKY_503 and call_number % 3 != 0:
        raise SimulatedHTTPError(503, f"{tool}: Service Unavailable")
    if document_id == DOC_ALWAYS_503:
        raise SimulatedHTTPError(503, f"{tool}: Service Unavailable", retry_after=5)


DOCUMENT_CATALOG: dict[str, list[dict]] = {
    "cuenta_ahorros": [
        {"name": "Cédula de identidad", "description": "Original vigente, ambos lados.", "mandatory": True},
        {"name": "Planilla de servicio básico", "description": "De los últimos 3 meses.", "mandatory": True},
        {"name": "Depósito inicial", "description": "Mínimo USD 20.", "mandatory": False},
    ],
    "cuenta_corriente": [
        {"name": "Cédula de identidad", "description": "Original vigente, ambos lados.", "mandatory": True},
        {"name": "Planilla de servicio básico", "description": "De los últimos 3 meses.", "mandatory": True},
        {"name": "Certificado de ingresos", "description": "Rol de pagos o declaración de impuestos.", "mandatory": True},
        {"name": "Referencia bancaria", "description": "De otra institución financiera.", "mandatory": True},
    ],
    "tarjeta_credito": [
        {"name": "Cédula de identidad", "description": "Original vigente, ambos lados.", "mandatory": True},
        {"name": "Certificado de ingresos", "description": "Últimos 3 roles de pago.", "mandatory": True},
        {"name": "Estados de cuenta", "description": "Últimos 3 meses.", "mandatory": False},
    ],
}
