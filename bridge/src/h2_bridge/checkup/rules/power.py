"""The power rules: the battery's cells and charge."""

from h2_bridge.checkup import limits
from h2_bridge.checkup.models import Observation, Rule, Status
from h2_bridge.checkup.rules.grading import grade


def check_cell_spread(snap, memory):
    """Battery: warn/fail if the cells drift apart (max - min, mV)."""
    if not snap.battery:
        return None
    spread = snap.battery.cell_spread
    status = grade(memory, "battery", spread, limits.CELL_SPREAD_WARN_MV, limits.CELL_SPREAD_FAIL_MV,
                   limits.CELL_SPREAD_MARGIN_MV)
    if status == Status.PASS:
        return [Observation("battery", Status.PASS, value=spread)]
    limit = limits.CELL_SPREAD_FAIL_MV if status == Status.FAIL else limits.CELL_SPREAD_WARN_MV
    return [Observation("battery", status, f"cell spread {spread} mV ({snap.battery.cell_min}-{snap.battery.cell_max})",
                        spread, limit)]


def check_charge(snap, memory):
    """Battery: warn/fail on a low state of charge (%)."""
    if not snap.battery:
        return None
    soc = snap.battery.soc
    status = grade(memory, "battery", soc, limits.SOC_WARN, limits.SOC_FAIL, limits.SOC_MARGIN, higher_is_bad=False)
    if status == Status.PASS:
        return [Observation("battery", Status.PASS, value=soc)]
    limit = limits.SOC_FAIL if status == Status.FAIL else limits.SOC_WARN
    return [Observation("battery", status, f"charge {soc}%", soc, limit)]


CELL_SPREAD = Rule(
    "cell_spread", "Battery cells balanced",
    f"The battery's cells are within {limits.CELL_SPREAD_WARN_MV} mV of each other (fail at "
    f"{limits.CELL_SPREAD_FAIL_MV}).",
    check_cell_spread, hold_s=0.0, clear_s=0.0,  # instant; grade()'s margin stops flicker
)
CHARGE = Rule(
    "charge", "Battery charged",
    f"State of charge above {limits.SOC_WARN}% (fail at or below {limits.SOC_FAIL}%).",
    check_charge, hold_s=0.0, clear_s=0.0,  # instant; grade()'s margin stops flicker
)
