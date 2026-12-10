"""Lo que el orquestador ESPERA de cada tool.

Las tools devuelven dicts crudos, como lo haría un servicio externo. Validarlos
contra estos modelos es la primera parte de la revisión que hacen los nodos
`review_*` (graph/nodes/reviews.py): una respuesta que no valida no se usa,
se escala.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RiskLevel = Literal["low", "medium", "high"]


class IdentityResult(BaseModel):
    verified: bool
    matched_name: str | None = None
    reason: str | None = None


class RiskResult(BaseModel):
    risk_level: RiskLevel
    matches: list[dict[str, Any]] = Field(default_factory=list)


class RequiredDocument(BaseModel):
    # `extra="allow"`: el orquestador no conoce los requisitos reales del banco,
    # sólo exige la forma mínima; campos adicionales del servicio se conservan.
    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    mandatory: bool


class DocumentationResult(BaseModel):
    product: str
    required_documents: list[RequiredDocument]


class EscalationTicket(BaseModel):
    ticket_id: str
    queue: str
    status: str
