# Onboarding Orchestrator

Orquestador de onboarding bancario sobre **LangGraph**, expuesto con **FastAPI** en
un único endpoint. Coordina tres tools (`verify_identity`, `check_risk_lists`,
`prepare_documentation`), revisa cada respuesta, escala a un humano cuando
corresponde (`escalate_to_human`) y redacta la respuesta final con un LLM de
**OpenRouter**, con cambio a un LLM más robusto si el básico no responde bien.

> Las tools hoy devuelven respuestas simuladas (`tools/_simulation.py`) para
> verificar el orquestador. Para conectar los servicios reales sólo cambia el
> cuerpo de cada `@tool`.

## Endpoint

`POST /api/v1/onboarding/start`

```json
{"prospect_name": "Juan Perez", "document_id": "1712345678", "product": "cuenta_ahorros"}
```

| Header opcional   | Uso |
|-------------------|-----|
| `Idempotency-Key` | `thread_id` del checkpointer. Repetir con la misma key devuelve la misma respuesta, o **reanuda** desde el último nodo completado si el request anterior falló (503). Con otro body → 409. |
| `X-Request-ID`    | Se devuelve igual en la respuesta (correlación). |

| Código | Cuándo |
|--------|--------|
| 200 | `status: "documentation_required"` (con documentos) o `"escalated_to_human"` (con `escalation.ticket_id`) |
| 409 | `Idempotency-Key` reutilizada con otro body |
| 422 | body inválido (cédula ≠ 10 dígitos, producto desconocido, campos extra) |
| 503 | una dependencia siguió fallando tras los reintentos; header `Retry-After` |
| 500 | falla no recuperable (p. ej. credencial inválida del LLM) |

Productos: `cuenta_ahorros`, `cuenta_corriente`, `tarjeta_credito`, `credito_consumo`.

## Grafo

```
START → intake → call_verify_identity (R) → review_identity ──(no verificada / inválida)──┐
                 call_check_risk_lists (R) → review_risk ──────(high / inválida)──────────┤
                 call_prepare_documentation (R) → review_documentation ──(no cumple)──────┤
                 compose_response (R, LLM) → review_response                              ▼
                     ├─ ok ──────────────────────────► finalize      call_escalate_to_human (R)
                     ├─ falla, intentos < 2 ─► compose_response (tier ROBUST + feedback)  │
                     └─ falla en ROBUST ─► fallback_template ─► finalize ◄────────────────┘
(R) = RetryPolicy ante 429/503/5xx/timeout · checkpoint después de cada nodo
```

- **Revisión de tools** (`graph/nodes/reviews.py`): valida la forma contra
  `schemas/tools.py` y la coherencia (nombre coincide, riesgo `low` sin
  coincidencias, documentación no vacía, sin duplicados, con al menos un
  obligatorio, producto correcto). Si no pasa → humano.
- **Respuesta con LLM** (`graph/nodes/compose.py`): la clase Pydantic
  `schemas/llm.OnboardingReply` viaja como `response_format` (JSON Schema
  estricto). `review_response` exige exactamente los documentos de la tool, sin
  información interna (riesgo, listas, cédula) y con 1-5 pasos. Los documentos
  devueltos al cliente salen siempre de la tool, nunca del LLM.

## Dos tipos de reintento

| | Transporte (429/503/5xx/timeout) | Calidad del LLM |
|---|---|---|
| Dónde | `RetryPolicy` de LangGraph en cada nodo (R) | `review_response` + `graph/routing.py` |
| Qué hace | repite la MISMA llamada: backoff exponencial + jitter, respeta `Retry-After` (tope 30 s) | cambia de modelo: BASIC → ROBUST con las violaciones como feedback → plantilla |
| Clasificación | `llm/errors.classify()` → `TransientError` | `OutputError` / `BadRequestError` / revisión fallida |
| Si se agota | 503 + `Retry-After` (reintentar con la misma `Idempotency-Key` reanuda) | `fallback_template` (respuesta determinística) |

Los clientes no reintentan por su cuenta (`max_retries=0`), así no se multiplican los intentos.

## Datos de prueba (tools simuladas)

| `document_id` | Resultado |
|---------------|-----------|
| `1712345678` (o cualquier otro) | riesgo `low` → documentos |
| termina en `5` | riesgo `medium` → documentos |
| termina en `9` | riesgo `high` → humano |
| termina en `7` | identidad no verificada → humano |
| `1742900000` | 429 en la 1ª llamada al Buró → reintento → 200 |
| `1750300000` | 503 dos veces → reintento → 200 |
| `1750000000` | 503 siempre → el endpoint responde 503 |
| producto `credito_consumo` | documentación vacía → humano |

## Ejecutar localmente

```bash
uv sync
cp .env.example .env            # completar OPENROUTER_API_KEY
uv run uvicorn api.app:create_app --factory --reload
# Swagger: http://localhost:8000/docs

# Sin clave de OpenRouter (LLM simulado):
ONBOARDING_LLM_PROVIDER=fake uv run uvicorn api.app:create_app --factory
```

```bash
curl -s -X POST localhost:8000/api/v1/onboarding/start \
  -H 'Content-Type: application/json' -H 'Idempotency-Key: demo-1' \
  -d '{"prospect_name": "Juan Perez", "document_id": "1712345678", "product": "cuenta_ahorros"}'
```

## Tests

```bash
uv run pytest -q     # sin red ni LLM real
```

## Contenedor

```bash
podman build --format docker -t onboarding-orchestrator .
mkdir -p data
podman run --rm -p 8000:8000 --env-file .env -v ./data:/data:Z \
  --userns=keep-id:uid=10001,gid=10001 onboarding-orchestrator
```

Imagen multi-stage con `uv`, usuario no-root (uid 10001), checkpoints en el
volumen `/data/checkpoints.sqlite`.

## Siguientes pasos hacia Azure

- **Imagen**: publicar en Azure Container Registry y desplegar en Azure Container Apps.
- **Secretos**: `OPENROUTER_API_KEY` desde Key Vault / secretos de Container Apps.
- **Checkpointer**: agregar el backend `cosmos` en `persistence/checkpointer.py`
  (un `BaseCheckpointSaver` sobre CosmosDB). El grafo y el endpoint no cambian.
- **Tools reales**: reemplazar el cuerpo de cada `@tool` por la llamada HTTP al servicio.

## Estructura

```
config.py            Settings (ONBOARDING_*)
contracts.py         Request/Response del endpoint
service.py           ejecuta el grafo: thread_id, idempotencia, reanudación, errores
api/                 create_app (lifespan crea el agente), ruta, mapeo de errores
graph/               estado, builder, ruteo, RetryPolicy, nodos
llm/                 tiers, OpenRouter, router, clasificación de errores, salida estructurada
schemas/             respuestas esperadas de tools + clase Pydantic del LLM
tools/               @tool verify_identity, check_risk_lists, prepare_documentation, escalate_to_human
persistence/         checkpointer (sqlite | memory; cosmos a futuro)
prompts/             prompt del redactor
tests/               flujo, reintentos, escalamiento de LLM, checkpointer, errores
```
