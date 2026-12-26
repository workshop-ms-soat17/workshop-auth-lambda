from datetime import timedelta

import jwt

from auth.token import ISSUER, issue_customer_token
from conftest import ACTIVE_ID, NOW, SECRET


def test_token_follows_the_contract_table_of_the_technical_spec():
    issued = issue_customer_token(ACTIVE_ID, SECRET, 900, NOW)

    header = jwt.get_unverified_header(issued.token)
    claims = jwt.decode(issued.token, SECRET, algorithms=["HS256"], options={"verify_exp": False})

    assert header["alg"] == "HS256"
    assert header["kid"] == "workshop-customer-auth" == ISSUER
    assert claims == {
        "iss": "workshop-customer-auth",
        "sub": str(ACTIVE_ID),
        "role": "CUSTOMER",
        "iat": int(NOW.timestamp()),
        "exp": int(NOW.timestamp()) + 900,
    }
    assert issued.expires_at == NOW + timedelta(seconds=900)


def test_expiration_has_whole_seconds_even_when_the_clock_has_microseconds():
    issued = issue_customer_token(ACTIVE_ID, SECRET, 900, NOW.replace(microsecond=999_999))

    claims = jwt.decode(issued.token, SECRET, algorithms=["HS256"], options={"verify_exp": False})

    assert claims["exp"] - claims["iat"] == 900
    assert issued.expires_at.microsecond == 0


def test_token_does_not_verify_with_another_secret():
    issued = issue_customer_token(ACTIVE_ID, SECRET, 900, NOW)

    try:
        jwt.decode(issued.token, "another-secret-with-at-least-32-bytes-of-length", algorithms=["HS256"])
    except jwt.InvalidSignatureError:
        return
    raise AssertionError("a token signed with another secret must not verify")
