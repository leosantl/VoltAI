import pytest
from pydantic import ValidationError


def test_site_id_is_required():
    from app.api.routes_meters import MeterWriteRequest
    with pytest.raises(ValidationError):
        MeterWriteRequest(serial_number="SN-1")


def test_site_id_present_is_valid():
    import uuid
    from app.api.routes_meters import MeterWriteRequest
    req = MeterWriteRequest(site_id=uuid.uuid4(), serial_number="SN-1")
    assert req.serial_number == "SN-1"
