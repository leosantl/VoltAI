from decimal import Decimal
from app.analytics.benchmarking import SiteBenchmarkInput, compare_comparable_sites


def _site(site_id, name, site_type, area_m2, consumption_kwh, occupancy_profile):
    return SiteBenchmarkInput(
        site_id=site_id, site_name=name, site_type=site_type, area_m2=area_m2,
        total_consumption_kwh=consumption_kwh, occupancy_profile=occupancy_profile,
    )


def test_two_retail_sites_with_occupancy_profiles_are_ranked_together():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Loja B", "retail", Decimal("200"), Decimal("1500"), {"occupants": 20}),
    ]
    result = compare_comparable_sites(sites)
    assert len(result.groups) == 1
    group = result.groups[0]
    assert group.site_type == "retail"
    assert [r.site_id for r in group.ranked] == ["1", "2"]  # 10 kWh/m2 < 7.5 kWh/m2... ranked ascending by kwh_per_m2
    assert result.excluded == []


def test_a_retail_site_and_a_hospital_are_never_compared_to_each_other():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Hospital B", "hospital", Decimal("500"), Decimal("9000"), {"occupants": 200}),
    ]
    result = compare_comparable_sites(sites)
    assert {g.site_type for g in result.groups} == {"retail", "hospital"}
    for g in result.groups:
        assert len(g.ranked) == 1


def test_a_site_with_no_occupancy_profile_is_excluded_not_silently_compared():
    sites = [
        _site("1", "Loja A", "retail", Decimal("100"), Decimal("1000"), {"occupants": 10}),
        _site("2", "Loja C", "retail", Decimal("150"), Decimal("1200"), None),
    ]
    result = compare_comparable_sites(sites)
    assert len(result.excluded) == 1
    assert result.excluded[0].site_id == "2"
    assert "occupancy_profile" in result.excluded[0].reason
    assert len(result.groups) == 1
    assert len(result.groups[0].ranked) == 1


def test_a_lone_site_in_its_type_still_forms_its_own_single_member_group():
    sites = [_site("1", "Fábrica Única", "industrial", Decimal("1000"), Decimal("50000"),
                    {"shifts": 2})]
    result = compare_comparable_sites(sites)
    assert len(result.groups) == 1
    assert len(result.groups[0].ranked) == 1
