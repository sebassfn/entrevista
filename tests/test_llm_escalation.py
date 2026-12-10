"""Reintento por calidad: BASIC -> ROBUST -> plantilla de respaldo."""

from __future__ import annotations

from langchain_core.exceptions import OutputParserException

from llm.tiers import ModelTier
from tests.conftest import START_URL, VALID, body

ALL_DOCS = ["Cédula de identidad", "Planilla de servicio básico", "Depósito inicial"]


def _reply(**overrides):
    reply = {
        "message": "Hola Juan, necesitamos tus documentos.",
        "required_documents": ALL_DOCS,
        "next_steps": ["Reúne los documentos."],
    }
    return {**reply, **overrides}


def test_basic_missing_a_document_escalates_to_robust(make_client):
    client = make_client(basic=[_reply(required_documents=ALL_DOCS[:2])], robust=[VALID])

    data = client.post(START_URL, json=body()).json()

    assert data["status"] == "documentation_required"
    assert data["trace"]["llm_tier_used"] == "robust"
    assert data["trace"]["llm_attempts"] == 2
    assert data["trace"]["fallback_used"] is False
    assert client.llm_calls == {ModelTier.BASIC: 1, ModelTier.ROBUST: 1}


def test_basic_output_that_does_not_parse_escalates_to_robust(make_client):
    client = make_client(basic=[OutputParserException("no es JSON")], robust=[VALID])

    data = client.post(START_URL, json=body()).json()

    assert data["trace"]["llm_tier_used"] == "robust"
    assert client.llm_calls == {ModelTier.BASIC: 1, ModelTier.ROBUST: 1}


def test_invented_document_is_rejected(make_client):
    client = make_client(basic=[_reply(required_documents=[*ALL_DOCS, "Pasaporte"])], robust=[VALID])

    data = client.post(START_URL, json=body()).json()

    assert data["trace"]["llm_tier_used"] == "robust"


def test_internal_information_in_message_is_rejected(make_client):
    leaked = _reply(message="Hola Juan, tu nivel de riesgo es bajo, trae tus documentos.")
    client = make_client(basic=[leaked], robust=[VALID])

    data = client.post(START_URL, json=body()).json()

    assert data["trace"]["llm_tier_used"] == "robust"
    assert "riesgo" not in data["message"]


def test_both_tiers_failing_falls_back_to_template(make_client):
    bad = _reply(next_steps=[])
    client = make_client(basic=[bad], robust=[bad])

    data = client.post(START_URL, json=body()).json()

    assert data["status"] == "documentation_required"
    assert data["trace"]["fallback_used"] is True
    assert data["trace"]["llm_attempts"] == 2
    assert "Cédula de identidad" in data["message"]
    assert [d["name"] for d in data["required_documents"]] == ALL_DOCS
    assert client.llm_calls == {ModelTier.BASIC: 1, ModelTier.ROBUST: 1}
