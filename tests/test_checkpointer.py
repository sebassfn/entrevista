"""Checkpointer: idempotencia, reanudación tras un 503 y persistencia en SQLite."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from api.app import create_app
from llm.tiers import ModelTier
from tests.conftest import START_URL, body
from tools._simulation import CALLS


class Unavailable(Exception):
    status_code = 503
    response = SimpleNamespace(status_code=503, headers={})


def _tool_calls(tool: str) -> int:
    return sum(n for (name, _), n in CALLS.items() if name == tool)


def test_same_idempotency_key_returns_same_response_without_rerunning(client):
    headers = {"Idempotency-Key": "solicitud-001"}

    first = client.post(START_URL, json=body(), headers=headers).json()
    second = client.post(START_URL, json=body(), headers=headers).json()

    assert first == second
    assert _tool_calls("verify_identity") == 1
    assert client.llm_calls == {ModelTier.BASIC: 1}


def test_idempotency_key_with_different_body_is_a_conflict(client):
    headers = {"Idempotency-Key": "solicitud-002"}
    client.post(START_URL, json=body(), headers=headers)

    r = client.post(START_URL, json=body(product="tarjeta_credito"), headers=headers)

    assert r.status_code == 409


def test_retry_after_503_resumes_from_last_checkpoint(make_client, settings):
    client = make_client(basic=[Unavailable()] * settings.retry_max_attempts)
    headers = {"Idempotency-Key": "solicitud-003"}

    failed = client.post(START_URL, json=body(), headers=headers)
    assert failed.status_code == 503

    resumed = client.post(START_URL, json=body(), headers=headers)

    assert resumed.status_code == 200
    assert resumed.json()["case_id"] == failed.json()["case_id"]
    # Las tools que ya habían respondido no se vuelven a llamar.
    assert _tool_calls("verify_identity") == 1
    assert _tool_calls("check_risk_lists") == 1
    assert _tool_calls("prepare_documentation") == 1


def test_sqlite_checkpoint_survives_restart(settings, tmp_path):
    sqlite_settings = settings.model_copy(
        update={"checkpoint_backend": "sqlite", "checkpoint_sqlite_path": str(tmp_path / "cp.sqlite")}
    )
    headers = {"Idempotency-Key": "solicitud-004"}

    with TestClient(create_app(sqlite_settings)) as first_process:
        first = first_process.post(START_URL, json=body(), headers=headers).json()
    with TestClient(create_app(sqlite_settings)) as second_process:
        second = second_process.post(START_URL, json=body(), headers=headers).json()

    assert (tmp_path / "cp.sqlite").exists()
    assert first == second
    assert _tool_calls("verify_identity") == 1
