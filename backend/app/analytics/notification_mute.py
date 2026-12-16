from dataclasses import dataclass

KNOWN_SEVERITIES = {"low", "warning", "critical"}


@dataclass
class MuteDecision:
    allowed: bool
    muted_severities: list[str]
    reason: str | None = None


def validate_mute_request(
    current: list[str], requested: list[str], confirm_critical_mute: bool,
) -> MuteDecision:
    """M9-1's own rule: a user may mute 'low'/'warning' freely, but adding 'critical' to the
    muted set requires `confirm_critical_mute=True` in the same request (ADR-0024). Removing
    'critical' never needs confirmation -- confirmation only guards making a severity MORE
    silenced, never less."""
    unknown = set(requested) - KNOWN_SEVERITIES
    if unknown:
        return MuteDecision(allowed=False, muted_severities=current,
                             reason=f"unknown severity: {sorted(unknown)}")

    newly_muted_critical = "critical" in requested and "critical" not in current
    if newly_muted_critical and not confirm_critical_mute:
        return MuteDecision(
            allowed=False, muted_severities=current,
            reason="muting 'critical' requires confirm_critical_mute=true")

    return MuteDecision(allowed=True, muted_severities=sorted(set(requested)))
