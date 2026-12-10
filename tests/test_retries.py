"""Reintentos ante 429/503 (RetryPolicy por nodo) en tools y LLM."""

from __future__ import annotations

from types import SimpleNamespace

from llm.tiers import ModelTier
from tests.conftest import START_URL, VALID, body
from tools._simulation import CALLS, DOC_ALWAYS_503, DOC_FLAKY_503, DOC_RATE_LIMITED


class FakeHTTPStatusError(Exception):
    def __init__(self, status: int, retry_after: str | None = None) -> None:
        super().__init__(f"HTTP {status}")
        self.status_code = status
        self.response = SimpleNamespace(status_code=status, headers={"retry-after": retry_after} if retry_after else {})


def test_tool_429_is_retried_and_succeeds(client):
    r = client.post(START_URL, json=body(DOC_RATE_LIMITED))

    assert r.status_code == 200
    assert r.json()["status"] == "documentation_required"
    assert CALLS[("check_risk_lists", DOC_RATE_LIMITED)] == 2  # 429 + éxito


def test_tool_503_twice_is_retried_and_succeeds(client):
    r = client.post(START_URL, json=body(DOC_FLAKY_503))

    assert r.status_code == 200
    assert CALLS[("check_risk_lists", DOC_FLAKY_503)] == 3  # 503, 503, éxito


def test_tool_503_persistent_returns_503_with_retry_after(client, settings):
    r = client.post(START_URL, json=body(DOC_ALWAYS_503))

    assert r.status_code == 503
    assert r.headers["Retry-After"] == "5"  # el que mandó el servicio
    assert r.json()["error"] == "dependency_unavailable"
    assert r.json()["case_id"]
    assert CALLS[("check_risk_lists", DOC_ALWAYS_503)] == settings.retry_max_attempts


def test_llm_429_is_retried_on_same_tier_without_counting_as_attempt(make_client):
    client = make_client(basic=[FakeHTTPStatusError(429, retry_after="2"), VALID])

    data = client.post(START_URL, json=body()).json()

    assert data["trace"]["llm_tier_used"] == "basic"
    assert data["trace"]["llm_attempts"] == 1
    assert client.llm_calls == {ModelTier.BASIC: 2}


def test_llm_503_exhausting_retries_returns_503(make_client, settings):
    client = make_client(basic=[FakeHTTPStatusError(503)] * settings.retry_max_attempts)

    r = client.post(START_URL, json=body())

    assert r.status_code == 503
    assert r.headers["Retry-After"] == str(settings.unavailable_retry_after_seconds)
    assert client.llm_calls == {ModelTier.BASIC: settings.retry_max_attempts}


def test_llm_401_is_not_retried_and_returns_500(make_client):
    client = make_client(basic=[FakeHTTPStatusError(401)])

    r = client.post(START_URL, json=body())

    assert r.status_code == 500
    assert r.json()["error"] == "onboarding_failed"
    assert client.llm_calls == {ModelTier.BASIC: 1}
