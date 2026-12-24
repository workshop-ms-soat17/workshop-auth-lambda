import base64
import json
import logging

import jwt
import pymysql
import pytest

from auth import handler as handler_module
from auth.handler import CustomerAuthService
from conftest import ACTIVE_CPF, ACTIVE_ID, INACTIVE_CPF, NOW, SECRET, UNKNOWN_CPF, FakeRepository, masked


def service(repository) -> CustomerAuthService:
    return CustomerAuthService(repository, SECRET, 900, clock=lambda: NOW)


def event_with(body) -> dict:
    return {"body": body if isinstance(body, str) else json.dumps(body), "isBase64Encoded": False}


def body_of(response) -> dict:
    return json.loads(response["body"])


def test_active_customer_receives_a_customer_token(repository):
    response = service(repository).handle(event_with({"cpf": masked(ACTIVE_CPF)}), "req-1")

    assert response["statusCode"] == 200
    assert response["headers"] == {"Content-Type": "application/json", "Cache-Control": "no-store"}
    body = body_of(response)
    assert body["role"] == "CUSTOMER"
    assert body["expiresAt"] == "2026-01-15T12:15:00Z"
    claims = jwt.decode(body["token"], SECRET, algorithms=["HS256"], options={"verify_exp": False})
    assert claims["sub"] == str(ACTIVE_ID)
    assert repository.queries == [ACTIVE_CPF]  # normalized: digits only, like the stored document


@pytest.mark.parametrize(
    "event",
    [
        event_with({"cpf": "123.456.789-00"}),
        event_with({"cpf": "11.222.333/0001-81"}),
        event_with({"cpf": 12345678909}),
        event_with({"document": ACTIVE_CPF}),
        event_with({}),
        event_with("not json"),
        event_with("[1, 2]"),
        {"body": None},
        {},
    ],
)
def test_invalid_input_is_rejected_without_querying_the_database(repository, event):
    response = service(repository).handle(event, "req-2")

    assert response["statusCode"] == 400
    assert body_of(response) == {"code": "INVALID_CPF", "message": "Informe um CPF válido."}
    assert repository.queries == []


def test_base64_encoded_body_is_decoded(repository):
    encoded = base64.b64encode(json.dumps({"cpf": ACTIVE_CPF}).encode()).decode()

    response = service(repository).handle({"body": encoded, "isBase64Encoded": True}, "req-3")

    assert response["statusCode"] == 200


def test_unknown_and_inactive_customers_get_identical_answers(repository):
    unknown = service(repository).handle(event_with({"cpf": UNKNOWN_CPF}), "req-4")
    inactive = service(repository).handle(event_with({"cpf": INACTIVE_CPF}), "req-5")

    assert unknown == inactive
    assert unknown["statusCode"] == 401
    assert body_of(unknown) == {
        "code": "CUSTOMER_AUTHENTICATION_FAILED",
        "message": "Não foi possível autenticar o cliente.",
    }
    # Both cases query the database, so the response time does not separate them either.
    assert repository.queries == [UNKNOWN_CPF, INACTIVE_CPF]


def test_database_failure_is_503_without_details():
    failing = FakeRepository(failure=RuntimeError("Can't connect to MySQL server on 'internal-host'"))

    response = service(failing).handle(event_with({"cpf": ACTIVE_CPF}), "req-6")

    assert response["statusCode"] == 503
    assert body_of(response) == {
        "code": "AUTHENTICATION_UNAVAILABLE",
        "message": "Autenticação indisponível. Tente novamente.",
    }


