"""Versión de las tools de identidad y riesgo que consulta APIs (simuladas).

A diferencia de `tools/`, que devuelve dicts fijos, estas tools:

- `verify_identity(prospect_name, document_id)`: valida la cédula ecuatoriana
  (módulo 10) y luego consulta al Registro Civil. Retorna
  `{"verified": bool, "confidence": 0.0-1.0}`.
- `check_risk_lists(name, document_id)`: consulta al Buró de Crédito y valida su
  respuesta con Pydantic. Retorna `{"risk_level": "low/medium/high", "matches": [...]}`.

Las peticiones son HTTP reales con `httpx`; los servidores simulados están en
`_simulated_apis.py`. Tienen la misma firma que las de `tools/`, así que el grafo
puede usarlas cambiando sólo el import en graph/nodes/tool_calls.py.
"""

from tool_bck.identity import verify_identity
from tool_bck.risk import check_risk_lists

__all__ = ["check_risk_lists", "verify_identity"]
