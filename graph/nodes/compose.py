"""Redacción de la respuesta final con LLM y su revisión.

Flujo de calidad (independiente de los reintentos por 429/503):

    intento 1: tier BASIC
        └─ review_response falla ─► intento 2: tier ROBUST, con las violaciones como feedback
                                        └─ falla ─► fallback_template (respuesta determinística)

"Falla" incluye: salida que no valida contra `OnboardingReply` (OutputError), un
4xx del proveedor (BadRequestError, p. ej. un schema que ese modelo no acepta) y
una salida válida pero incorrecta según `review_response`.

Las fallas transitorias (429/503/5xx/timeout) NO cuentan como intento: se
re-levantan y el `RetryPolicy` del nodo repite la llamada con el mismo tier.
Las fatales (401/403) también se re-levantan: cambiar de modelo no las arregla.
"""

from __future__ import annotations

import json
import logging
import re
from functools import cache
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from config import Settings
from contracts import PRODUCT_LABELS
from graph.nodes.text import first_name, normalize
from graph.state import OnboardingState
from llm.errors import FatalError, TransientError, classify
from llm.router import LLMRouter
from llm.structured import invoke_structured
from llm.tiers import ModelTier
from schemas.llm import OnboardingReply

logger = logging.getLogger("onboarding.compose")

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"

# Términos internos que nunca deben llegar al prospecto.
_FORBIDDEN = re.compile(r"\b(riesgo|risk|ofac|pep|sancion\w*|lavado|listas? (restrictiva|de control)\w*)\b")


@cache
def _load_prompt(name: str) -> str:
    return (_PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


def _tier_for_attempt(attempt: int) -> ModelTier:
    return ModelTier.BASIC if attempt == 0 else ModelTier.ROBUST


def _context(state: OnboardingState) -> dict[str, Any]:
    req = state["request"]
    context: dict[str, Any] = {
        "prospect_first_name": first_name(req["prospect_name"]),
        "product": req["product"],
        "product_label": PRODUCT_LABELS.get(req["product"], req["product"]),
        "required_documents": [
            {"name": d["name"], "description": d.get("description", ""), "mandatory": d["mandatory"]}
            for d in state["documentation"]["required_documents"]
        ],
    }
    if state.get("compose_attempts", 0) > 0 and state.get("reply_violations"):
        context["previous_attempt_violations"] = state["reply_violations"]
    return context


def make_compose_response(settings: Settings, llm_router: LLMRouter):
    async def compose_response(state: OnboardingState) -> dict[str, Any]:
        attempt = state.get("compose_attempts", 0)
        tier = _tier_for_attempt(attempt)
        messages = [
            SystemMessage(_load_prompt("compose_response")),
            HumanMessage(json.dumps(_context(state), ensure_ascii=False)),
        ]
        logger.info("compose_response intento %d con tier %s (%s)", attempt + 1, tier, llm_router.model_name(tier))
        try:
            reply = await invoke_structured(
                llm_router.get(tier),
                messages,
                OnboardingReply,
                method=settings.llm_structured_method,
                retry_after_cap=settings.retry_after_cap,
            )
        except Exception as exc:
            error = classify(exc)
            if isinstance(error, (TransientError, FatalError)):
                raise  # transitoria -> RetryPolicy del nodo; fatal -> HTTP 500
            kind = type(error).__name__
            logger.warning("tier %s devolvió una salida inutilizable (%s): %s", tier, kind, error)
            return {
                "llm_tier": tier.value,
                "compose_attempts": attempt + 1,
                "draft": None,
                "reply_violations": [f"salida_invalida ({kind}): {str(error)[:300]}"],
            }
        return {
            "llm_tier": tier.value,
            "compose_attempts": attempt + 1,
            "draft": reply.model_dump(),
            "reply_violations": [],
        }

    return compose_response


def make_review_response(settings: Settings):
    def review_response(state: OnboardingState) -> dict[str, Any]:
        draft_data = state.get("draft")
        if draft_data is None:
            violations = state.get("reply_violations") or ["el modelo no devolvió respuesta"]
            return {"reply_violations": violations}

        draft = OnboardingReply.model_validate(draft_data)
        violations: list[str] = []

        expected = {normalize(d["name"]): d["name"] for d in state["documentation"]["required_documents"]}
        received = {normalize(name) for name in draft.required_documents}
        missing = [name for key, name in expected.items() if key not in received]
        invented = [name for name in draft.required_documents if normalize(name) not in expected]
        if missing:
            violations.append(f"faltan documentos requeridos: {missing}")
        if invented:
            violations.append(f"documentos que no están en el contexto: {invented}")

        message = draft.message.strip()
        if not message:
            violations.append("message vacío")
        elif len(message) > settings.reply_max_chars:
            violations.append(f"message de {len(message)} caracteres (máximo {settings.reply_max_chars})")

        steps = [step for step in draft.next_steps if step.strip()]
        if not 1 <= len(steps) <= settings.reply_max_next_steps or len(steps) != len(draft.next_steps):
            violations.append(f"next_steps debe tener entre 1 y {settings.reply_max_next_steps} pasos no vacíos")

        prospect_text = normalize(" ".join([message, *draft.next_steps]))
        if state["request"]["document_id"] in prospect_text:
            violations.append("expone el número de documento")
        if match := _FORBIDDEN.search(prospect_text):
            violations.append(f"menciona información interna ({match.group(0)!r})")

        if violations:
            logger.warning("review_response rechazó el intento %d: %s", state.get("compose_attempts", 0), violations)
        return {"reply_violations": violations}

    return review_response


def fallback_template(state: OnboardingState) -> dict[str, Any]:
    """Último recurso cuando ningún tier produjo una respuesta aceptable: un texto
    determinístico que sólo usa datos verificados."""
    req = state["request"]
    docs = state["documentation"]["required_documents"]
    mandatory = [d["name"] for d in docs if d["mandatory"]]
    optional = [d["name"] for d in docs if not d["mandatory"]]
    label = PRODUCT_LABELS.get(req["product"], req["product"])
    message = f"Hola {first_name(req['prospect_name'])}, para continuar con tu {label} necesitamos: " + ", ".join(
        mandatory
    )
    if optional:
        message += f". Opcionalmente puedes presentar: {', '.join(optional)}"
    message += "."
    logger.warning("caso %s: se usa la plantilla de respaldo", state["case_id"])
    return {
        "fallback_used": True,
        "draft": {
            "message": message,
            "required_documents": [d["name"] for d in docs],
            "next_steps": [
                "Reúne los documentos indicados.",
                "Preséntalos en la sección de documentos o en cualquier agencia.",
            ],
        },
    }
