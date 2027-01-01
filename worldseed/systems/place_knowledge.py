"""What the player actually heard. No map sampling, planning or realization."""
from __future__ import annotations

from worldseed.systems.household_economy import record_work_trade

CHART_PRICE = 5
PRECISION = {"rumor": 128, "directions": 32, "chart": 1}


def public_information(state, npc):
    """Even wary residents can name ordinary goods, crops and public landmarks."""
    rel = npc.relationships.get("player", {})
    return (rel.get("trust", 0) >= -5 and rel.get("fear", 0) < 35
            and state.player_crime_heat.get(npc.settlement_id, 0) < 35)


def willing(state, npc, trust_bonus=0):
    trust = npc.relationships.get("player", {}).get("trust", 0)
    return (public_information(state, npc)
            and trust+trust_bonus >= (3 if "suspicious" in npc.traits else 0))


def willing_to_guide(state,npc):
    from .talents import power
    # A suspicious witness still protects the route itself, even after
    # sharing crop names and prices. The directions perk helps here.
    bonus = power(state, "conversation", "directions")
    if "suspicious" in npc.traits and npc.relationships.get("player", {}).get("trust", 0)+bonus < 8:
        return False
    return willing(state, npc, bonus)


def reported_point(town, kind):
    size = PRECISION[kind]
    return town.x // size * size + size//2, town.y // size * size + size//2


def _bearing(npc, town):
    dx, dy = town.x - npc.x, town.y - npc.y
    if abs(dx) + abs(dy) < 20:
        return "nearby"
    y = ("north" if dy < 0 else "south") if abs(dy)*2 >= abs(dx) else ""
    x = ("west" if dx < 0 else "east") if abs(dx)*2 >= abs(dy) else ""
    return y + x


def report(npc, town, minute, kind, route=None):
    x, y = reported_point(town, kind)
    note = ""
    if route and kind != "rumor":
        risk = "closed to freight" if route.capacity <= 0 else (
            "contested" if route.contested else "dangerous" if route.danger >= 45 else "in use")
        note = f"Trade road {risk}"
        if route.toll_copper:
            note += f", toll {route.toll_copper}c"
        if npc.occupation == "guard":
            if route.patrol_strength > 0:
                note += " · patrols reported"
            if npc.faction_id and npc.faction_id == town.faction_id:
                note += " · under our faction's control"
        if npc.occupation == "merchant":
            trades = [name.replace("_", " ") for name in town.resource_specializations[:2]]
            if trades:
                note += " · local trades include " + " and ".join(trades)
            if town.healer_capacity > 0:
                note += " · healing services reported"
    return dict(kind=kind, x=x, y=y, minute=int(minute), source=npc.name,
                bearing=_bearing(npc, town), note=note)


def testimony(state, npc, minute):
    """Home and firsthand knowledge outrank secondhand local trade gossip."""
    if not willing_to_guide(state, npc):
        return {}
    reports = {}
    home = state.settlements.get(npc.settlement_id)
    if home:
        reports[home.uid] = report(npc, home, minute, "directions")
    for uid in sorted(set(npc.knowledge)):
        town = state.settlements.get(uid)
        if town:
            reports[uid] = report(npc, town, minute, "directions")
        if len(reports) >= 6:
            break
    rel = npc.relationships.get("player", {})
    trained = npc.occupation == "merchant" or (npc.occupation == "guard" and rel.get("trust", 0) >= 2)
    if home and (trained or rel.get("familiarity", 0) >= 4):
        for route, town in roads_from(state, home.uid):
            if town.uid not in reports and len(reports) >= 6:
                break
            if trained or town.uid not in reports:
                reports[town.uid] = report(npc, town, minute, "directions" if trained else "rumor", route)
    return reports


def roads_from(state, home):
    seen = set()
    routes = (r for r in state.trade_routes.values() if home in (r.origin, r.destination))
    for route in sorted(routes, key=lambda r: (r.distance, r.uid)):
        uid = route.destination if route.origin == home else route.origin
        if uid in state.settlements and uid not in seen and uid != home:
            seen.add(uid)
            yield route, state.settlements[uid]


