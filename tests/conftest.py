from datetime import UTC, datetime
from uuid import UUID

import pytest

from auth.repository import CustomerRecord

SECRET = "test-only-customer-auth-secret-with-at-least-32-bytes"
# In the past on purpose: PyJWT refuses a token whose iat is still in the future.
NOW = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


def generated_cpf(first_nine: str) -> str:
    """Builds a valid CPF from nine digits with the official check-digit rule: test data, never a real person."""
    digits = first_nine
    for weights in (range(10, 1, -1), range(11, 1, -1)):
        remainder = sum(int(d) * w for d, w in zip(digits, weights, strict=False)) % 11
        digits += str(0 if remainder < 2 else 11 - remainder)
    return digits


def masked(cpf: str) -> str:
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


ACTIVE_CPF = generated_cpf("123456789")
INACTIVE_CPF = generated_cpf("987654321")
UNKNOWN_CPF = generated_cpf("314159265")
ACTIVE_ID = UUID("0f8fad5b-d9cb-469f-a165-70867728950e")
INACTIVE_ID = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


class FakeRepository:
    def __init__(self, records: dict[str, CustomerRecord] | None = None, failure: Exception | None = None):
        self.records = records or {}
        self.failure = failure
        self.queries: list[str] = []

    def find_by_document(self, document: str) -> CustomerRecord | None:
        self.queries.append(document)
        if self.failure:
            raise self.failure
        return self.records.get(document)


@pytest.fixture
def repository() -> FakeRepository:
    return FakeRepository(
        {
            ACTIVE_CPF: CustomerRecord(ACTIVE_ID, active=True),
            INACTIVE_CPF: CustomerRecord(INACTIVE_ID, active=False),
        }
    )
