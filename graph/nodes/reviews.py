"""Revisión determinística de las respuestas de las tools.

Es el trabajo central del orquestador: no confía en lo que devuelve una tool.
Primero valida la FORMA contra `schemas/tools.py`; después la COHERENCIA. Una
respuesta que no pasa no se usa: se fija `escalation_reason` y el caso va a un
humano con todo lo recolectado.
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from config import Settings
from graph.nodes.text import normalize
from graph.state import OnboardingState
from schemas.tools import DocumentationResult, IdentityResult, RiskResult

logger = logging.getLogger("onboarding.reviews")


def _invalid(tool: str, raw: Any, exc: ValidationError) -> str:
    if raw is None:
        # `call_*` ya anotó por qué no hay respuesta (servicio devolvió algo inutilizable).
        return f"{tool}: sin respuesta utilizable"
    fields = sorted({".".join(str(p) for p in err["loc"]) or "<raíz>" for err in exc.errors()})
    return f"{tool}: respuesta inválida (campos: {', '.join(fields)})"


def _escalate(reason: str, issue: str, **extra: Any) -> dict[str, Any]:
    logger.info("revisión -> escalar (%s): %s", reason, issue)
    return {"escalation_reason": reason, "review_issues": [issue], **extra}


def make_review_identity(settings: Settings):
    def review_identity(state: OnboardingState) -> dict[str, Any]:
        raw = state.get("identity_raw")
        try:
            result = IdentityResult.model_validate(raw)
        except ValidationError as exc:
            return _escalate("identity_response_invalid", _invalid("verify_identity", raw, exc), identity=None)

        identity = result.model_dump()
        if not result.verified:
            return _escalate(
                "identity_not_verified",
                f"verify_identity: identidad no verificada (confianza {result.confidence:.2f})",
                identity=identity,
            )
        if result.confidence < settings.identity_min_confidence:
            # La tool dice "verificado" pero con menos confianza de la que exige el orquestador.
            return _escalate(
                "identity_low_confidence",
                f"verify_identity: verificada con confianza {result.confidence:.2f} "
                f"(mínimo {settings.identity_min_confidence:.2f})",
                identity=identity,
            )
        return {"identity": identity, "escalation_reason": None}

    return review_identity


def review_risk(state: OnboardingState) -> dict[str, Any]:
    raw = state.get("risk_raw")
    try:
        result = RiskResult.model_validate(raw)
    except ValidationError as exc:
        return _escalate("risk_response_invalid", _invalid("check_risk_lists", raw, exc), risk=None)

    risk = result.model_dump()
    if result.risk_level == "high":
        return _escalate(
            "risk_high", f"check_risk_lists: riesgo alto ({len(result.matches)} coincidencias)", risk=risk
        )
    if result.risk_level == "low" and result.matches:
        # Incoherente: "bajo" pero con coincidencias. No se adivina cuál de las dos es la verdad.
        return _escalate(
            "risk_response_inconsistent",
            "check_risk_lists: riesgo bajo con coincidencias en listas",
            risk=risk,
        )
    return {"risk": risk, "escalation_reason": None}


def make_review_documentation(settings: Settings):
    def review_documentation(state: OnboardingState) -> dict[str, Any]:
        """El orquestador no sabe cuáles son los requisitos correctos de cada
        producto; sólo exige las características mínimas de una respuesta útil."""
        raw = state.get("documentation_raw")
        try:
            result = DocumentationResult.model_validate(raw)
        except ValidationError as exc:
            return _escalate("documentation_invalid", _invalid("prepare_documentation", raw, exc), documentation=None)

        problems: list[str] = []
        requested = state["request"]["product"]
        docs = result.required_documents
        if result.product != requested:
            problems.append(f"producto {result.product!r} distinto del solicitado {requested!r}")
        if not docs:
            problems.append("lista de documentos vacía")
        if len(docs) > settings.max_required_documents:
            problems.append(f"{len(docs)} documentos (máximo {settings.max_required_documents})")
        if any(not doc.name.strip() for doc in docs):
            problems.append("documento sin nombre")
        names = [normalize(doc.name) for doc in docs if doc.name.strip()]
        if len(names) != len(set(names)):
            problems.append("documentos duplicados")
        if docs and not any(doc.mandatory for doc in docs):
            problems.append("ningún documento obligatorio")

        if problems:
            return _escalate(
                "documentation_invalid",
                "prepare_documentation: " + "; ".join(problems),
                documentation=result.model_dump(),
            )
        return {"documentation": result.model_dump(), "escalation_reason": None}

    return review_documentation
