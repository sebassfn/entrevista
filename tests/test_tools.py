from __future__ import annotations

import httpx
import pytest
from pydantic import ValidationError

from llm.errors import TransientError, classify
from tools import _simulated_apis as sim
from tools import _simulated_db as db
from tools import escalation, identity, risk
from tools import check_risk_lists, escalate_to_human, prepare_documentation, verify_identity
from tools.cedula import validate_cedula
from tools.identity import name_similarity

VALID_CEDULA = "1712345675"


@pytest.fixture(autouse=True)
def _reset_simulation(monkeypatch: pytest.MonkeyPatch):
    sim.reset()
    monkeypatch.setattr(identity, "registro_civil_transport", None)
    monkeypatch.setattr(risk, "buro_transport", None)


def _fixed_response(status_code: int, payload: object) -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: httpx.Response(status_code, json=payload))


# -- Cédula ---------------------------------------------------------------------


@pytest.mark.parametrize("cedula", ["1712345675", "0912345675", "0102030400", "1722222229", "3012345678"])
def test_valid_cedulas(cedula: str):
    assert validate_cedula(cedula).valid


@pytest.mark.parametrize(
    ("cedula", "reason"),
    [
        ("1712345678", "check_digit"),  # dígito verificador incorrecto
        ("171234567", "format"),  # 9 dígitos
        ("17123456755", "format"),  # 11 dígitos
        ("17123A5675", "format"),
        ("2512345675", "province"),  # provincia 25 no existe
        ("0012345675", "province"),
        ("1762345675", "third_digit"),  # tercer dígito 6: no es persona natural
    ],
)
def test_invalid_cedulas(cedula: str, reason: str):
    result = validate_cedula(cedula)
    assert not result.valid
    assert result.reason.startswith(reason)


# -- verify_identity ------------------------------------------------------------


async def test_verify_identity_valid_cedula_queries_registry():
    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})

    assert result == {"verified": True, "confidence": 1.0}
    assert sim.CALLS[("registro_civil", VALID_CEDULA)] == 1


async def test_verify_identity_invalid_cedula_skips_registry():
    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": "1712345678"})

    assert result == {"verified": False, "confidence": 0.0}
    assert sim.CALLS[("registro_civil", "1712345678")] == 0


async def test_verify_identity_name_mismatch(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", sim.registro_civil_transport("MARIA GOMEZ TORRES"))

    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})

    assert result["verified"] is False
    assert result["confidence"] < identity.VERIFICATION_THRESHOLD


async def test_verify_identity_registry_order_and_accents(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", sim.registro_civil_transport("PEREZ LOPEZ JUAN CARLOS"))

    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})

    assert result == {"verified": True, "confidence": 0.9}


async def test_verify_identity_not_found(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", _fixed_response(404, {"error": "no existe"}))

    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})

    assert result == {"verified": False, "confidence": 0.0}


async def test_verify_identity_registry_answers_other_cedula(monkeypatch: pytest.MonkeyPatch):
    payload = {"nombre": "Juan Pérez", "document_id": "0912345675"}
    monkeypatch.setattr(identity, "registro_civil_transport", _fixed_response(200, payload))

    result = await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})

    assert result == {"verified": False, "confidence": 0.0}


async def test_verify_identity_invalid_registry_payload_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(identity, "registro_civil_transport", _fixed_response(200, {"name": "Juan"}))

    with pytest.raises(ValidationError):
        await verify_identity.ainvoke({"prospect_name": "Juan Pérez", "document_id": VALID_CEDULA})


def test_name_similarity_tolerates_typos():
    assert name_similarity("Juan Peres", "JUAN PEREZ") >= identity.VERIFICATION_THRESHOLD
    assert name_similarity("Juan", "JUAN PEREZ") < identity.VERIFICATION_THRESHOLD


# -- check_risk_lists -----------------------------------------------------------


@pytest.mark.parametrize(
    ("document_id", "risk_level", "list_name"),
    [("1712345675", "low", None), ("1733333338", "medium", "PEP-local"), ("1722222229", "high", "OFAC-SDN")],
)
async def test_check_risk_lists_levels(document_id: str, risk_level: str, list_name: str | None):
    result = await check_risk_lists.ainvoke({"name": "Juan Pérez", "document_id": document_id})

    assert result["risk_level"] == risk_level
    if list_name is None:
        assert result["matches"] == []
    else:
        assert result["matches"] == [{"list": list_name, "name": "Juan Pérez", "score": pytest.approx(0.97 if risk_level == "high" else 0.61)}]


@pytest.mark.parametrize(
    "payload",
    [
        {"risk_level": "critical", "matches": []},  # nivel desconocido
        {"risk_level": "low"},  # falta matches
        {"risk_level": "high", "matches": [{"list": "OFAC", "name": "X", "score": 1.7}]},  # score > 1
        {"risk_level": "high", "matches": [{"name": "X", "score": 0.5}]},  # match sin lista
    ],
)
async def test_check_risk_lists_rejects_invalid_buro_payload(monkeypatch: pytest.MonkeyPatch, payload: dict):
    monkeypatch.setattr(risk, "buro_transport", _fixed_response(200, payload))

    with pytest.raises(ValidationError):
        await check_risk_lists.ainvoke({"name": "Juan Pérez", "document_id": VALID_CEDULA})


async def test_check_risk_lists_429_is_transient_with_retry_after():
    with pytest.raises(httpx.HTTPStatusError) as exc_info:
        await check_risk_lists.ainvoke({"name": "Juan Pérez", "document_id": sim.DOC_RATE_LIMITED})

    classified = classify(exc_info.value)
    assert isinstance(classified, TransientError)
    assert classified.retry_after == 1.0

    # El siguiente intento (lo que haría el RetryPolicy del nodo) sale bien.
    result = await check_risk_lists.ainvoke({"name": "Juan Pérez", "document_id": sim.DOC_RATE_LIMITED})
    assert result["risk_level"] == "low"


async def test_simulated_failure_cedulas_pass_identity():
    for cedula in (sim.DOC_RATE_LIMITED, sim.DOC_FLAKY_503, sim.DOC_ALWAYS_503):
        assert validate_cedula(cedula).valid


# -- prepare_documentation ------------------------------------------------------


async def test_prepare_documentation_reads_catalog_in_order():
    result = await prepare_documentation.ainvoke({"product": "cuenta_corriente", "client_data": {}})

    assert result["product"] == "cuenta_corriente"
    assert [d["name"] for d in result["required_documents"]][:2] == ["Cédula de identidad", "Planilla de servicio básico"]
    assert all(set(d) == {"name", "description", "mandatory"} for d in result["required_documents"])
    assert db.CALLS["cuenta_corriente"] == 1


async def test_prepare_documentation_unknown_product_is_empty():
    result = await prepare_documentation.ainvoke({"product": "tarjeta_credito", "client_data": {}})

    assert result == {"product": "tarjeta_credito", "required_documents": []}


# -- escalate_to_human ----------------------------------------------------------


async def test_escalate_to_human_returns_ticket():
    result = await escalate_to_human.ainvoke({"case": {"case_id": "abcdef12-3456", "reason": "risk_high"}})

    assert result == {"ticket_id": "HUM-ABCDEF12", "queue": "onboarding-compliance", "status": "pending_review"}
    assert sim.CALLS[("escalamiento", "abcdef12-3456")] == 1


async def test_escalate_to_human_invalid_response_raises(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(escalation, "escalamiento_transport", _fixed_response(201, {"ok": True}))

    with pytest.raises(ValidationError):
        await escalate_to_human.ainvoke({"case": {"case_id": "abc"}})
