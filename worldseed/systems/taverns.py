"""Tavern sales draw on the actual counter stores. One guest can hold one room."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from . import meal_quality, stolen_goods
from .interior_furnishing import is_bed_piece
from .npc_schedule import schedule_at

COIN = "core:copper_coin"
STORES = {"core:inn_barrel", "core:pantry_cabinet"}
MENU = ("core:bread", "core:smoked_fish", "core:dried_meat", "core:grain_porridge",
        "core:hearth_root_stew", "core:berry_barley_bun", "core:fruit_preserve", "core:turnip")


def stay_errors(raw):
    if "tavern_stay" not in raw:
        return
    stay = raw["tavern_stay"]
    if not isinstance(stay, dict):
        yield "invalid tavern stay"
        return
    if not stay:
        return
    if (set(stay) != {"building", "space", "room", "bed", "start", "until"}
            or any(not isinstance(stay[k], str) or not stay[k] for k in ("building", "space", "room", "bed"))
            or type(stay["start"]) is not int or type(stay["until"]) is not int
            or not 0 <= stay["start"] < stay["until"] <= stay["start"] + 8 * 1440):
        yield "invalid tavern booking"
        return
    floor = raw.get("interiors", {}).get(stay["space"])
    if (not floor or floor.get("function") != "inn" or floor.get("building_id") != stay["building"]
            or not any(r.get("uid") == stay["room"] for r in floor.get("rooms", ()))
            or not any(f.get("uid") == stay["bed"] and is_bed_piece(f.get("piece_id", ""))
                       for f in floor.get("furniture", ()))):
        yield "invalid tavern room or bed"


def active(state, minute):
    stay = getattr(state, "tavern_stay", None)
    return stay if stay and stay["start"] <= minute < stay["until"] else {}


def booked(sim, plan, uid):
    stay = active(sim.state, sim.clock.minute)
    return stay.get("space") == plan.uid and stay.get("bed") == uid


def rest_minutes(sim, plan):
    stay = active(sim.state, sim.clock.minute)
    if (stay.get("space") == plan.uid
            and sim.interiors.furniture_use_status(stay["bed"]) == "available"):
        return min(720, stay["until"] - sim.clock.minute)
    return 0


def on_duty(sim, npc):
    if npc.occupation != "innkeeper" or not npc.alive or npc.hp < 30:
        return False
    plan = sim.interiors.current_plan()
    worker = sim.state.interior_actors.get(npc.uid)
    return bool(plan and worker and worker.space_id == plan.uid and plan.function == "inn"
                and not plan.floor_index and npc.workplace_id == plan.building_id
                and schedule_at(npc, sim.seed, sim.clock.minute).is_work)


@dataclass(frozen=True)
class Offer:
    subject: str
    key: str
    label: str
    copper: int
    count: int = 1
    source: str = ""
    space: str = ""
    room: str = ""


def usable(store, plan):
    return (store.property_id == plan.building_id and store.interior_space_id == plan.uid
            and store.profile_id in STORES and not store.locked and store.owner != "player"
            and store.condition > 0)


def stores(sim, plan):
    for f in sorted(plan.furniture, key=lambda f: f.uid):
        store = sim.interiors.container_for_furniture(f.uid)
        if store and usable(store, plan):
            yield store


def guest_rooms(sim, ground):
    """Use only physical beds. A resident's home and a worker's reservation win."""
    from .interiors import room_at
    residents = sim.state.properties.get(ground.building_id)
    if residents and (residents.condition <= 0 or len(residents.occupants) >= residents.capacity):
        return
    assigned = {n.bed_fixture_id for uid in (residents.occupants if residents else ())
                if (n := sim.state.npcs.get(uid)) and n.alive}
    for i in range(1, ground.floor_count):
        floor = sim.state.interiors.get(ground.uid + ":floor:" + str(i))
        if not floor or floor.building_id != ground.building_id or not floor.stairs:
            continue
        busy = sim.interiors._reserved_furniture_uids(floor)
        taken = {r.uid for _, a in sim.interiors.actors_in_space(floor.uid)
                 if (r := room_at(floor, a.x, a.y))}
        for bed in floor.furniture:
            if not is_bed_piece(bed.piece_id) or bed.uid in busy or bed.uid in assigned:
                continue
            room = room_at(floor, bed.x + bed.w//2, bed.y + bed.h//2)
            if not room or room.uid in taken or not sim.interiors.fixture_target(floor, bed):
                continue
            taken.add(room.uid)
            rate = min(18, 4 + room.rect.w * room.rect.h // 20000000)
            yield Offer("inn_room", bed.uid, f"Floor {i+1} · {room.name}", rate, space=floor.uid, room=room.uid)


def offers(sim, keeper):
    if not on_duty(sim, keeper):
        return
    plan = sim.interiors.current_plan()
    town = sim.state.settlements.get(keeper.settlement_id)
    if not town:
        return
    if not active(sim.state, sim.clock.minute):
        yield from guest_rooms(sim, plan)
    offered = set()
    for store in stores(sim, plan):
        holder = "container:" + store.uid
        for iid in MENU:
            if iid in offered or store.items.get(iid, 0) <= 0 or iid not in sim.registry.items:
                continue
            if stolen_goods.count(sim.state, iid, holder=holder):
                continue
            offered.add(iid)
            label = sim.registry.items[iid].name + meal_quality.suffix(sim.state, holder, iid)
            unit = max(1, sim.economy._import_price(town, iid))
            price, count = next(meal_quality.lots(sim.state, holder, iid, store.items[iid], unit))
            yield Offer("inn_food", iid, label, price, count, source=store.interior_furniture_uid)


def exchange(sim, keeper, cmd):
    from .artifacts import transfer_inventory_metadata
    row = next((r for r in offers(sim, keeper) if (r.subject, r.key) == (cmd.subject, cmd.item_id)), None)
    cap = 7 if cmd.subject == "inn_room" else row.count if row else 0
    if (not row or cmd.actor != sim.player_id or type(cmd.amount) is not int or not 1 <= cmd.amount <= cap
            or type(cmd.copper) is not int or cmd.copper != row.copper * cmd.amount):
        return "Those terms are no longer available. Ask again at the counter."
    store = sim.interiors.container_for_furniture(row.source) if row.source else None
    if row.subject == "inn_food" and (not store or store.items.get(row.key, 0) < cmd.amount):
        return "That item is sold out."
    inv = sim.entities.get(sim.player_id, Inventory)
    if inv.count(COIN) - stolen_goods.count(sim.state, COIN) < cmd.copper:
        return f"You need {cmd.copper} copper."
    town = sim.state.settlements[keeper.settlement_id]
    now = sim.clock.minute
    inv.remove(COIN, cmd.copper)
    fee = max(1, cmd.copper // 4)
    keeper.wealth += fee
    town.wealth += cmd.copper - fee
    if row.subject == "inn_room":
        until = (now // 1440 + cmd.amount) * 1440 + 600
        sim.state.tavern_stay = dict(building=keeper.workplace_id, space=row.space, room=row.room,
                                      bed=row.key, start=now, until=until)
        nights = "one night" if cmd.amount == 1 else f"{cmd.amount} nights"
        return f"{row.label} is yours for {nights}. Take the stairs. Checkout is at 10:00."
    iid = row.key
    store.items[iid] -= cmd.amount
    if not store.items[iid]:
        del store.items[iid]
    inv.add(iid, cmd.amount)
    transfer_inventory_metadata(sim.state, sim.registry, {iid: cmd.amount}, "container:" + store.uid,
                                "player", now, "Tavern sale")
    restock(sim, town, store, iid, cmd.amount, keeper.uid)
    return f"Here you are. {cmd.amount} × {row.label} for {cmd.copper} copper."


def restock(sim, town, store, iid, count, keeper_uid):
    from .physical_goods import SettlementPhysicalGoodsSystem
    # Replace portions only from real surplus. A shortage empties the counter.
    surplus = max(0, town.stocks.get(iid, 0) - town.population // 10)
    if surplus:
        SettlementPhysicalGoodsSystem(sim.state, sim.registry).stage_from_settlement(
            town, store, sim.clock.minute, items={iid: min(count, surplus)}, source_uid=keeper_uid)


def furnish_lodging(structure, floors):
    """Project the inn's planned lodging capacity into distinct upstairs rooms.

    Residents keep their existing bed IDs. Only unfurnished floors get new
    fittings. This never increases the property's capacity or creates stock.
    """
    from .interior_furnishing import place_source_fixture
    from .interiors import InteriorSystem, room_at, exit_reachable
    from .settlement_planner import lodging_capacity
    budget = lodging_capacity(structure, ()) - sum(
        is_bed_piece(f.piece_id) for floor in floors for f in floor.furniture)
    for floor in floors[1:]:
        if floor.furnishing_version >= 2:
            continue
        for index, room in enumerate(floor.rooms):
            if budget <= 0:
                return
            if (room.uid.endswith((":hall", ":gallery")) or ":wing:" in room.uid
                    or any(room.rect.contains(f.x + f.w//2, f.y + f.h//2) for f in floor.furniture)
                    or any(room.rect.contains(s.x, s.y) for s in floor.stairs)):
                continue
            old = room.name
            room.name = f"Guest bedroom {index + 1}"
            uid = "inn-bed:" + room.uid
            bed = place_source_fixture(floor, "core:single_bed_piece", uid, floor.owner_uid,
                                       structure.uid, preferred_room_uid=room.uid)
            if not bed or room_at(floor, bed.x + bed.w//2, bed.y + bed.h//2) is not room:
                room.name = old
                continue
            floor.furniture.append(bed)
            spot = InteriorSystem.fixture_use_position(floor, bed)
            if not spot or not exit_reachable(floor, *spot):
                floor.furniture.pop()
                room.name = old
                continue
            budget -= 1
