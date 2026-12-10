"""Checkpointer de LangGraph: snapshot del estado después de cada nodo.

- `sqlite`: archivo local (en el contenedor, `/data/checkpoints.sqlite` sobre un
  volumen). Es el backend de pruebas locales.
- `memory`: para tests.

Para pasar a Azure CosmosDB se agrega aquí otra rama que devuelva un
`BaseCheckpointSaver` sobre CosmosDB (un saver propio o un paquete que lo
implemente) y se habilita `cosmos` en `Settings.checkpoint_backend`. El grafo y
el endpoint no cambian: sólo reciben un `BaseCheckpointSaver`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from config import Settings


@asynccontextmanager
async def open_checkpointer(settings: Settings) -> AsyncIterator[BaseCheckpointSaver]:
    if settings.checkpoint_backend == "memory":
        yield InMemorySaver()
        return

    if settings.checkpoint_backend == "sqlite":
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        path = Path(settings.checkpoint_sqlite_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(path)) as saver:
            await saver.setup()
            yield saver
        return

    raise ValueError(f"checkpoint_backend={settings.checkpoint_backend!r} no soportado.")
