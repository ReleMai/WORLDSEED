"""Mass, volume and grip calculations shared by labor and player hauling."""
from .cargo_state import SIZES


def limit(strength):
    return 12000 + 4000*max(0, min(20, int(strength)))


def measure(registry, load):
    tare, _, _ = SIZES[load.kind]
    mass, size = tare, 0
    for good, n in load.items.items():
        item = registry.items.get(good)
        if not item:
            return 10**8, 10**8
        mass += item.mass_g*n
        size += item.volume_ml*n
    return mass, size


def capacity(registry, load, strength):
    tare, payload, _ = SIZES[load.kind]
    return max(0, min(limit(strength), tare + payload) - measure(registry, load)[0])


def freight(rows):
    result = []
    for strength, mass, room, volume, item_g, item_ml, asked in rows:
        lift = limit(strength)
        fit = min(asked, max(0, min(lift-mass, room))//max(1, item_g), volume//max(1, item_ml))
        # A light crate slows movement even when it contains very little.
        result.extend((fit, max(25, 62 - 37*mass//lift) if mass <= lift else 0))
    return tuple(result)
