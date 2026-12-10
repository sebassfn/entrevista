"""La llamada al LLM con salida estructurada.

`with_structured_output(OnboardingReply, method="json_schema", strict=True)`
manda la clase Pydantic como `response_format` (JSON Schema estricto) y parsea la
respuesta de vuelta a la clase. Si la salida no valida, LangChain levanta y
`classify()` lo traduce a `OutputError`.
"""

from __future__ import annotations

from typing import Any, Literal, TypeVar

from langchain_core.messages import BaseMessage
from pydantic import BaseModel

from llm.errors import OutputError, respect_retry_after

T = TypeVar("T", bound=BaseModel)


async def invoke_structured(
    llm: Any,
    messages: list[BaseMessage],
    output_model: type[T],
    *,
    method: Literal["json_schema", "function_calling"] = "json_schema",
    retry_after_cap: float = 30.0,
) -> T:
    kwargs: dict[str, Any] = {"method": method}
    if method == "json_schema":
        kwargs["strict"] = True
    structured = llm.with_structured_output(output_model, **kwargs)
    try:
        result = await structured.ainvoke(messages)
    except Exception as exc:
        await respect_retry_after(exc, cap=retry_after_cap)
        raise
    if result is None:
        # Rechazo o respuesta vacía: la llamada "salió bien" pero no hay salida.
        raise OutputError("El modelo no devolvió una salida estructurada.")
    if not isinstance(result, output_model):
        result = output_model.model_validate(result)
    return result
