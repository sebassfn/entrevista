"""Configuración del orquestador: el ÚNICO lugar que lee el entorno.

Todo se configura con variables `ONBOARDING_*` (o un `.env` en el directorio de
trabajo). La clave de OpenRouter se acepta también como `OPENROUTER_API_KEY`, que
es el nombre que la mayoría de herramientas ya usan.

Los defaults están pensados para correr localmente: checkpointer SQLite en
`data/`, LLMs de OpenRouter. Los tests usan `llm_provider="fake"` y
`checkpoint_backend="memory"` para no depender de red ni de disco.
"""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONBOARDING_", env_file=".env", extra="ignore")

    # -- LLM (OpenRouter) -------------------------------------------------------
    llm_provider: Literal["openrouter", "fake"] = "openrouter"
    openrouter_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("ONBOARDING_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
    )
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Los dos únicos niveles de LLM: el básico se intenta primero; el robusto sólo
    # cuando la respuesta del básico no pasa la revisión (ver graph/nodes/compose.py).
    llm_basic_model: str = "anthropic/claude-haiku-5.5"
    llm_robust_model: str = "anthropic/claude-opus-5.5"
    # `reasoning.effort` de OpenRouter. `None` = default del modelo.
    llm_basic_reasoning_effort: str | None = "low"
    llm_robust_reasoning_effort: str | None = "medium"
    # `json_schema` usa structured outputs (la clase Pydantic viaja como JSON Schema
    # estricto). `function_calling` fuerza una tool, que Opus 5.5 rechaza: sólo
    # para modelos que no soporten structured outputs.
    llm_structured_method: Literal["json_schema", "function_calling"] = "json_schema"
    llm_timeout_seconds: float = 60.0
    llm_max_tokens: int = 8000
    # Intentos de redacción: 1 con el básico + 1 con el robusto. Agotados -> plantilla.
    max_compose_attempts: int = 2

    # -- Reintentos ante fallas transitorias (429, 503, 5xx, timeouts) ----------
    retry_max_attempts: int = 4
    retry_initial_interval: float = 0.5
    retry_backoff_factor: float = 2.0
    retry_max_interval: float = 20.0
    # Tope a lo que se espera por un `Retry-After` del servidor.
    retry_after_cap: float = 30.0
    # `Retry-After` que devuelve el endpoint en un 503 si la dependencia no dio uno.
    unavailable_retry_after_seconds: int = 30

    # -- Checkpointer -----------------------------------------------------------
    # `sqlite` local por ahora; `cosmos` se agrega como otro backend en
    # persistence/checkpointer.py sin tocar el grafo.
    checkpoint_backend: Literal["sqlite", "memory"] = "sqlite"
    checkpoint_sqlite_path: str = "data/checkpoints.sqlite"

    # -- Revisión de respuestas -------------------------------------------------
    # Confianza mínima que el orquestador exige a `verify_identity`, aparte de
    # su `verified`: si la tool afirma "verificado" con menos, el caso va a humano.
    identity_min_confidence: float = 0.85
    max_required_documents: int = 15
    reply_max_chars: int = 1200
    reply_max_next_steps: int = 5

    log_level: str = "INFO"
