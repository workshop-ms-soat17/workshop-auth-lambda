"""POST /auth/customer: CPF in, CUSTOMER token out (customer-cpf-authentication).

Responses follow the technical-spec: 200 token, 400 INVALID_CPF (no database query), 401
CUSTOMER_AUTHENTICATION_FAILED (identical for unknown and inactive customers), 503 AUTHENTICATION_UNAVAILABLE.
"""

import base64
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from auth.config import Settings, load_settings
from auth.cpf import normalize_cpf
from auth.repository import CustomerRepository, MySqlCustomerRepository, mysql_connector
from auth.token import ROLE, issue_customer_token

LOGGER = logging.getLogger("auth")
LOGGER.setLevel(logging.INFO)

INVALID_CPF = (400, "INVALID_CPF", "Informe um CPF válido.")
NOT_AUTHENTICATED = (401, "CUSTOMER_AUTHENTICATION_FAILED", "Não foi possível autenticar o cliente.")
UNAVAILABLE = (503, "AUTHENTICATION_UNAVAILABLE", "Autenticação indisponível. Tente novamente.")


class CustomerAuthService:
    def __init__(
        self,
        repository: CustomerRepository,
        jwt_secret: str,
        token_ttl_seconds: int,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._repository = repository
        self._jwt_secret = jwt_secret
        self._token_ttl_seconds = token_ttl_seconds
        self._clock = clock

    def handle(self, event: dict, request_id: str) -> dict:
        cpf = normalize_cpf(_read_body(event).get("cpf"))
        if cpf is None:
            _log("invalid_cpf", None, request_id)
            return _error(INVALID_CPF)
        try:
            customer = self._repository.find_by_document(cpf)
        except Exception:  # noqa: BLE001 - any database failure is the same 503 to the caller
            LOGGER.exception("Customer lookup failed (requestId=%s)", request_id)
            _log("unavailable", cpf, request_id)
            return _error(UNAVAILABLE)
        # Unknown and inactive end in the same response, so the API never reveals which CPFs are registered.
        if customer is None or not customer.active:
            _log("not_authenticated", cpf, request_id)
            return _error(NOT_AUTHENTICATED)
        issued = issue_customer_token(customer.customer_id, self._jwt_secret, self._token_ttl_seconds, self._clock())
        _log("success", cpf, request_id)
        return _response(
            200,
            {
                "token": issued.token,
                "role": ROLE,
                "expiresAt": issued.expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )


def _read_body(event: dict) -> dict:
    body = event.get("body") if isinstance(event, dict) else None
    if not body:
        return {}
    try:
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode("utf-8")
        parsed = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _log(outcome: str, cpf: str | None, request_id: str) -> None:
    # Two last digits at most: enough to correlate a support call, useless to enumerate customers.
    LOGGER.info(
        json.dumps(
            {
                "event": "customer_auth",
                "outcome": outcome,
                "cpfSuffix": cpf[-2:] if cpf else None,
                "requestId": request_id,
            }
        )
    )


def _error(error: tuple[int, str, str]) -> dict:
    status, code, message = error
    return _response(status, {"code": code, "message": message})


def _response(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        # no-store: a token or an authentication answer must never be cached by a proxy or the browser.
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body, ensure_ascii=False),
    }


_service: CustomerAuthService | None = None


def _default_service() -> CustomerAuthService:
    """Built at the first invocation of an execution environment and reused while it stays warm."""
    global _service
    if _service is None:
        settings: Settings = load_settings()
        repository = MySqlCustomerRepository(
            mysql_connector(
                settings.db_host, settings.db_port, settings.db_name, settings.db_user, settings.db_password
            )
        )
        _service = CustomerAuthService(repository, settings.jwt_secret, settings.token_ttl_seconds)
    return _service


def handler(event, context):
    request_id = getattr(context, "aws_request_id", "-")
    try:
        service = _default_service()
    except Exception:  # noqa: BLE001 - SSM or configuration failure: same 503, details only in the log
        LOGGER.exception("Configuration failed (requestId=%s)", request_id)
        return _error(UNAVAILABLE)
    return service.handle(event, request_id)
