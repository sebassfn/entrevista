from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from api.app import create_app
from config import Settings
from llm.fake import FakeOnboardingChatModel
from llm.router import LLMRouter
from llm.tiers import ModelTier
from tools import _simulated_apis, _simulated_db, escalation, identity, risk

START_URL = "/api/v1/onboarding/start"


VALID_CEDULA = "1712345675"


def body(document_id: str = VALID_CEDULA, product: str = "cuenta_ahorros", name: str = "Juan Perez") -> dict:
    return {"prospect_name": name, "document_id": document_id, "product": product}


@pytest.fixture(autouse=True)
def _reset_simulation(monkeypatch: pytest.MonkeyPatch) -> None:
    _simulated_apis.reset()
    _simulated_db.reset()
    monkeypatch.setattr(identity, "registro_civil_transport", None)
    monkeypatch.setattr(risk, "buro_transport", None)
    monkeypatch.setattr(escalation, "escalamiento_transport", None)


def api_calls(api: str) -> int:
    """Peticiones recibidas por una API simulada: registro_civil, buro, escalamiento."""
    return sum(n for (name, _), n in _simulated_apis.CALLS.items() if name == api)


def fixed_response(status_code: int, payload: object):
    import httpx

    return httpx.MockTransport(lambda request: httpx.Response(status_code, json=payload))


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        llm_provider="fake",
        checkpoint_backend="memory",
        retry_initial_interval=0.001,
        retry_max_interval=0.002,
        retry_after_cap=0.001,
    )


VALID = "valid"


class ScriptedModel:
    """Chat model guionado: cada `ainvoke` consume el siguiente paso del guion.

    Paso = `VALID` (respuesta correcta generada desde el contexto), un dict
    (se valida contra el schema pedido) o una excepción (se levanta).
    """

    def __init__(self, tier: ModelTier, script: list[Any], calls: Counter) -> None:
        self._tier = tier
        self._script = list(script)
        self._calls = calls

    def with_structured_output(self, schema: type, **_: Any) -> "ScriptedModel":
        self._schema = schema
        return self

    async def ainvoke(self, messages: list[Any], *_: Any, **__: Any) -> Any:
        self._calls[self._tier] += 1
        step = self._script.pop(0) if self._script else VALID
        if isinstance(step, BaseException):
            raise step
        if step == VALID:
            return await FakeOnboardingChatModel().with_structured_output(self._schema).ainvoke(messages)
        return self._schema.model_validate(step)


@pytest.fixture
def make_client(settings: Settings) -> Iterator[Callable[..., TestClient]]:
    """`make_client(basic=[...], robust=[...])` -> TestClient con LLMs guionados.
    `client.llm_calls[ModelTier.BASIC]` cuenta las llamadas por tier."""
    opened: list[TestClient] = []

    def _make(basic: list[Any] | None = None, robust: list[Any] | None = None, **overrides: Any) -> TestClient:
        calls: Counter = Counter()
        app_settings = settings.model_copy(update=overrides) if overrides else settings
        router = LLMRouter(
            app_settings,
            overrides={
                ModelTier.BASIC: ScriptedModel(ModelTier.BASIC, basic or [], calls),
                ModelTier.ROBUST: ScriptedModel(ModelTier.ROBUST, robust or [], calls),
            },
        )
        client = TestClient(create_app(app_settings, llm_router=router), raise_server_exceptions=False)
        client.__enter__()
        client.llm_calls = calls  # type: ignore[attr-defined]
        opened.append(client)
        return client

    yield _make
    for client in opened:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()