def record_reports(state, reports):
    """One best observation per named place. Never turn hearsay into a visit."""
    known = set(state.discovered_settlements)
    visited = set(state.visited_settlements)
    changed = 0
    for uid, row in reports.items():
        if uid in visited or uid not in state.settlements:
            continue
        previous = state.place_reports.get(uid)
        old = previous["kind"] if previous else "directions" if uid in known else "rumor"
        if PRECISION[old] < PRECISION[row["kind"]]:
            continue
        changed += int(previous != row)
        state.place_reports[uid] = dict(row)
        if row["kind"] != "rumor":
            known.add(uid)
    state.discovered_settlements = sorted(known)
    return changed


def buy_chart(sim, npc_uid, inventory):
    """Pay a present merchant to mark one trading destination in the atlas."""
    state = sim.state
    npc = sim._conversation_target(npc_uid)
    if (not npc or npc.occupation != "merchant" or npc.uid not in state.introduced_npcs
            or npc.uid not in state.discovered_npcs or not willing(state, npc)):
        return "No merchant here is willing to draw that route."
    for route, town in roads_from(state, npc.settlement_id):
        if town.uid in state.visited_settlements or state.place_reports.get(town.uid, {}).get("kind") == "chart":
            continue
        row = report(npc, town, sim.clock.minute, "chart", route)
        if not inventory.remove("core:copper_coin", CHART_PRICE):
            return f"A trading chart costs {CHART_PRICE} copper. No money changed hands."
        npc.wealth += CHART_PRICE
        record_work_trade(state, npc, sim.clock.minute, "sale", CHART_PRICE, {})
        record_reports(state, {town.uid: row})
        return f"Paid {CHART_PRICE}c. {npc.name} marked {town.name} on your map. {row['note']}."
    return "You already have every destination I can chart."


def age(minute, recorded):
    days = max(0, minute-recorded)//1440
    if days >= 7:
        return f"{days} days ago, may be outdated"
    return "today" if not days else "yesterday" if days == 1 else f"{days} days ago"


def describe(row, minute):
    kind = row["kind"]
    location = "Exact location" if kind == "chart" else f"Approximate, {PRECISION[kind]}-cell square"
    return " · ".join(filter(None, (kind.title(), location, row["source"],
                                    age(minute, row["minute"]), row["note"])))


def remember(state, npc, topic, label, reply, minute, *, landmark=None):
    if not reply or npc.uid not in state.introduced_npcs:
        return
    record = dict(speaker=npc.uid, name=npc.name, topic=topic, label=label,
                  reply=reply[:2048], minute=int(minute))
    if landmark is not None:
        record["landmark"] = landmark
    if not state.conversation_notes or state.conversation_notes[-1] != record:
        state.conversation_notes.append(record)
        del state.conversation_notes[:-48]


def valid_places(raw):
    reports, notes = raw.get("place_reports", {}), raw.get("conversation_notes", [])
    if not isinstance(reports, dict) or not isinstance(notes, list) or len(notes) > 48:
        return False
    def valid(row, fields):
        return (isinstance(row, dict) and type(row.get("minute")) is int and row["minute"] >= 0
                and all(isinstance(row.get(field), str) and len(row[field]) <= 2048 for field in fields))
    for uid, row in reports.items():
        if (uid not in raw.get("settlements", {}) or not valid(row, ("kind", "source", "bearing", "note"))
                or row["kind"] not in PRECISION or type(row.get("x")) is not int or type(row.get("y")) is not int):
            return False
    for row in notes:
        if not valid(row, ("speaker", "name", "topic", "label", "reply")):
            return False
        if "landmark" in row:
            pin = row["landmark"]
            if (not isinstance(pin, list) or len(pin) != 3 or not isinstance(pin[0], str)
                    or not 0 < len(pin[0]) <= 64 or not all(type(n) is int for n in pin[1:])):
                return False
    return True
