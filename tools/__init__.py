"""Las tools que llama el orquestador.

- `verify_identity(prospect_name, document_id)`: valida la cédula ecuatoriana
  (módulo 10, `cedula.py`) y la contrasta con el Registro Civil.
  Retorna `{"verified": bool, "confidence": 0.0-1.0}`.
- `check_risk_lists(name, document_id)`: consulta al Buró de Crédito.
  Retorna `{"risk_level": "low/medium/high", "matches": [...]}`.
- `prepare_documentation(product, client_data)`: consulta el catálogo
  `documentos_requeridos`. Retorna `{"product", "required_documents": [...]}`.
- `escalate_to_human(case)`: envía el caso a la cola de analistas.
  Retorna `{"ticket_id", "queue", "status"}`.

Las peticiones son HTTP reales con `httpx` y la consulta al catálogo es SQL real;
lo simulado son los servidores (`_simulated_apis.py`, `httpx.MockTransport`) y la
base (`_simulated_db.py`, SQLite en memoria). Para conectar los servicios reales
se cambia el transporte/URL o la conexión; las tools no cambian.

Contrato de errores con el orquestador:
- 429/5xx/timeouts se re-levantan (`httpx.HTTPStatusError`/`httpx.TimeoutException`)
  -> `RetryPolicy` del nodo.
- Una respuesta que no valida levanta `pydantic.ValidationError` -> el nodo la
  registra y la revisión escala el caso a un humano.

No las elige el LLM: el grafo las invoca en orden fijo, así que la regla
"riesgo high -> humano" nunca depende de una decisión del modelo.
"""

from tools.documentation import prepare_documentation
from tools.escalation import escalate_to_human
from tools.identity import verify_identity
from tools.risk import check_risk_lists

__all__ = ["check_risk_lists", "escalate_to_human", "prepare_documentation", "verify_identity"]
