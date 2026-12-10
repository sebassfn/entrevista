"""La clase Pydantic que se envía al LLM como formato de respuesta.

`invoke_structured` (llm/structured.py) la pasa a `with_structured_output`, que
la convierte en el JSON Schema de `response_format` de la petición: el modelo
tiene que responder un JSON que valide contra ella.

Sin restricciones de longitud/cantidad en el schema a propósito: los proveedores
de structured outputs no soportan todas las palabras clave de JSON Schema
(`maxLength`, `maxItems`...). Esos límites los verifica `review_response`, que
además puede explicarle al modelo robusto qué falló.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class OnboardingReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(
        description=(
            "Mensaje en español, cordial y claro, dirigido al prospecto por su nombre, "
            "que explique qué documentos debe presentar para continuar con el producto."
        )
    )
    required_documents: list[str] = Field(
        description=(
            "Nombres de TODOS los documentos requeridos, copiados exactamente como "
            "aparecen en el contexto. Ni uno más, ni uno menos."
        )
    )
    next_steps: list[str] = Field(
        description="Entre 1 y 5 próximos pasos concretos para el prospecto, en español."
    )
