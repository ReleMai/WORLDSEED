"""Site a player's shop against actual streets, using normal cabin authority."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.entities.components import Position

from .furniture_storage import materialize_storage
from .ground_floor import align_actor
from .home_design import materials, module_plan
from .home_furnishings import candidate
from .homestead_access import ensure_access
from .homestead_blueprints import doorway, footprint

# Front door normals, in the cabin rotation order.
_OUTWARD = ((0, 1), (-1, 0), (0, -1), (1, 0))


def _street_sites(sim, town, skeleton):
    """Nearest free frontage first. Never claim a road, farm or planned parcel."""
    physical = sim.settlement_physicalization
    market = physical.market_points.get(town.uid, WorldPos(town.x, town.y))
    roads = {tuple(cell) for road in skeleton.roads if not road.blocked for cell in road.polyline}
    roads = sorted(roads, key=lambda p: (abs(p[0]-market.x) + abs(p[1]-market.y), p))
    occupied = {(p.x, p.y, p.z) for uid, p in sim.homestead._outdoor_actors() if uid != "player"}
    vacant = {}

    def clear(cell):
        if cell not in vacant:
            pos = WorldPos(*cell)
            vacant[cell] = (physical.cell_at(pos) is None and not physical.board_at(pos)
                            and sim.homestead._clear(cell, occupied))
        return vacant[cell]

    # Long regional routes are not town streets. Consider at most a short
    # walk from the centre, with a door directly on the street or a dry apron.
    nearby = [(x, y) for x, y in roads if max(abs(x-market.x), abs(y-market.y)) <= 56]
    for setback in (0, 1, 2, 3, 4, 5):
        for x, y in nearby:
            for turn, (dx, dy) in enumerate(_OUTWARD):
                cx, cy = x-dx*(setback+2), y-dy*(setback+2)
                site = dict(uid="", home_id="log_cabin", style_id="log_cabin_03",
                            x=cx-1, y=cy-1, z=0, orientation=turn, rooms=[],
                            owner_uid="player", stage=4, revision=4, stored={})
                if not clear((cx, cy, 0)) or not all(map(clear, footprint(site))):
                    continue
                if any(not clear((x-dx*i, y-dy*i, 0)) for i in range(1, setback+1)):
                    continue
                road = WorldPos(x, y)
                if (physical.board_at(road) or physical.shell_at(road)
                        or not sim.homestead._ground_open(road)):
                    continue
                yield site


def _building_lot(sim, *, village=False):
    physical, start = sim.settlement_physicalization, sim.player_pos
    towns = [sim.state.settlements[k] for k in physical.active_settlement_ids]
    towns.sort(key=lambda t: (abs(start.x-t.x)+abs(start.y-t.y), t.uid))
    for town in towns:
        skeleton = physical.skeleton_for(town.uid)
        if not skeleton or (village and town.is_capital):
            continue
        if not village and not (town.is_capital or skeleton.plan.rank in ("village", "hamlet")):
            continue
        for site in _street_sites(sim, town, skeleton):
            # The construction check includes the owner among local occupants.
            # Validate from this doorway, never from the provisional world spawn.
            landing = WorldPos(*doorway(site)[1])
            position = sim.entities.get(sim.player_id, Position)
            position.value = landing
            try:
                safe, _ = sim.homestead.construction_safety(site, 4)
            finally:
                position.value = start
            if safe:
                return town, site
    from .workshop_start import NoFrontage
    raise NoFrontage("No safe workshop frontage in the nearby settlements. Try another seed.")


def _interior(site, trade):
    from . import smith_shop
    from .workshop_start import POTTER_TRADE
    plan = module_plan(site)
    plan.name = "Potter’s Cottage" if trade is POTTER_TRADE else trade.name + "’s Workshop"
    plan.function = "workshop"
    plan.rooms[0].name = plan.name
    fixtures = [("station", trade.piece, 1350, 1400), ("bed", "core:single_bed_piece", 4500, 1350)]
    if trade is POTTER_TRADE:
        fixtures.append(("kiln", "core:kiln_piece", 4700, 4650))
    if trade.occupation == "smith":
        # Leave a cross aisle for all door orientations and short hot transfers.
        fixtures = [
            fixtures[0], ("bed", "core:single_bed_piece", 5000, 1350),
            ("smelter", smith_shop.SMELTER, 1500, 4035),
            ("mold", smith_shop.MOLD, 1580, 5000),
            ("anvil", smith_shop.ANVIL, 3850, 1800),
            ("trough", smith_shop.TROUGH, 4525, 4035),
            ("chest", "core:house_chest_piece", 4235, 4895),
        ]
    else:
        fixtures.append(("chest", "core:house_chest_piece", 1650, 4400))
    for name, piece, x, y in fixtures:
        furniture = candidate(piece, x, y)
        # Fit a full-size work surface and a bed outside the door apron for
        # every orientation, including tools that normally use a stool footprint.
        if name == "station":
            furniture.w = 2000
            furniture.h = max(1250, furniture.h)
            furniture.x, furniture.y = x - furniture.w//2, y - furniture.h//2
        elif name == "bed":
            furniture.h = 2000
            furniture.y = y - furniture.h//2
        furniture.uid = site["uid"] + ":" + name
        plan.furniture.append(furniture)
    return plan


def settle(sim, trade):
    from .workshop_start import POTTER_TRADE
    town, site = _building_lot(sim, village=trade is POTTER_TRADE)
    site["uid"] = sim.state.uid("homestead")
    site["stored"] = materials(site)
    sim.homestead.sites[site["uid"]] = site
    sim.homestead._index_sites()
    sim.homestead._index_completed(site)
    door = ensure_access(sim, site)
    plan = _interior(site, trade)
    sim.state.interiors[plan.uid] = plan
    materialize_storage(sim.state, plan, sim.registry)
    # Register a real arrival on the public side before walking inside. This
    # records the visible street, never the rest of the town or its interiors.
    landing = WorldPos(*doorway(site)[1])
    sim.entities.get(sim.player_id, Position).value = landing
    sim._discover(landing)
    result = sim.interiors.enter(door.uid)
    actor = sim.interiors.player_presence()
    if actor is None:
        raise RuntimeError("Could not enter the starting workshop. " + result)
    actor.x, actor.y = 2850, 2950
    align_actor(sim, plan, "player", actor)
    sim.interiors.remember_player_sight(force=True)
    return town, plan
