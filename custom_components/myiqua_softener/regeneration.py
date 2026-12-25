"""Reads the regeneration (recharge) status from the cloud's enriched data."""
from __future__ import annotations

NOT_REGENERATING = {
    # recharge.state
    "ready", "scheduled", "vacation_mode", "recharge_off", "wsov_closed", "suspended",
    # regeneration.regeneration_status
    "none", "disabled", "wsov_disabled",
}


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def water_treatment(data) -> dict:
    return _dict(_dict(_dict(data).get("enriched_data")).get("water_treatment"))


def has_status(data) -> bool:
    wt = water_treatment(data)
    return bool(_dict(wt.get("recharge")) or _dict(wt.get("regeneration")))


def status(data) -> str | None:
    """Raw state, e.g. ready / scheduled / regenerating."""
    wt = water_treatment(data)
    return _dict(wt.get("recharge")).get("state") or _dict(
        wt.get("regeneration")
    ).get("regeneration_status")


def is_regenerating(data) -> bool | None:
    """True / False, or None when the cloud does not know (e.g. offline)."""
    state = status(data)
    if state == "regenerating":
        return True
    if state in NOT_REGENERATING:
        return False
    return None


def minutes_remaining(data) -> int | None:
    """Minutes left in the running regeneration, 0 when none is running."""
    running = is_regenerating(data)
    if running is None:
        return None
    if not running:
        return 0
    recharge = _dict(water_treatment(data).get("recharge"))
    seconds = _dict(recharge.get("timing")).get("remaining_seconds")
    if seconds is None:
        seconds = recharge.get("time_remaining_seconds")
    if seconds is None:
        seconds = _dict(recharge.get("time_remaining")).get("seconds")
    if not isinstance(seconds, (int, float)):
        return None
    return max(0, -(-int(seconds) // 60))
