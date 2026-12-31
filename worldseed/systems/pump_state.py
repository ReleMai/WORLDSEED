"""One player-built pump per surface mouth. No second water inventory."""
from dataclasses import dataclass

COAL = 360
HOPPER = 8 * COAL
MAX_PUMPS = 64


@dataclass(slots=True)
class MinePump:
    x: int
    y: int
    direction: int
    channel: bool
    fuel: int = COAL
    condition: int = 100
    enabled: bool = True
    lifted: int = 0
    last_lift: int = 0


def pump_errors(raw):
    rows = raw.get("mine_pumps", {})
    if not isinstance(rows, dict) or len(rows) > MAX_PUMPS:
        yield "invalid mine pump table"
        return
    for key, row in rows.items():
        try:
            pump = MinePump(**row)
        except TypeError:
            yield f"invalid mine pump: {key}"
            continue
        numbers = (pump.x, pump.y, pump.direction, pump.fuel, pump.condition, pump.lifted, pump.last_lift)
        if (any(type(n) is not int for n in numbers) or type(pump.channel) is not bool
                or type(pump.enabled) is not bool or key != f"{pump.x},{pump.y},0"
                or not 0 <= pump.direction <= 3 or not 0 <= pump.fuel <= HOPPER
                or not 0 <= pump.condition <= 100 or not 0 <= pump.last_lift <= min(180, pump.lifted)):
            yield f"invalid mine pump: {key}"
