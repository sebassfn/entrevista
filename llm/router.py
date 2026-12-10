"""`LLMRouter`: qué chat model usar en cada tier.

Cachea una instancia por tier (construir el cliente es barato pero no gratis, y
así el pool HTTP se reutiliza entre requests). `overrides` permite inyectar
modelos en tests sin tocar la configuración.
"""

from __future__ import annotations

from typing import Any

from config import Settings
from llm.providers import build_chat_model, model_name_for
from llm.tiers import ModelTier


class LLMRouter:
    def __init__(self, settings: Settings, *, overrides: dict[ModelTier, Any] | None = None) -> None:
        self._settings = settings
        self._cache: dict[ModelTier, Any] = dict(overrides or {})

    def get(self, tier: ModelTier) -> Any:
        model = self._cache.get(tier)
        if model is None:
            model = build_chat_model(self._settings, tier)
            self._cache[tier] = model
        return model

    def model_name(self, tier: ModelTier) -> str:
        return model_name_for(self._settings, tier)

    def warm_up(self) -> None:
        """Construye ambos tiers al arrancar: una clave faltante falla en el
        arranque del contenedor, no en el primer request."""
        for tier in ModelTier:
            self.get(tier)
