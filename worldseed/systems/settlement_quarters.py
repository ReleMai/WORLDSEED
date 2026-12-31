"""Founding geometry for v14. Only accepted streets and parcels survive the survey."""
from collections import defaultdict
from math import isqrt

from worldseed.core.rng import hash_u64


def configure(d):
    plan = d.plan
    landform = plan.morphology
    favoured = {
        "mine_terraces": "terraces", "quarry_fan": "crescent",
        "field_ribbon": "spine", "shore_ribbon": "spine",
        "timber_courts": "bastion", "landing_courts": "terraces",
        "pasture_loop": "crescent", "clearing_web": "crescent",
    }.get(landform, "crossroads")
    local = {"fortified_lane": "bastion", "riverfront": "spine",
             "stone_lane": "terraces", "timber_courtyard": "bastion"}.get(plan.culture_style, favoured)
    d.pattern = hash_u64(d.planner.seed, "settlement-quarters-v14", plan.settlement_id,
                         landform, plan.culture_style, *d.center)
    d.profile = ("terraces", "crossroads", "spine", "bastion", "crescent",
                 favoured, favoured, local)[d.pattern % 8]

    # Allow for functional reserves and streets as well as the housing footprint.
    # Keep area proportional to population as the aspect ratio changes.
    base = min(74, isqrt(min(640, d.population) * 6 + (1000 if d.urban else 460)))
    if plan.version >= 18 and plan.rank != "homestead":
        base = min(92, base * 5 // 4 + 2)
        if plan.version >= 21:
            base = min(123, isqrt(min(1200, d.population) * 10 + (1600 if d.urban else 860)))
        if plan.faction_influence:
            # A league repeats its civic block and street spacing across towns.
            form = hash_u64(d.planner.seed, "charter-streets", plan.faction_influence)
            d.charter = form % 4
            if d.urban:
                d.profile = ("bastion", "crossroads", "terraces", "spine")[d.charter]
    spread = {"terraces": 20, "crossroads": 8, "spine": 33, "bastion": 1, "crescent": 13}
    major = base * (100 + spread[d.profile] + (d.pattern >> 8) % 9) // 100
    # Favour the most buildable axis on steep sites and narrow headlands.
    def space(dx, dy):
        x, y = d.center
        return sum(d.planner._legal(x + dx*n, y + dy*n)
                   for n in range(-major, major+1, 6))

    horizontal = space(1, 0) * 2 + (plan.orientation % 2)
    vertical = space(0, 1) * 2 + 1 - (plan.orientation % 2)
    d.long_axis_x = horizontal > vertical
    minor = base * base // major
    d.extents = (major, minor) if d.long_axis_x else (minor, major)
    d.radius = major


def lanes(d, line):
    """Fit lanes to the production roads. Opposite neighbourhoods can grow independently."""
    sx, sy = d.extents
    avenue = "maintained_road" if d.paved else "road"
    for horizontal, length, depth in ((d.long_axis_x, max(sx,sy), min(sx,sy)),
                                      (not d.long_axis_x, min(sx,sy), max(sx,sy))):
        primary = horizontal == d.long_axis_x
        if d.plan.rank == "hamlet" and not primary and d.plan.version < 18:
            continue
        span = length + (5 if d.fortified else -6)
        broad = d.plan.version >= 21
        # Two separately surveyed polylines create two real passable lanes.
        # Each clips independently at water, reserved land and steep slopes.
        line(horizontal, 0, span, avenue, 2 if d.city or broad else 1)
        if broad or (d.city and (primary or d.profile == "crossroads")):
            line(horizontal, 1, span, avenue, 2 if broad else 1)
        if d.plan.rank == "hamlet" and not broad:
            continue
        # Comb streets have few cross alleys, paired courts have continuous
        # inner circuits, and the hillside terraces have staggered ends.
        step = 16
        if d.profile == "spine" and not primary:
            step = 24
        if d.profile == "terraces" and primary:
            step = 15
        if d.plan.version >= 18:
            step += (0, 2, 1, 3)[getattr(d, "charter", 0)]
        for side in (-1, 1):
            bits = d.pattern >> ((5 if primary else 21) + (8 if side == 1 else 0))
            offset = step + (bits % 4 if d.profile != "bastion" else 0)
            while offset < depth - 6:
                a = b = length - 5
                if d.profile == "crescent":
                    a -= offset * length // (depth * (2 if side < 0 else 4))
                    b -= offset * length // (depth * (5 if side < 0 else 2))
                elif d.profile == "bastion":
                    a = b = max(step, (length - 5) // step * step)
                elif d.profile == "terraces":
                    a -= (bits % 3)*6
                    b -= ((bits >> 2) % 3)*6
                elif d.profile == "crossroads" or d.profile == "spine" and not primary:
                    if bits & 1:
                        a = 0
                    elif bits & 2:
                        b = 0
                if broad and (primary or d.urban and offset % 2 == 0):
                    for lane in (offset, offset+1):
                        line(horizontal, side * lane, b, avenue, 2, start=-a)
                else:
                    line(horizontal, side * offset, b, "road" if primary else "alley", start=-a)
                bits >>= 2
                offset += step + (bits % 3 if d.profile == "crossroads" else 0)


def round_robin(d, candidates):
    """Round-robin across available blocks instead of exhausting one side first."""
    cx, cy = d.center
    sx, sy = d.extents
    groups = defaultdict(list)
    for row in candidates:
        _, y, x, *_ = row
        groups[((x-cx)*2//sx, (y-cy)*2//sy)].append(row)
    # Preserve the soil and frontage ordering within each block.
    for i in range(max(map(len, groups.values()), default=0)):
        for rows in groups.values():
            if i < len(rows):
                yield rows[i]
