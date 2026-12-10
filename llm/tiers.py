"""Los dos niveles de LLM del orquestador.

`BASIC` es el que se intenta primero (barato y rápido). `ROBUST` sólo entra
cuando la respuesta del básico no pasó la revisión: es una decisión del grafo en
runtime (graph/routing.py), nunca una elección fija.
"""

from __future__ import annotations

from enum import StrEnum


class ModelTier(StrEnum):
    BASIC = "basic"
    ROBUST = "robust"
