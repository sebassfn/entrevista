"""Chat model determinístico para `ONBOARDING_LLM_PROVIDER=fake`.

Sirve para levantar el endpoint y correr los tests sin clave de OpenRouter. Lee
el contexto JSON que `compose_response` manda en el último mensaje y arma una
respuesta que siempre pasa la revisión. Implementa sólo lo que el orquestador
usa: `with_structured_output(...).ainvoke(messages)`.
"""

from __future__ import annotations

import json
from typing import Any


class _FakeStructured:
    def __init__(self, schema: type) -> None:
        self._schema = schema

    async def ainvoke(self, messages: list[Any], *_: Any, **__: Any) -> Any:
        context = json.loads(messages[-1].content)
        names = [doc["name"] for doc in context["required_documents"]]
        first_name = context["prospect_first_name"]
        product = context["product_label"]
        listing = ", ".join(names)
        return self._schema.model_validate(
            {
                "message": (
                    f"Hola {first_name}, gracias por tu interés en la {product}. "
                    f"Para continuar necesitamos los siguientes documentos: {listing}."
                ),
                "required_documents": names,
                "next_steps": [
                    "Reúne los documentos indicados.",
                    "Súbelos en la sección de documentos o preséntalos en cualquier agencia.",
                ],
            }
        )


class FakeOnboardingChatModel:
    def with_structured_output(self, schema: type, **_: Any) -> _FakeStructured:
        return _FakeStructured(schema)
