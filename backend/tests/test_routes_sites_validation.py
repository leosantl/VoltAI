import pytest
from pydantic import ValidationError


def test_area_m2_must_be_positive():
    from app.api.routes_sites import SiteWriteRequest
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=0)
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=-10)


def test_authorized_demand_kw_must_be_positive_when_present():
    from app.api.routes_sites import SiteWriteRequest
    with pytest.raises(ValidationError):
        SiteWriteRequest(name="Bad", area_m2=100, authorized_demand_kw=0)
    # None (not informed) is allowed
    req = SiteWriteRequest(name="Good", area_m2=100, authorized_demand_kw=None)
    assert req.authorized_demand_kw is None
