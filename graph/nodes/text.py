"""Normalización de texto para comparar nombres sin falsos negativos por tildes,
mayúsculas o espacios ("José  Pérez" == "jose perez")."""

from __future__ import annotations

import unicodedata


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(without_accents.casefold().split())


def first_name(full_name: str) -> str:
    parts = full_name.split()
    return parts[0].capitalize() if parts else full_name
