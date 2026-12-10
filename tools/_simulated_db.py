"""Base de datos simulada del catálogo de documentos por producto.

Es una base SQLite en memoria con el mismo esquema que tendría la tabla real, así
que la tool hace una consulta SQL de verdad: para conectar la base real sólo se
cambia `connect()` (driver y cadena de conexión); la consulta y la validación de
la tool no cambian.

Esquema:

    productos (codigo PK, nombre)
    documentos_requeridos (id PK, producto -> productos.codigo, orden,
                           nombre, descripcion, obligatorio)

Productos cargados: `cuenta_ahorros` y `cuenta_corriente`. Cualquier otro
producto no tiene filas y la consulta devuelve una lista vacía.
"""

from __future__ import annotations

import sqlite3
import threading
from collections import Counter

_SCHEMA = """
CREATE TABLE productos (
    codigo TEXT PRIMARY KEY,
    nombre TEXT NOT NULL
);

CREATE TABLE documentos_requeridos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    producto    TEXT    NOT NULL REFERENCES productos (codigo),
    orden       INTEGER NOT NULL,
    nombre      TEXT    NOT NULL,
    descripcion TEXT    NOT NULL DEFAULT '',
    obligatorio INTEGER NOT NULL CHECK (obligatorio IN (0, 1)),
    UNIQUE (producto, orden)
);
"""

_PRODUCTOS = [
    ("cuenta_ahorros", "Cuenta de ahorros"),
    ("cuenta_corriente", "Cuenta corriente"),
]

_DOCUMENTOS = [
    # producto, orden, nombre, descripcion, obligatorio
    ("cuenta_ahorros", 1, "Cédula de identidad", "Original vigente, ambos lados.", 1),
    ("cuenta_ahorros", 2, "Planilla de servicio básico", "De los últimos 3 meses.", 1),
    ("cuenta_ahorros", 3, "Depósito inicial", "Mínimo USD 20.", 0),
    ("cuenta_corriente", 1, "Cédula de identidad", "Original vigente, ambos lados.", 1),
    ("cuenta_corriente", 2, "Planilla de servicio básico", "De los últimos 3 meses.", 1),
    ("cuenta_corriente", 3, "Certificado de ingresos", "Rol de pagos o declaración de impuestos.", 1),
    ("cuenta_corriente", 4, "Referencia bancaria", "De otra institución financiera.", 1),
    ("cuenta_corriente", 5, "Depósito inicial", "Mínimo USD 200.", 1),
]

_QUERY_DOCUMENTOS = """
SELECT d.nombre, d.descripcion, d.obligatorio
FROM documentos_requeridos AS d
JOIN productos AS p ON p.codigo = d.producto
WHERE p.codigo = ?
ORDER BY d.orden
"""

CALLS: Counter[str] = Counter()
"""Consultas recibidas por producto. Las pruebas lo leen para verificar llamadas."""

_lock = threading.Lock()
_connection: sqlite3.Connection | None = None


def connect() -> sqlite3.Connection:
    """Crea la base en memoria y carga el catálogo."""
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript(_SCHEMA)
    connection.executemany("INSERT INTO productos (codigo, nombre) VALUES (?, ?)", _PRODUCTOS)
    connection.executemany(
        "INSERT INTO documentos_requeridos (producto, orden, nombre, descripcion, obligatorio) VALUES (?, ?, ?, ?, ?)",
        _DOCUMENTOS,
    )
    connection.commit()
    return connection


def reset() -> None:
    CALLS.clear()


def fetch_required_documents(product: str) -> list[dict]:
    """Filas de `documentos_requeridos` del producto, en orden. Bloqueante: llamar desde un hilo."""
    global _connection
    with _lock:
        if _connection is None:
            _connection = connect()
        CALLS[product] += 1
        rows = _connection.execute(_QUERY_DOCUMENTOS, (product,)).fetchall()
    return [dict(row) for row in rows]
