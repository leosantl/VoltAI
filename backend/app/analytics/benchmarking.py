from dataclasses import dataclass
from decimal import Decimal


@dataclass
class SiteBenchmarkInput:
    site_id: str
    site_name: str
    site_type: str
    area_m2: Decimal
    total_consumption_kwh: Decimal
    occupancy_profile: dict | None


@dataclass
class RankedBenchmarkSite:
    rank: int
    site_id: str
    site_name: str
    kwh_per_m2: Decimal


@dataclass
class BenchmarkGroup:
    site_type: str
    ranked: list[RankedBenchmarkSite]


@dataclass
class ExcludedSite:
    site_id: str
    site_name: str
    reason: str


@dataclass
class BenchmarkResult:
    groups: list[BenchmarkGroup]
    excluded: list[ExcludedSite]


def compare_comparable_sites(sites: list[SiteBenchmarkInput]) -> BenchmarkResult:
    """M7-3: compares units only within the same `site_type`, AND only when both have a
    non-empty `occupancy_profile` -- ADR-0026's own, deliberately narrow comparability rule.
    No cross-type normalization is attempted; a site missing either precondition is reported in
    `excluded`, never silently folded into a group anyway."""
    excluded: list[ExcludedSite] = []
    comparable: list[SiteBenchmarkInput] = []
    for site in sites:
        if not site.occupancy_profile:
            excluded.append(ExcludedSite(
                site_id=site.site_id, site_name=site.site_name,
                reason="no occupancy_profile recorded -- cannot confirm a compatible profile"))
            continue
        comparable.append(site)

    groups_by_type: dict[str, list[SiteBenchmarkInput]] = {}
    for site in comparable:
        groups_by_type.setdefault(site.site_type, []).append(site)

    groups: list[BenchmarkGroup] = []
    for site_type, members in sorted(groups_by_type.items()):
        # Ranked with the highest kWh/m2 (the least efficient, highest-priority-to-review site)
        # first -- a benchmarking report surfaces the biggest improvement opportunity at rank 1,
        # not the best performer.
        scored = sorted(
            ((m, m.total_consumption_kwh / m.area_m2) for m in members),
            key=lambda pair: (-pair[1], pair[0].site_name),
        )
        ranked = [
            RankedBenchmarkSite(rank=i + 1, site_id=m.site_id, site_name=m.site_name,
                                 kwh_per_m2=kwh_per_m2)
            for i, (m, kwh_per_m2) in enumerate(scored)
        ]
        groups.append(BenchmarkGroup(site_type=site_type, ranked=ranked))

    return BenchmarkResult(groups=groups, excluded=excluded)
