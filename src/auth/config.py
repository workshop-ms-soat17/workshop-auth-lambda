"""Settings from environment variables plus the two SSM SecureString parameters.

Secrets never become environment variables (they are visible in the Lambda console): the environment only names the
SSM parameters, and the values are read once per execution environment, at cold start.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    jwt_secret: str
    token_ttl_seconds: int


def load_settings(ssm_client=None, environ=None) -> Settings:
    environ = os.environ if environ is None else environ
    jwt_parameter = environ["JWT_SECRET_PARAMETER"]
    password_parameter = environ["DB_PASSWORD_PARAMETER"]
    if ssm_client is None:
        import boto3  # provided by the Lambda runtime; imported lazily so unit tests do not need AWS

        ssm_client = boto3.client("ssm")
    response = ssm_client.get_parameters(Names=[jwt_parameter, password_parameter], WithDecryption=True)
    values = {parameter["Name"]: parameter["Value"] for parameter in response["Parameters"]}
    missing = {jwt_parameter, password_parameter} - values.keys()
    if missing:
        # Names only: the message never carries a value.
        raise RuntimeError(f"SSM parameters not found: {sorted(missing)}")
    return Settings(
        db_host=environ["DB_HOST"],
        db_port=int(environ.get("DB_PORT", "3306")),
        db_name=environ["DB_NAME"],
        db_user=environ["DB_USER"],
        db_password=values[password_parameter],
        jwt_secret=values[jwt_parameter],
        token_ttl_seconds=int(environ.get("TOKEN_TTL_SECONDS", "900")),
    )
