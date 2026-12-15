import ssl
from uuid import UUID

from auth import repository as repository_module
from auth.repository import QUERY, CustomerRecord, MySqlCustomerRepository, mysql_connector, to_customer_record

# Bytes the application writes for this UUID (Hibernate BINARY(16): most significant bits first), the same order as
# ByteBuffer.putLong(msb).putLong(lsb) in CustomerAuthViewMigrationTest of the application.
KNOWN_ID = UUID("0f8fad5b-d9cb-469f-a165-70867728950e")
KNOWN_ID_BYTES = bytes.fromhex("0f8fad5bd9cb469fa16570867728950e")


def test_binary_id_is_read_in_the_byte_order_the_application_writes():
    assert to_customer_record((KNOWN_ID_BYTES, 1)) == CustomerRecord(KNOWN_ID, active=True)
    assert to_customer_record((bytearray(KNOWN_ID_BYTES), 0)) == CustomerRecord(KNOWN_ID, active=False)


class FakeCursor:
    def __init__(self, row):
        self.row = row
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params):
        self.executed.append((sql, params))

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row):
        self.cursor_instance = FakeCursor(row)
        self.pings = 0

    def cursor(self):
        return self.cursor_instance

    def ping(self, reconnect):
        assert reconnect is True
        self.pings += 1


def test_queries_the_view_with_the_document_as_a_parameter():
    connection = FakeConnection((KNOWN_ID_BYTES, 1))
    repository = MySqlCustomerRepository(lambda: connection)

    assert repository.find_by_document("12345678909") == CustomerRecord(KNOWN_ID, active=True)
    assert connection.cursor_instance.executed == [(QUERY, ("12345678909",))]
    assert "%s" in QUERY and "customer_auth_view" in QUERY


def test_returns_none_when_the_document_is_not_registered():
    repository = MySqlCustomerRepository(lambda: FakeConnection(None))

    assert repository.find_by_document("12345678909") is None


def test_connects_once_and_pings_a_warm_connection():
    connections = []

    def connect():
        connections.append(FakeConnection(None))
        return connections[-1]

    repository = MySqlCustomerRepository(connect)
    repository.find_by_document("12345678909")
    repository.find_by_document("12345678909")

    assert len(connections) == 1
    assert connections[0].pings == 1


def test_connector_requires_tls(monkeypatch):
    captured = {}
    monkeypatch.setattr(repository_module.pymysql, "connect", lambda **kwargs: captured.update(kwargs))

    mysql_connector("db.internal", 3306, "workshop_hml", "customer_auth_reader", "generated-password")()

    assert isinstance(captured["ssl"], ssl.SSLContext)
    assert captured["database"] == "workshop_hml"
    assert captured["user"] == "customer_auth_reader"
