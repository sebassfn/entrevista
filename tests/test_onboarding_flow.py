"""Rutas del grafo a través del endpoint: documentación, escalamientos y validación."""

from __future__ import annotations

from tests.conftest import START_URL, body
from tools._simulation import CALLS


def test_low_risk_returns_required_documents(client):
    r = client.post(START_URL, json=body("1712345678"))

    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "documentation_required"
    assert [d["name"] for d in data["required_documents"]] == [
        "Cédula de identidad",
        "Planilla de servicio básico",
        "Depósito inicial",
    ]
    assert data["escalation"] is None
    assert data["message"].startswith("Hola Juan")
    assert data["trace"] == {
        "identity_verified": True,
        "risk_level": "low",
        "llm_tier_used": "basic",
        "llm_attempts": 1,
        "fallback_used": False,
        "review_issues": [],
    }
    assert client.llm_calls == {"basic": 1}


def test_medium_risk_continues_to_documentation(client):
    r = client.post(START_URL, json=body("1712345675", product="tarjeta_credito"))

    data = r.json()
    assert data["status"] == "documentation_required"
    assert data["trace"]["risk_level"] == "medium"
    assert len(data["required_documents"]) == 3


def test_high_risk_escalates_to_human_without_preparing_documentation(client):
    r = client.post(START_URL, json=body("1712345679"))

    data = r.json()
    assert r.status_code == 200
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "risk_high"
    assert data["escalation"]["ticket_id"].startswith("HUM-")
    assert data["required_documents"] == []
    # Al prospecto no se le dice por qué.
    assert "riesgo" not in data["message"].lower()
    assert CALLS[("prepare_documentation", "1712345679")] == 0
    assert sum(n for (tool, _), n in CALLS.items() if tool == "escalate_to_human") == 1
    assert client.llm_calls == {}


def test_unverified_identity_escalates_before_risk_check(client):
    r = client.post(START_URL, json=body("1712345677"))

    data = r.json()
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "identity_not_verified"
    assert data["trace"]["identity_verified"] is False
    assert CALLS[("check_risk_lists", "1712345677")] == 0


def test_documentation_without_minimum_characteristics_escalates(client):
    # El catálogo simulado no tiene `credito_consumo`: devuelve una lista vacía.
    r = client.post(START_URL, json=body(product="credito_consumo"))

    data = r.json()
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "documentation_invalid"
    assert any("lista de documentos vacía" in issue for issue in data["trace"]["review_issues"])


def test_invalid_body_is_rejected(client):
    assert client.post(START_URL, json=body(document_id="12345")).status_code == 422
    assert client.post(START_URL, json=body(product="hipoteca")).status_code == 422
    assert client.post(START_URL, json=body(name="J0hn")).status_code == 422
    assert client.post(START_URL, json={**body(), "extra": 1}).status_code == 422


def test_request_id_is_echoed(client):
    r = client.post(START_URL, json=body(), headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
