"""Muestra los checkpoints guardados en el SQLite del orquestador.

Los checkpoints están serializados (msgpack) en la tabla `checkpoints`, así que
`sqlite3` sólo muestra bytes. Este script los lee con el mismo grafo
(`graph.aget_state` / `aget_state_history`), sin ejecutar ningún nodo ni llamar
al LLM.

    uv run python -m scripts.show_checkpoint --list
    uv run python -m scripts.show_checkpoint --key caso-ideal-001        # Idempotency-Key
    uv run python -m scripts.show_checkpoint 3f2c...-uuid                # case_id (sin key)
    uv run python -m scripts.show_checkpoint --key caso-ideal-001 --history

`thread_id` = `idem:<Idempotency-Key>` si el request trajo ese header; si no, el `case_id`.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
from pathlib import Path
from typing import Any

from config import Settings
from graph.builder import build_graph
from llm.router import LLMRouter
from persistence.checkpointer import open_checkpointer


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def list_threads(db: Path) -> None:
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            "SELECT thread_id, COUNT(*) FROM checkpoints GROUP BY thread_id ORDER BY MAX(rowid) DESC"
        ).fetchall()
    if not rows:
        print("No hay checkpoints.")
        return
    print(f"{'thread_id':45} checkpoints")
    for thread_id, count in rows:
        print(f"{thread_id:45} {count}")


async def show_thread(db: Path, thread_id: str, history: bool) -> None:
    # Proveedor `fake`: sólo se necesita el grafo para leer, no un LLM.
    settings = Settings(llm_provider="fake", checkpoint_backend="sqlite", checkpoint_sqlite_path=str(db))
    async with open_checkpointer(settings) as checkpointer:
        graph = build_graph(settings, LLMRouter(settings), checkpointer)
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = await graph.aget_state(config)
        if not snapshot.values:
            print(f"No hay checkpoints para thread_id={thread_id!r}. Usa --list para ver los existentes.")
            return

        values = snapshot.values
        print(f"thread_id : {thread_id}")
        print(f"case_id   : {values.get('case_id')}")
        print(f"terminado : {not snapshot.next}  (pendiente: {list(snapshot.next) or '-'})")
        print(f"guardado  : {snapshot.created_at}")
        print("\n=== Estado final ===")
        print(_dump(values))

        if history:
            snapshots = [s async for s in graph.aget_state_history(config)]
            snapshots.reverse()  # del más antiguo al más reciente
            print(f"\n=== Historial ({len(snapshots)} checkpoints) ===")
            previous: dict[str, Any] = {}
            for snap in snapshots:
                step = snap.metadata.get("step")
                source = snap.metadata.get("source")
                changed = sorted(k for k, v in snap.values.items() if previous.get(k) != v)
                nxt = ", ".join(snap.next) or "FIN"
                print(f"paso {step:>2} [{source:5}] {snap.created_at}  cambió: {changed or '-'}  -> siguiente: {nxt}")
                previous = snap.values


def main() -> None:
    parser = argparse.ArgumentParser(description="Ver checkpoints del orquestador (SQLite).")
    parser.add_argument("thread_id", nargs="?", help="case_id (requests sin Idempotency-Key) o thread_id completo")
    parser.add_argument("--key", help="Idempotency-Key del request (se busca como idem:<key>)")
    parser.add_argument("--list", action="store_true", help="lista los thread_id guardados")
    parser.add_argument("--history", action="store_true", help="muestra el historial paso a paso")
    parser.add_argument("--db", default=None, help="ruta del SQLite (default: ONBOARDING_CHECKPOINT_SQLITE_PATH)")
    args = parser.parse_args()

    db = Path(args.db or Settings().checkpoint_sqlite_path)
    if not db.exists():
        parser.error(f"No existe {db}")

    if args.list:
        list_threads(db)
        return
    thread_id = f"idem:{args.key}" if args.key else args.thread_id
    if not thread_id:
        parser.error("indica un case_id, --key o --list")
    asyncio.run(show_thread(db, thread_id, args.history))


if __name__ == "__main__":
    main()
