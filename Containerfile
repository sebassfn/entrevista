# Orquestador de onboarding — imagen para pruebas locales (podman/docker) y,
# más adelante, Azure Container Apps (vía ACR).
#
#   podman build --format docker -t onboarding-orchestrator .
#   podman run --rm -p 8000:8000 --env-file .env -v ./data:/data:Z \
#       --userns=keep-id:uid=10001,gid=10001 onboarding-orchestrator
#
# `--format docker` para que podman conserve el HEALTHCHECK (el formato OCI lo ignora).
# `--userns=keep-id` (podman rootless) para que el usuario 10001 pueda escribir en ./data.

# -- builder: resuelve dependencias con uv desde el lockfile ---------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# -- runtime: sólo el venv y el código; usuario no-root ---------------------------
FROM python:3.12-slim-bookworm

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ONBOARDING_CHECKPOINT_BACKEND=sqlite \
    ONBOARDING_CHECKPOINT_SQLITE_PATH=/data/checkpoints.sqlite

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home app \
    && mkdir -p /data && chown app:app /data

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY config.py contracts.py service.py ./
COPY api ./api
COPY graph ./graph
COPY llm ./llm
COPY persistence ./persistence
COPY prompts ./prompts
COPY schemas ./schemas
COPY tools ./tools

USER app
EXPOSE 8000
VOLUME ["/data"]

# Sin endpoint /health (el servicio expone un único endpoint): chequeo TCP.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"

CMD ["uvicorn", "api.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
