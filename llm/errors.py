"""Clasificación uniforme de fallas: LLM, tools y cualquier dependencia HTTP.

Ningún nodo mira el tipo de excepción nativo de un SDK (`openai.RateLimitError`,
`httpx.TimeoutException`...). Todo pasa por `classify()`, que lo traduce a una de
cuatro categorías; con eso `graph/policies.py` decide si reintentar sin saber qué
dependencia falló:

- `TransientError`: 408, 425, 429, 5xx (incluido 503), timeouts y errores de
  conexión. Vale la pena reintentar la MISMA llamada con backoff. Trae
  `retry_after` si el servidor lo indicó (`Retry-After`).
- `BadRequestError`: otros 4xx. Reintentar igual no cambia nada.
- `FatalError`: 401/403, credenciales o configuración. Ni reintentar ni escalar.
- `OutputError`: la llamada salió bien pero la salida no sirve (no es JSON, no
  valida contra el Pydantic pedido, el modelo se negó o se cortó). Para el LLM
  es motivo de pasar al tier robusto, no de reintentar igual.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError


class ClassifiedError(Exception):
    """Raíz de la jerarquía clasificada."""


@dataclass
class TransientError(ClassifiedError):
    message: str
    retry_after: float | None = None

    def __str__(self) -> str:
        return self.message


@dataclass
class BadRequestError(ClassifiedError):
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass
class FatalError(ClassifiedError):
    message: str

    def __str__(self) -> str:
        return self.message


@dataclass
class OutputError(ClassifiedError):
    message: str

    def __str__(self) -> str:
        return self.message


# 408 Request Timeout, 425 Too Early, 429 Too Many Requests,
# 500/502/503/504 errores del servidor, 529 Overloaded.
_TRANSIENT_STATUS = {408, 425, 429, 500, 502, 503, 504, 529}
_FATAL_STATUS = {401, 403}

# Timeouts y errores de conexión que no traen status: se matchean por nombre de
# clase para no acoplarse a un SDK concreto (openai, httpx, asyncio...).
# Se busca en toda la jerarquía (MRO): `httpx.TimeoutException` cubre Connect/Read/
# Write/PoolTimeout y `httpx.NetworkError` cubre Connect/Read/Write/CloseError.
_CONNECTIVITY_NAMES = {
    "APITimeoutError",
    "APIConnectionError",
    "TimeoutException",
    "NetworkError",
    "RemoteProtocolError",
}
# Salidas del modelo que no sirven aunque la llamada HTTP haya salido bien.
_OUTPUT_NAMES = {"LengthFinishReasonError", "ContentFilterFinishReasonError"}


def _status_code(exc: BaseException) -> int | None:
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    code = getattr(getattr(exc, "response", None), "status_code", None)
    return code if isinstance(code, int) else None


def _retry_after(exc: BaseException) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    value = headers.get("retry-after") or headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(float(value), 0.0)
    except (TypeError, ValueError):
        return None


def classify(exc: BaseException) -> ClassifiedError:
    """Nunca levanta. Si no reconoce la excepción degrada a `FatalError`: es más
    seguro que reintentar en loop algo desconocido."""
    if isinstance(exc, ClassifiedError):
        return exc

    status = _status_code(exc)
    if status in _TRANSIENT_STATUS:
        return TransientError(str(exc), retry_after=_retry_after(exc))
    if status in _FATAL_STATUS:
        return FatalError(str(exc))
    if status is not None and 400 <= status < 500:
        return BadRequestError(str(exc))
    if status is not None and status >= 500:
        return TransientError(str(exc), retry_after=_retry_after(exc))

    if isinstance(exc, (OutputParserException, ValidationError, json.JSONDecodeError)):
        return OutputError(str(exc))
    name = type(exc).__name__
    if name in _OUTPUT_NAMES:
        return OutputError(str(exc))
    lineage = {cls.__name__ for cls in type(exc).__mro__}
    if lineage & _CONNECTIVITY_NAMES or isinstance(exc, (TimeoutError, ConnectionError)):
        return TransientError(str(exc))

    return FatalError(f"Error no reconocido ({name}): {exc}")


def is_transient(exc: BaseException) -> bool:
    return isinstance(classify(exc), TransientError)


async def respect_retry_after(exc: BaseException, *, cap: float) -> None:
    """Si la falla es transitoria y el servidor mandó `Retry-After`, espera ese
    tiempo (recortado a `cap`) ANTES de que el llamador re-levante la excepción.
    El backoff exponencial del `RetryPolicy` del nodo se suma encima: esto respeta
    lo que pidió el proveedor sin reemplazar el mecanismo genérico."""
    classified = classify(exc)
    if isinstance(classified, TransientError) and classified.retry_after:
        await asyncio.sleep(min(classified.retry_after, cap))
