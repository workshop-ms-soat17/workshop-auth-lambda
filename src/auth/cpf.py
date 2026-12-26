"""CPF normalization and check digits, mirroring TaxId in the application (no I/O).

The application stores the document with digits only and accepts exactly two input forms, "12345678909" and
"123.456.789-09". Accepting anything else here would let a customer type a CPF that the registration never stores.
"""

import re

# re.ASCII: without it \d also matches other scripts' digits (full-width "１"), which TaxId in Java rejects.
_FORMAT = re.compile(r"\d{11}|\d{3}\.\d{3}\.\d{3}-\d{2}", re.ASCII)
_FIRST_DIGIT_WEIGHTS = (10, 9, 8, 7, 6, 5, 4, 3, 2)
_SECOND_DIGIT_WEIGHTS = (11, 10, 9, 8, 7, 6, 5, 4, 3, 2)


def normalize_cpf(raw: object) -> str | None:
    """Return the 11 digits of a valid CPF, or None for anything else (including a CNPJ)."""
    if not isinstance(raw, str):
        return None
    candidate = raw.strip()
    if not _FORMAT.fullmatch(candidate):
        return None
    digits = candidate.replace(".", "").replace("-", "")
    if len(set(digits)) == 1:
        return None
    if int(digits[9]) != _check_digit(digits, _FIRST_DIGIT_WEIGHTS):
        return None
    if int(digits[10]) != _check_digit(digits, _SECOND_DIGIT_WEIGHTS):
        return None
    return digits


def _check_digit(digits: str, weights: tuple[int, ...]) -> int:
    remainder = sum(int(digit) * weight for digit, weight in zip(digits[: len(weights)], weights, strict=True)) % 11
    return 0 if remainder < 2 else 11 - remainder
