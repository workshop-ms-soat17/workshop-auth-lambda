"""Read-only lookup in customer_auth_view (RFC-004 option 3B).

The database user has SELECT on this view only: id, document and active. The CPF reaches the query as a parameter,
never concatenated into the SQL.
"""

import ssl
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import pymysql

QUERY = "SELECT id, active FROM customer_auth_view WHERE document = %s"


@dataclass(frozen=True)
class CustomerRecord:
    customer_id: UUID
    active: bool


class CustomerRepository(Protocol):
    def find_by_document(self, document: str) -> CustomerRecord | None: ...


def to_customer_record(row: tuple[Any, Any]) -> CustomerRecord:
    """Hibernate stores the UUID as BINARY(16), most significant bits first: the standard byte order."""
    raw_id, active = row
    return CustomerRecord(customer_id=UUID(bytes=bytes(raw_id)), active=bool(active))


class MySqlCustomerRepository:
    """Keeps one connection per warm execution environment and reconnects when MySQL closed it."""

    def __init__(self, connect: Callable[[], Any]):
        self._connect = connect
        self._connection = None

    def find_by_document(self, document: str) -> CustomerRecord | None:
        connection = self._open()
        with connection.cursor() as cursor:
            cursor.execute(QUERY, (document,))
            row = cursor.fetchone()
        return None if row is None else to_customer_record(row)

    def _open(self):
        if self._connection is None:
            self._connection = self._connect()
        else:
            self._connection.ping(reconnect=True)
        return self._connection


def mysql_connector(host: str, port: int, database: str, user: str, password: str) -> Callable[[], Any]:
    def connect():
        # TLS is required, like sslMode=REQUIRED in the application; the certificate is not verified, which is
        # accepted inside the private VPC (same trade-off recorded in workshop-infra-db). Passing an SSLContext makes
        # PyMySQL refuse a server without TLS instead of silently falling back to plain text.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            connect_timeout=5,
            read_timeout=5,
            autocommit=True,
            ssl=context,
        )

    return connect
