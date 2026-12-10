"""Las tools que llama el orquestador.

Hoy devuelven respuestas simuladas (`_simulation.py`) para verificar el
funcionamiento del orquestador. Para conectar los servicios reales sólo cambia
el CUERPO de cada `@tool` (por ejemplo, un `httpx.AsyncClient.post`); la firma y
el grafo quedan igual. Las fallas HTTP reales (429/503) se clasifican igual que
las simuladas, porque `llm/errors.classify()` mira `status_code` y `Retry-After`.

No las elige el LLM: el grafo las invoca en orden fijo, así que la regla
"riesgo high -> humano" nunca depende de una decisión del modelo.
"""

from tools.documentation import prepare_documentation
from tools.escalation import escalate_to_human
from tools.identity import verify_identity
from tools.risk import check_risk_lists

__all__ = ["check_risk_lists", "escalate_to_human", "prepare_documentation", "verify_identity"]
