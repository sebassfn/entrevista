from __future__ import annotations

from types import SimpleNamespace

import pytest
from langchain_core.exceptions import OutputParserException

from graph.policies import should_retry
from llm.errors import BadRequestError, FatalError, OutputError, TransientError, classify
from schemas.llm import OnboardingReply


def _http(status: int, retry_after: str | None = None) -> Exception:
    exc = Exception(f"HTTP {status}")
    exc.status_code = status  # type: ignore[attr-defined]
    exc.response = SimpleNamespace(headers={"retry-after": retry_after} if retry_after else {})  # type: ignore[attr-defined]
    return exc


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504, 529])
def test_transient_statuses(status):
    assert isinstance(classify(_http(status)), TransientError)
    assert should_retry(_http(status))


def test_retry_after_header_is_read():
    error = classify(_http(429, retry_after="7"))
    assert isinstance(error, TransientError)
    assert error.retry_after == 7.0


@pytest.mark.parametrize("status,kind", [(401, FatalError), (403, FatalError), (400, BadRequestError), (422, BadRequestError)])
def test_non_retryable_statuses(status, kind):
    assert isinstance(classify(_http(status)), kind)
    assert not should_retry(_http(status))


def test_invalid_llm_output_is_output_error():
    assert isinstance(classify(OutputParserException("x")), OutputError)
    try:
        OnboardingReply.model_validate({"message": "hola"})
    except Exception as exc:
        assert isinstance(classify(exc), OutputError)


def test_connectivity_errors_are_transient():
    class APITimeoutError(Exception):
        pass

    assert isinstance(classify(APITimeoutError()), TransientError)
    assert isinstance(classify(TimeoutError()), TransientError)


def test_unknown_errors_are_fatal():
    assert isinstance(classify(RuntimeError("boom")), FatalError)


def test_real_httpx_errors_from_tools():
    import httpx

    request = httpx.Request("POST", "https://buro.test/consultas")
    response = httpx.Response(503, headers={"Retry-After": "4"}, request=request)
    status_error = httpx.HTTPStatusError("503", request=request, response=response)
    error = classify(status_error)
    assert isinstance(error, TransientError)
    assert error.retry_after == 4.0

    for exc in (httpx.ReadTimeout("t"), httpx.PoolTimeout("t"), httpx.ConnectError("c"), httpx.WriteError("w")):
        assert isinstance(classify(exc), TransientError), type(exc).__name__

    not_found = httpx.HTTPStatusError("422", request=request, response=httpx.Response(422, request=request))
    assert isinstance(classify(not_found), BadRequestError)
