"""Modelos Pydantic de las APIs y la base que consultan las tools.

Dos grupos:

- Respuestas de las APIs externas (Registro Civil, Buró de Crédito) y filas de
  la base de datos (catálogo de documentos). Todo JSON o fila que llega se
  valida contra estos modelos ANTES de usarse; si no valida, la tool levanta
  `pydantic.ValidationError` (que `llm/errors.classify()` trata como
  `OutputError`: no se reintenta).
- Lo que devuelve cada tool, para garantizar el contrato hacia el orquestador.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RiskLevel = Literal["low", "medium", "high"]


# -- Registro Civil -------------------------------------------------------------


class RegistroCivilResponse(BaseModel):
    """`GET /ciudadanos/{document_id}` del Registro Civil."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    nombre: str = Field(min_length=2, max_length=200)
    document_id: str = Field(pattern=r"^\d{10}$")


# -- Buró de Crédito ------------------------------------------------------------


class BuroMatch(BaseModel):
    """Una coincidencia en una lista (sanciones, PEP, morosidad...)."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    list_name: str = Field(alias="list", min_length=1)
    name: str = Field(min_length=1)
    score: float = Field(ge=0.0, le=1.0)


class BuroResponse(BaseModel):
    """`POST /consultas` del Buró de Crédito."""

    model_config = ConfigDict(extra="ignore")

    risk_level: RiskLevel
    matches: list[BuroMatch]


# -- Salidas de las tools -------------------------------------------------------


class IdentityVerification(BaseModel):
    verified: bool
    confidence: float = Field(ge=0.0, le=1.0)


class RiskAssessment(BaseModel):
    risk_level: RiskLevel
    matches: list[BuroMatch] = Field(default_factory=list)


# -- Catálogo de documentos -----------------------------------------------------


class DocumentRow(BaseModel):
    """Una fila de `documentos_requeridos` (ver `_simulated_db.py`)."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    nombre: str = Field(min_length=1)
    descripcion: str = ""
    obligatorio: bool


class RequiredDocument(BaseModel):
    name: str
    description: str = ""
    mandatory: bool


class DocumentationRequirements(BaseModel):
    product: str
    required_documents: list[RequiredDocument]


# -- Cola de escalamiento -------------------------------------------------------


class EscalationReceipt(BaseModel):
    """`POST /casos` de la cola de analistas."""

    model_config = ConfigDict(extra="ignore")

    ticket_id: str = Field(min_length=1)
    queue: str
    status: str
