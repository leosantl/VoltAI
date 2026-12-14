from dataclasses import dataclass
from decimal import Decimal
from app.analytics.kpi import cost_per_kwh


@dataclass
class SiteMetric:
    site_id: str
    site_name: str
    total_cost_amount: Decimal
    total_consumption_kwh: Decimal


@dataclass
class RankedSite:
    rank: int
    site_id: str
    site_name: str
    total_cost_amount: Decimal
    total_consumption_kwh: Decimal
    cost_per_kwh: Decimal | None


def rank_sites_by_cost(metrics: list[SiteMetric]) -> list[RankedSite]:
    """M7-1's "ranking de unidades por custo" — descending by total_cost_amount; ties broken by
    site_name ascending for a stable, reproducible order (never an arbitrary DB row order, which
    would make the ranking non-deterministic across requests)."""
    ordered = sorted(metrics, key=lambda m: (-m.total_cost_amount, m.site_name))
    return [
        RankedSite(
            rank=i + 1, site_id=m.site_id, site_name=m.site_name,
            total_cost_amount=m.total_cost_amount, total_consumption_kwh=m.total_consumption_kwh,
            cost_per_kwh=cost_per_kwh(m.total_cost_amount, m.total_consumption_kwh),
        )
        for i, m in enumerate(ordered)
    ]
