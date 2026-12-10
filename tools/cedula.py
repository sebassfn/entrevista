"""Validación de cédulas ecuatorianas (persona natural) con el algoritmo módulo 10.

Reglas:

1. Exactamente 10 dígitos.
2. Los dos primeros son el código de provincia: 01-24, o 30 para ecuatorianos
   registrados en el exterior.
3. El tercer dígito es menor a 6 (persona natural; 6 y 9 son RUC de entidades).
4. Dígito verificador (el décimo): los nueve primeros se multiplican
   alternadamente por 2 y 1 (coeficientes 2,1,2,1,2,1,2,1,2); si un producto es
   mayor a 9 se le resta 9; se suman, y el verificador es
   `(10 - suma % 10) % 10`.

Ejemplo: 1712345675 -> 2+7+2+2+6+4+1+6+5 = 35 -> (10 - 5) % 10 = 5. Válida.
"""

from __future__ import annotations

from pydantic import BaseModel

_COEFFICIENTS = (2, 1, 2, 1, 2, 1, 2, 1, 2)
_ABROAD_PROVINCE = 30
_MAX_PROVINCE = 24
_MAX_THIRD_DIGIT = 5


class CedulaValidation(BaseModel):
    valid: bool
    reason: str | None = None
    """Por qué no es válida. `None` cuando lo es."""


def check_digit(first_nine: str) -> int:
    total = 0
    for digit, coefficient in zip(first_nine, _COEFFICIENTS, strict=True):
        product = int(digit) * coefficient
        total += product - 9 if product > 9 else product
    return (10 - total % 10) % 10


def validate_cedula(document_id: str) -> CedulaValidation:
    if len(document_id) != 10 or not document_id.isascii() or not document_id.isdigit():
        return CedulaValidation(valid=False, reason="format: se esperan exactamente 10 dígitos")

    province = int(document_id[:2])
    if not (1 <= province <= _MAX_PROVINCE or province == _ABROAD_PROVINCE):
        return CedulaValidation(valid=False, reason=f"province: código de provincia {province:02d} inexistente")

    if int(document_id[2]) > _MAX_THIRD_DIGIT:
        return CedulaValidation(valid=False, reason="third_digit: no corresponde a una persona natural")

    expected = check_digit(document_id[:9])
    if int(document_id[9]) != expected:
        return CedulaValidation(valid=False, reason=f"check_digit: se esperaba {expected}")

    return CedulaValidation(valid=True)
