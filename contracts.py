"""Contrato HTTP del endpoint `POST /api/v1/onboarding/start`.

Es lo único que ven los clientes. Los schemas internos (respuestas de tools,
salida del LLM) viven en `schemas/` y nunca se exponen tal cual.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Product(StrEnum):
    CUENTA_AHORROS = "cuenta_ahorros"
    CUENTA_CORRIENTE = "cuenta_corriente"
    TARJETA_CREDITO = "tarjeta_credito"
    CREDITO_CONSUMO = "credito_consumo"


PRODUCT_LABELS: dict[str, str] = {
    Product.CUENTA_AHORROS: "cuenta de ahorros",
    Product.CUENTA_CORRIENTE: "cuenta corriente",
    Product.TARJETA_CREDITO: "tarjeta de crédito",
    Product.CREDITO_CONSUMO: "crédito de consumo",
}


class OnboardingStartRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        json_schema_extra={
            "examples": [{"prospect_name": "Juan Perez", "document_id": "1712345675", "product": "cuenta_ahorros"}]
        },
    )

    prospect_name: str = Field(
        min_length=2,
        max_length=120,
        pattern=r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ' .-]+$",
        description="Nombre completo del prospecto.",
    )
    document_id: str = Field(pattern=r"^\d{10}$", description="Cédula: 10 dígitos.")
    product: Product


class OnboardingStatus(StrEnum):
    DOCUMENTATION_REQUIRED = "documentation_required"
    ESCALATED_TO_HUMAN = "escalated_to_human"


class RequiredDocumentOut(BaseModel):
    name: str
    description: str = ""
    mandatory: bool


class EscalationInfo(BaseModel):
    ticket_id: str
    reason: str


class OnboardingTrace(BaseModel):
    """Qué pasó dentro del orquestador. Para el sistema que llama, no para el prospecto."""

    identity_verified: bool | None = None
    risk_level: str | None = None
    llm_tier_used: str | None = None
    llm_attempts: int = 0
    fallback_used: bool = False
    review_issues: list[str] = Field(default_factory=list)


class OnboardingStartResponse(BaseModel):
    case_id: str
    status: OnboardingStatus
    message: str
    required_documents: list[RequiredDocumentOut] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    escalation: EscalationInfo | None = None
    trace: OnboardingTrace


class ErrorResponse(BaseModel):
    error: str
    detail: str
    case_id: str | None = None