def test_logs_correlate_gateway_and_lambda_without_the_cpf_or_token(repository, caplog, monkeypatch):
    caplog.set_level(logging.INFO, logger="auth")
    trace_id = "1-12345678-1234567890abcdef12345678"
    monkeypatch.setenv("_X_AMZN_TRACE_ID", f"Root={trace_id};Parent=1234567890abcdef;Sampled=1")
    event = event_with({"cpf": ACTIVE_CPF})
    event["requestContext"] = {"requestId": "J9aFdjXoIAMEP1w="}
    event["headers"] = {"X-Request-Id": "forged-header"}

    response = service(repository).handle(event, "req-7")
    service(repository).handle(event_with({"cpf": UNKNOWN_CPF}), "req-8")

    token = body_of(response)["token"]
    entries = [json.loads(record.getMessage()) for record in caplog.records]
    assert [entry["outcome"] for entry in entries] == ["success", "not_authenticated"]
    assert entries[0] == {
        "event": "customer_auth",
        "outcome": "success",
        "requestId": "req-7",
        "gatewayRequestId": "J9aFdjXoIAMEP1w=",
        "traceId": trace_id,
    }
    assert ACTIVE_CPF not in caplog.text and UNKNOWN_CPF not in caplog.text
    assert token not in caplog.text
    assert "forged-header" not in caplog.text
    assert "cpfSuffix" not in caplog.text
    assert "gatewayRequestId" not in entries[1]


def test_unavailable_log_uses_safe_error_code_without_exception_details(caplog, monkeypatch):
    monkeypatch.delenv("_X_AMZN_TRACE_ID", raising=False)
    failing = FakeRepository(failure=RuntimeError("sensitive database details"))
    event = event_with({"cpf": ACTIVE_CPF})
    event["requestContext"] = {"requestId": "J9aFdjXoIAMEP1w="}

    response = service(failing).handle(event, "req-10")

    assert response["statusCode"] == 503
    assert json.loads(caplog.records[-1].getMessage()) == {
        "event": "customer_auth",
        "outcome": "unavailable",
        "requestId": "req-10",
        "gatewayRequestId": "J9aFdjXoIAMEP1w=",
        "errorCode": "CUSTOMER_LOOKUP_FAILED",
        "errorType": "RuntimeError",
    }
    assert "sensitive database details" not in caplog.text


def test_unavailable_log_carries_the_mysql_error_number_but_not_its_message(caplog):
    failing = FakeRepository(failure=pymysql.err.OperationalError(1045, "sensitive database details"))

    service(failing).handle(event_with({"cpf": ACTIVE_CPF}), "req-11")

    entry = json.loads(caplog.records[-1].getMessage())
    assert (entry["errorType"], entry["errorNumber"]) == ("OperationalError", 1045)
    assert "sensitive database details" not in caplog.text


def test_entry_point_answers_503_when_configuration_cannot_be_loaded(monkeypatch):
    def broken_settings():
        raise RuntimeError("SSM parameters not found")

    monkeypatch.setattr(handler_module, "_service", None)
    monkeypatch.setattr(handler_module, "load_settings", broken_settings)

    response = handler_module.handler(event_with({"cpf": ACTIVE_CPF}), None)

    assert response["statusCode"] == 503


def test_entry_point_reuses_the_service_of_a_warm_environment(monkeypatch, repository):
    warm = service(repository)
    monkeypatch.setattr(handler_module, "_service", warm)

    class Context:
        aws_request_id = "req-9"

    response = handler_module.handler(event_with({"cpf": ACTIVE_CPF}), Context())

    assert response["statusCode"] == 200
    assert repository.queries == [ACTIVE_CPF]


def test_first_invocation_builds_the_service_from_the_loaded_settings(monkeypatch):
    from auth.config import Settings

    settings = Settings("db.internal", 3306, "workshop_hml", "customer_auth_reader", "generated-password", SECRET, 900)
    connections = []
    monkeypatch.setattr(handler_module, "_service", None)
    monkeypatch.setattr(handler_module, "load_settings", lambda: settings)
    monkeypatch.setattr(handler_module, "mysql_connector", lambda *args: connections.append(args) or (lambda: None))

    first = handler_module._default_service()

    assert handler_module._default_service() is first  # warm environment: built once
    assert connections == [("db.internal", 3306, "workshop_hml", "customer_auth_reader", "generated-password")]
