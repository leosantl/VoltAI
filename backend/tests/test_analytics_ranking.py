from decimal import Decimal


def test_rank_sites_by_cost_orders_descending_by_total_cost():
    from app.analytics.ranking import SiteMetric, rank_sites_by_cost

    metrics = [
        SiteMetric(site_id="s1", site_name="Loja A", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("500.000")),
        SiteMetric(site_id="s2", site_name="Loja B", total_cost_amount=Decimal("3000.00"),
                   total_consumption_kwh=Decimal("1000.000")),
    ]
    ranked = rank_sites_by_cost(metrics)

    assert [r.site_id for r in ranked] == ["s2", "s1"]
    assert [r.rank for r in ranked] == [1, 2]
    assert ranked[0].cost_per_kwh == Decimal("3.0000")


def test_rank_sites_by_cost_breaks_ties_by_site_name_ascending():
    from app.analytics.ranking import SiteMetric, rank_sites_by_cost

    metrics = [
        SiteMetric(site_id="s2", site_name="Zeta", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("100.000")),
        SiteMetric(site_id="s1", site_name="Alfa", total_cost_amount=Decimal("1000.00"),
                   total_consumption_kwh=Decimal("100.000")),
    ]
    ranked = rank_sites_by_cost(metrics)
    assert [r.site_id for r in ranked] == ["s1", "s2"]
