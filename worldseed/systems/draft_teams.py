"""Transfer draft animals between a settlement's actual pen and a single cart.

The harnessed creature is off the pasture index until returned. Coordinates
follow the yoke, while the pen's identity and product history remain intact.
"""
from worldseed.core.rng import hash_u64
from .cargo_rules import measure
from .cargo_state import loads
from .draft_profiles import BY_CODE, COW, PROFILES

GRAIN = ("core:barley", "core:wheat", "core:corn")
WATER = "core:clean_water"


def condition(rows):
    """Hourly reference for species-aware operation 8 and cattle-only operation 7."""
    results = []
    for row in rows:
        stamina, hunger, thirst, pain, hours, work, grain, water = row[:8]
        team = BY_CODE[row[8] if len(row) == 9 else 0]
        hunger += team.hunger * hours + work // 150
        thirst += team.thirst * hours + work // 100
        fed = min(grain, hunger // 32)
        drank = min(water, thirst // 38)
        hunger = min(100, hunger - 32 * fed)
        thirst = min(100, thirst - 38 * drank)
        energy = max(0, stamina - (work + team.endurance - 1) // team.endurance)
        rest = max(0, hours - int(work > 0))
        gain = 0 if max(hunger, thirst) >= 75 else max(2, team.recovery - pain // 12)
        results.extend((min(85, energy + rest * gain), hunger, thirst, fed, drank))
    return results


def _name(uid, species=COW):
    first = ("Copper", "Bramble", "Flint", "Ash", "Dun", "Juniper", "Bracken", "Hearth")
    second = ("horn", "hoof", "bell", "brow", "hide", "mane", "nose", "foot")
    if species != COW:
        second = ("step", "hoof", "star", "wind", "dust", "mane", "trail", "foot")
    pick = hash_u64(b"draft-cattle", "draft-ox-name", uid)
    return first[pick % len(first)] + second[(pick >> 8) % len(second)]


def migrate(state):
    """Give only already-paid pre-identity hitches a stable drover identity."""
    from .state import CreatureState
    for cart in state.carts.values():
        if cart.animal == COW and not cart.draft_uid:
            uid = "draft-legacy:" + cart.uid
            if uid in state.creatures or uid in state.draft_animals:
                raise ValueError("Duplicate legacy ox")
            cart.draft_uid = uid
            state.draft_animals[uid] = CreatureState(
                uid, COW, cart.x, cart.y, cart.z, 78, name=_name(uid), stamina=85,
                domestic=True, last_need_minute=state.clock_minute)


def _local(state, x, y, radius):
    near = getattr(state.creatures, "near_rect", None)
    if near:
        return near(x-radius, y-radius, x+radius, y+radius, 0)
    return (c for c in state.creatures.values() if c.z == 0
            and max(abs(c.x-x), abs(c.y-y)) <= radius)


def candidates(state, town):
    breeds = PROFILES.keys() & set(town.livestock_species_ids)
    if not breeds:
        return ()
    # The charter's species list only records potential. A vacant, depleted
    # or already leased pen has no animal available for this transaction.
    return (c for c in _local(state, town.x, town.y, 256)
            if c.species_id in breeds and c.domestic and c.pen_id
            and c.settlement_id == town.uid and c.hp >= 30 and c.pain < 50
            and c.stamina >= 25 and max(c.hunger, c.thirst) < 75
            and c.uid not in state.draft_animals and capacity(c) >= 60_000)


def available(state, town):
    """Freight crews take the greatest current headroom. Break ties by pace."""
    return min(candidates(state, town), key=lambda c: (-capacity(c),
               -PROFILES[c.species_id].pace_bonus, c.hunger+c.thirst+c.pain-c.stamina,
               c.uid), default=None)


def assign(state, cart, ox):
    if (not ox or cart.animal or cart.draft_uid or state.creatures.get(ox.uid) is not ox
            or cart.z or ox.z or ox.species_id not in PROFILES or not ox.domestic or not ox.pen_id
            or cart.owner not in ("player", ox.settlement_id)
            or ox.uid in state.draft_animals):
        return False
    cart.home_x, cart.home_y = ox.x, ox.y
    cart.draft_uid, cart.animal = ox.uid, ox.species_id
    cart.work = cart.distance = cart.idle_hours = 0
    state.draft_animals[ox.uid] = state.creatures.pop(ox.uid)
    ox.name = ox.name or _name(ox.uid, ox.species_id)
    ox.last_need_minute = state.clock_minute
    ox.stamina = min(85, ox.stamina)
    ox.x, ox.y, ox.z = cart.x, cart.y, cart.z
    return True


def release(state, cart, pens=None):
    """Hand back the same animal. Never displace another animal or discard cargo."""
    ox = state.draft_animals.get(cart.draft_uid)
    if not ox or cart.puller or len(loads(state, cart.uid)) > 3:
        return False
    if ox.pen_id:
        if ox.uid in state.creatures:
            return False
        cells = {(cart.home_x, cart.home_y)}
        if pens is not None:
            if ox.pen_id not in pens:
                return False
            cells = pens[ox.pen_id][0]
        busy = {(c.x, c.y) for c in _local(state, cart.home_x, cart.home_y, 64) if c.hp > 0}
        point = min((p for p in cells if p not in busy),
                    key=lambda p: (abs(p[0]-cart.home_x)+abs(p[1]-cart.home_y), p),
                    default=None)
        if point is None:
            return False
        ox.x, ox.y = point
        ox.stamina, ox.hunger, ox.thirst = condition([
            (ox.stamina, ox.hunger, ox.thirst, ox.pain, 0, cart.work, 0, 0, PROFILES[ox.species_id].code)])[:3]
        ox.last_need_minute = state.clock_minute
        state.creatures[ox.uid] = ox
    # Pre-identity hired oxen return to the outside drover. They did not
    # originate in a pen and cannot be turned into free farm livestock.
    del state.draft_animals[ox.uid]
    cart.animal = cart.draft_uid = ""
    cart.home_x = cart.home_y = cart.work = cart.distance = cart.idle_hours = 0
    return True


def park(state, cart):
    cart.puller = ""
    if cart.draft_uid:
        ox = state.draft_animals[cart.draft_uid]
        ox.x, ox.y, ox.z = cart.x, cart.y, cart.z


def remaining(ox, work):
    divisor = PROFILES[ox.species_id].endurance
    return max(0, min(85, ox.stamina) - (work + divisor - 1)//divisor)


def capacity(ox, work=0):
    """Safe tractive load in grams, including container tare."""
    strength = remaining(ox, work)
    if strength == 0 or ox.hp < 20 or max(ox.hunger, ox.thirst, ox.pain) >= 90:
        return 0
    fitness = max(0, 110 + strength*3 - ox.hunger - 2*ox.thirst - 2*ox.pain)
    return fitness * PROFILES[ox.species_id].max_load_kg // 365 * 1000


def mass(state, registry, cart):
    return sum(measure(registry, box)[0] for box in loads(state, cart.uid))


def pace(state, cart, weight):
    """Zero means the team must rest, be tended or have freight unloaded."""
    ox = state.draft_animals.get(cart.draft_uid)
    if not ox:
        return 62 if cart.owner == "player" else 65
    safe = capacity(ox, cart.work)
    if not safe or weight > safe:
        return 0
    return max(35, 58 + PROFILES[ox.species_id].pace_bonus + safe//10000 - 24*weight//safe)


def step(state, cart, weight, x, y, z):
    ox = state.draft_animals.get(cart.draft_uid)
    if ox:
        cart.work = min(2_000_000, cart.work + 3 + weight // 20000)
        cart.distance = min(2_000_000_000, cart.distance+1)
        cart.idle_hours = 0
        ox.x, ox.y, ox.z = x, y, z


def _reserve(store, items, count):
    parts = {}
    for key in items:
        n = min(count, max(0, store.get(key, 0)))
        if n:
            parts[key] = n
            store[key] -= n
            count -= n
        if not count:
            break
    return parts


def advance(sim, minute):
    """One bounded batch even after a long jump. Commit each ration once."""
    state = sim.state
    if not getattr(state, "draft_animals", None):
        return
    entries, rows, reserves = [], [], {}
    for uid, cart in sorted(state.carts.items()):
        ox = state.draft_animals.get(cart.draft_uid)
        if not ox:
            continue
        hours = min(1_000_000, (minute - ox.last_need_minute) // 60)
        if hours <= 0:
            continue
        town = state.settlements.get(cart.owner)
        team = PROFILES[ox.species_id]
        grain, water = {}, {}
        if town and not cart.z and max(abs(town.x-cart.x), abs(town.y-cart.y)) <= 256:
            if town.uid not in reserves:
                reserves[town.uid] = {k:town.stocks.get(k,0) for k in (*GRAIN, WATER)}
            stores = reserves[town.uid]
            grain = _reserve(stores, GRAIN, (ox.hunger + team.hunger*hours + cart.work//150)//32)
            water = _reserve(stores, (WATER,), (ox.thirst + team.thirst*hours + cart.work//100)//38)
        rows.append((ox.stamina, ox.hunger, ox.thirst, ox.pain, hours, cart.work,
                     sum(grain.values()), sum(water.values()), team.code))
        entries.append((cart, ox, town, grain, water))
    if not rows:
        return
    result = getattr(sim, "_draft_condition", condition)(rows)
    for i, (cart, ox, town, grain, water) in enumerate(entries):
        energy, food, thirst, fed, drank = result[5*i:5*i+5]
        ox.stamina, ox.hunger, ox.thirst = energy, food, thirst
        if town:
            for reserved, spent in ((grain, fed), (water, drank)):
                for key, n in reserved.items():
                    taken = min(spent, n)
                    town.stocks[key] -= taken
                    spent -= taken
        hours = rows[i][4]
        ox.last_need_minute += 60*hours
        cart.idle_hours = 0 if cart.work or cart.puller else min(1000, cart.idle_hours + hours)
        cart.work = 0
        if town and cart.idle_hours >= 8 and ox.pen_id and not loads(state, cart.uid):
            pens = getattr(getattr(sim, "settlement_population", None), "active_pens", None)
            release(state, cart, pens)
