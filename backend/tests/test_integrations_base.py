from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.base import (
    Connector, ConnectorError, ConnectorHealth, NormalizedReading, CONNECTOR_ERROR_CODES,
)


def test_connector_is_an_abstract_base_class_and_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        Connector()


def test_normalized_reading_is_a_plain_dataclass_with_a_default_reading_type():
    r = NormalizedReading(external_ref="reg-1", ts=datetime.now(timezone.utc),
                           value=Decimal("10.000"), unit="kWh")
    assert r.reading_type == "interval"


def test_connector_health_defaults_to_no_error():
    h = ConnectorHealth(status="healthy")
    assert h.error_code is None
    assert h.message == ""


def test_connector_error_accepts_each_recognized_code():
    for code in CONNECTOR_ERROR_CODES:
        err = ConnectorError(code, "detalhe")
        assert err.code == code


def test_connector_error_rejects_an_unknown_code():
    with pytest.raises(ValueError):
        ConnectorError("bogus_code", "detalhe")


def test_connector_error_message_is_never_generic():
    err = ConnectorError("timeout", "sem resposta em 5s")
    assert "timeout" in str(err)
    assert "sem resposta em 5s" in str(err)
