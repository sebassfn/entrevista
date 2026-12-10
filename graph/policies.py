"""Reintentos ante fallas transitorias (429, 503, 5xx, timeouts).

Un solo lugar decide "vale la pena reintentar esto": `llm/errors.classify()`.
El reintento en sí lo hace el `RetryPolicy` nativo de LangGraph sobre el NODO
completo, con backoff exponencial y jitter. Los clientes (SDK de OpenRouter,
tools) no reintentan por su cuenta (`max_retries=0`).

Esto es DISTINTO del reintento por calidad del LLM (pasar del tier básico al
robusto, graph/routing.py): acá se repite la MISMA llamada porque el servidor
dijo "ocupado, probá de nuevo"; allá se cambia de modelo porque la respuesta no
sirvió.
"""

from __future__ import annotations

from langgraph.errors import GraphBubbleUp
from langgraph.types import RetryPolicy

from config import Settings
from llm.errors import is_transient


def should_retry(exc: BaseException) -> bool:
    if isinstance(exc, GraphBubbleUp):
        # `interrupt()` y similares son control de flujo, no errores.
        return False
    return is_transient(exc)


def retry_policy(settings: Settings) -> RetryPolicy:
    return RetryPolicy(
        initial_interval=settings.retry_initial_interval,
        backoff_factor=settings.retry_backoff_factor,
        max_interval=settings.retry_max_interval,
        max_attempts=settings.retry_max_attempts,
        jitter=True,
        retry_on=should_retry,
    )
