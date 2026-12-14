import datetime
import pytest
from pydantic import ValidationError


def test_effective_to_must_not_precede_effective_from():
    from app.api.routes_tariffs import TariffWriteRequest
    import uuid
    with pytest.raises(ValidationError):
        TariffWriteRequest(
            utility_account_id=uuid.uuid4(),
            effective_from=datetime.date(2026, 2, 1),
            effective_to=datetime.date(2026, 1, 1),
        )


def test_effective_to_none_is_allowed():
    from app.api.routes_tariffs import TariffWriteRequest
    import uuid
    req = TariffWriteRequest(
        utility_account_id=uuid.uuid4(), effective_from=datetime.date(2026, 1, 1),
    )
    assert req.effective_to is None
