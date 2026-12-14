from dataclasses import dataclass, field


@dataclass
class Inconsistency:
    rule: str
    message: str


@dataclass
class PreviousBillSummary:
    id: str
    reference_month: str
    total_amount: str
    total_consumption: str


@dataclass
class ComparisonResult:
    inconsistencies: list[Inconsistency] = field(default_factory=list)
    previous_bills: list[PreviousBillSummary] = field(default_factory=list)


def compare_bill(bill, line_items, effective_tariff, authorized_demand_kw, previous_bills) -> ComparisonResult:
    inconsistencies: list[Inconsistency] = []

    if effective_tariff is None:
        inconsistencies.append(Inconsistency(
            rule="no_effective_tariff",
            message=(
                f"Nenhuma tarifa vigente cadastrada para a conta na data de emissão "
                f"({bill.issue_date.isoformat()})."
            ),
        ))
    elif (bill.declared_tariff_modality is not None
          and bill.declared_tariff_modality != effective_tariff.modality):
        inconsistencies.append(Inconsistency(
            rule="tariff_mismatch",
            message=(
                f"Tarifa aplicada na fatura ({bill.declared_tariff_modality!r}) diverge da "
                f"tarifa cadastrada vigente na data de emissão ({effective_tariff.modality!r})."
            ),
        ))

    if authorized_demand_kw is not None:
        demand_items = [li for li in line_items if li.category == "demand"]
        has_penalty = any(li.category == "penalty" for li in line_items)
        for demand_item in demand_items:
            if demand_item.quantity > authorized_demand_kw and not has_penalty:
                inconsistencies.append(Inconsistency(
                    rule="demand_exceeded_without_penalty",
                    message=(
                        f"Demanda registrada ({demand_item.quantity} kW) excede a demanda "
                        f"contratada ({authorized_demand_kw} kW) sem nenhuma linha de multa "
                        "(penalty) cobrada."
                    ),
                ))

    previous_summaries = [
        PreviousBillSummary(
            id=str(prev.id), reference_month=prev.reference_month.isoformat(),
            total_amount=str(prev.total_amount), total_consumption=str(prev.total_consumption),
        )
        for prev in previous_bills
    ]
    return ComparisonResult(inconsistencies=inconsistencies, previous_bills=previous_summaries)
