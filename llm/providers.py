"""Construcción de chat models: OpenRouter (real) o `fake` (tests / demo sin clave).

OpenRouter expone una API compatible con OpenAI, así que se instancia con
`ChatOpenAI` apuntando a su `base_url`.

`max_retries=0` es deliberado: los reintentos ante 429/503 los hace el
`RetryPolicy` del NODO del grafo (graph/policies.py). Si el SDK también
reintentara, los intentos se multiplicarían en silencio (4 del nodo x 3 del SDK).

No se envía `temperature`: los modelos actuales de Claude la rechazan.
"""

from __future__ import annotations

from typing import Any

from config import Settings
from llm.fake import FakeOnboardingChatModel
from llm.tiers import ModelTier


def model_name_for(settings: Settings, tier: ModelTier) -> str:
    if settings.llm_provider == "fake":
        return f"fake-{tier.value}"
    return settings.llm_robust_model if tier is ModelTier.ROBUST else settings.llm_basic_model


def _reasoning_effort(settings: Settings, tier: ModelTier) -> str | None:
    return settings.llm_robust_reasoning_effort if tier is ModelTier.ROBUST else settings.llm_basic_reasoning_effort


def build_chat_model(settings: Settings, tier: ModelTier) -> Any:
    if settings.llm_provider == "fake":
        return FakeOnboardingChatModel()

    from langchain_openai import ChatOpenAI

    if settings.openrouter_api_key is None:
        raise ValueError("Falta OPENROUTER_API_KEY (o ONBOARDING_OPENROUTER_API_KEY) para llm_provider=openrouter.")

    effort = _reasoning_effort(settings, tier)
    return ChatOpenAI(
        model=model_name_for(settings, tier),
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        max_retries=0,
        timeout=settings.llm_timeout_seconds,
        max_tokens=settings.llm_max_tokens,
        extra_body={"reasoning": {"effort": effort}} if effort else None,
    )
