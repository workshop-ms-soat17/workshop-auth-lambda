"""CUSTOMER token issued by this function: the contract table of the technical-spec, in code.

The application verifies it with the key chosen by the "kid" header and accepts it only with iss =
workshop-customer-auth and role = CUSTOMER (customer-cpf-authentication, D4/D5).
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt

ISSUER = "workshop-customer-auth"
ROLE = "CUSTOMER"


@dataclass(frozen=True)
class IssuedToken:
    token: str
    expires_at: datetime


def issue_customer_token(customer_id: UUID, secret: str, ttl_seconds: int, now: datetime) -> IssuedToken:
    issued_at = now.astimezone(UTC).replace(microsecond=0)
    expires_at = issued_at + timedelta(seconds=ttl_seconds)
    payload = {
        "iss": ISSUER,
        "sub": str(customer_id),
        "role": ROLE,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, secret, algorithm="HS256", headers={"kid": ISSUER})
    return IssuedToken(token=token, expires_at=expires_at)
