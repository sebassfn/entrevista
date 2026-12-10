"""Rutas del grafo a través del endpoint: documentación, escalamientos y validación."""

from __future__ import annotations

import pytest

from tests.conftest import START_URL, VALID_CEDULA, api_calls, body, fixed_response
from tools import _simulated_apis as sim
from tools import _simulated_db as db
from tools import escalation, identity, risk

HIGH_RISK = "1722222229"
MEDIUM_RISK = "1733333338"
BAD_CHECK_DIGIT = "1712345678"  # el ejemplo original: formato correcto, dígito verificador incorrecto


def test_low_risk_returns_required_documents(client):
    r = client.post(START_URL, json=body(VALID_CEDULA))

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
    assert api_calls("registro_civil") == 1
    assert api_calls("buro") == 1
    assert db.CALLS["cuenta_ahorros"] == 1


def test_medium_risk_continues_to_documentation(client):
    r = client.post(START_URL, json=body(MEDIUM_RISK, product="cuenta_corriente"))

    data = r.json()
    assert data["status"] == "documentation_required"
    assert data["trace"]["risk_level"] == "medium"
    assert len(data["required_documents"]) == 5


def test_high_risk_escalates_to_human_without_preparing_documentation(client):
    r = client.post(START_URL, json=body(HIGH_RISK))

    data = r.json()
    assert r.status_code == 200
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "risk_high"
    assert data["escalation"]["ticket_id"] == f"HUM-{data['case_id'][:8].upper()}"
    assert data["required_documents"] == []
    # Al prospecto no se le dice por qué.
    assert "riesgo" not in data["message"].lower()
    assert db.CALLS["cuenta_ahorros"] == 0
    assert api_calls("escalamiento") == 1
    assert client.llm_calls == {}


def test_invalid_cedula_escalates_without_querying_registry_or_buro(client):
    r = client.post(START_URL, json=body(BAD_CHECK_DIGIT))

    data = r.json()
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "identity_not_verified"
    assert data["trace"]["identity_verified"] is False
    assert api_calls("registro_civil") == 0
    assert api_calls("buro") == 0


def test_name_not_matching_registry_escalates(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", sim.registro_civil_transport("MARIA GOMEZ TORRES"))

    data = client.post(START_URL, json=body()).json()

    assert data["escalation"]["reason"] == "identity_not_verified"
    assert api_calls("buro") == 0


def test_verified_identity_below_orchestrator_minimum_escalates(make_client, monkeypatch: pytest.MonkeyPatch):
    # "Juan Pérez" dentro de "PEREZ LOPEZ JUAN CARLOS": la tool lo da por verificado con 0.9.
    monkeypatch.setattr(identity, "registro_civil_transport", sim.registro_civil_transport("PEREZ LOPEZ JUAN CARLOS"))
    client = make_client(identity_min_confidence=0.95)

    data = client.post(START_URL, json=body()).json()

    assert data["escalation"]["reason"] == "identity_low_confidence"
    assert data["trace"]["identity_verified"] is True


def test_invalid_registry_payload_escalates_instead_of_failing(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", fixed_response(200, {"name": "Juan"}))

    r = client.post(START_URL, json=body())

    assert r.status_code == 200
    assert r.json()["escalation"]["reason"] == "identity_response_invalid"
    assert any("respuesta inutilizable" in i for i in r.json()["trace"]["review_issues"])


def test_invalid_buro_payload_escalates_instead_of_assuming_low(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(risk, "buro_transport", fixed_response(200, {"risk_level": "critical", "matches": []}))

    r = client.post(START_URL, json=body())

    data = r.json()
    assert r.status_code == 200
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "risk_response_invalid"
    assert data["trace"]["risk_level"] is None
    assert db.CALLS["cuenta_ahorros"] == 0


def test_buro_low_risk_with_matches_is_inconsistent(client, monkeypatch: pytest.MonkeyPatch):
    payload = {"risk_level": "low", "matches": [{"list": "PEP-local", "name": "Juan Perez", "score": 0.4}]}
    monkeypatch.setattr(risk, "buro_transport", fixed_response(200, payload))

    data = client.post(START_URL, json=body()).json()

    assert data["escalation"]["reason"] == "risk_response_inconsistent"


@pytest.mark.parametrize("product", ["tarjeta_credito", "credito_consumo"])
def test_product_without_catalog_escalates(client, product):
    r = client.post(START_URL, json=body(product=product))

    data = r.json()
    assert data["status"] == "escalated_to_human"
    assert data["escalation"]["reason"] == "documentation_invalid"
    assert any("lista de documentos vacía" in issue for issue in data["trace"]["review_issues"])


def test_escalation_api_invalid_response_fails_the_request(client, monkeypatch: pytest.MonkeyPatch):
    # Si no se pudo escalar, el caso no puede terminar: 500 (el checkpoint queda guardado).
    monkeypatch.setattr(escalation, "escalamiento_transport", fixed_response(201, {"ok": True}))

    r = client.post(START_URL, json=body(HIGH_RISK))

    assert r.status_code == 500
    assert r.json()["case_id"]


def test_invalid_body_is_rejected(client):
    assert client.post(START_URL, json=body(document_id="12345")).status_code == 422
    assert client.post(START_URL, json=body(product="hipoteca")).status_code == 422
    assert client.post(START_URL, json=body(name="J0hn")).status_code == 422
    assert client.post(START_URL, json={**body(), "extra": 1}).status_code == 422


def test_request_id_is_echoed(client):
    r = client.post(START_URL, json=body(), headers={"X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
