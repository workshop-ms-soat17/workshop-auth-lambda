import pytest

from auth.config import load_settings

ENVIRONMENT = {
    "DB_HOST": "db.internal",
    "DB_PORT": "3306",
    "DB_NAME": "workshop_hml",
    "DB_USER": "customer_auth_reader",
    "JWT_SECRET_PARAMETER": "/workshop/hml/customer-auth/jwt-secret",
    "DB_PASSWORD_PARAMETER": "/workshop/hml/customer-auth/db-reader-password",
}


class FakeSsm:
    def __init__(self, values):
        self.values = values
        self.calls = []

    def get_parameters(self, Names, WithDecryption):  # noqa: N803 - boto3 argument names
        self.calls.append((Names, WithDecryption))
        return {"Parameters": [{"Name": name, "Value": self.values[name]} for name in Names if name in self.values]}


def test_reads_both_secrets_from_ssm_with_decryption():
    ssm = FakeSsm(
        {
            "/workshop/hml/customer-auth/jwt-secret": "generated-jwt-secret",
            "/workshop/hml/customer-auth/db-reader-password": "generated-password",
        }
    )

    settings = load_settings(ssm_client=ssm, environ=ENVIRONMENT)

    assert ssm.calls == [
        (["/workshop/hml/customer-auth/jwt-secret", "/workshop/hml/customer-auth/db-reader-password"], True)
    ]
    assert settings.jwt_secret == "generated-jwt-secret"
    assert settings.db_password == "generated-password"
    assert settings.db_port == 3306
    assert settings.token_ttl_seconds == 900


def test_missing_parameter_fails_with_its_name_but_no_value():
    ssm = FakeSsm({"/workshop/hml/customer-auth/jwt-secret": "generated-jwt-secret"})

    with pytest.raises(RuntimeError) as failure:
        load_settings(ssm_client=ssm, environ=ENVIRONMENT)

    assert "db-reader-password" in str(failure.value)
    assert "generated-jwt-secret" not in str(failure.value)
