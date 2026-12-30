"""Farmland deeds on existing prepared parcels. No geometry or parallel title list."""
from dataclasses import dataclass
from worldseed.entities.components import Inventory
from . import personal_trade, place_knowledge, real_estate
from .household_economy import record_work_trade
from .state import pos_key


def _fields(plan):
    return sorted((p for p in getattr(plan, "parcels", ()) if p.kind == "farm" and p.purpose == "field" and p.cells),
                  key=lambda p: p.uid) if plan else []


def _owner(town, field):
    return town.property_owners.get(field.uid) or field.owner_uid or town.uid


def _claim_at(sim, pos):
    physical = sim.settlement_physicalization
    field = physical.field_at(pos)
    if field and getattr(field, "uid", ""):
        town = sim.state.settlements.get(getattr(physical.cell_at(pos), "settlement_id", ""))
        if town:
            return town, _owner(town, field)
    return None, ""


def player_work_allowed(sim, pos):
    town, owner = _claim_at(sim, pos)
    return not town or owner in (town.uid, "player")


def field_note(sim, pos):
    town, owner = _claim_at(sim, pos)
    if not town:
        return ""
    if owner == "player":
        return "You own this field. Local farmers leave it for you to work."
    if owner == town.uid:
        return "Common field. Ask a local farmer or merchant about buying the deed."
    holder = sim.state.npcs.get(owner)
    if holder and owner in sim.state.discovered_npcs:
        return f"Private field owned by {holder.name}."
    return "Private field. You need the owner's deed to work here."


def deed_summary(sim, town):
    """Coordinates are available only for the player's already prepared lots."""
    if town.uid not in sim.state.visited_settlements or town.uid not in sim.state.discovered_settlements:
        return []
    deeds = [uid for uid, owner in town.property_owners.items()
             if uid.startswith("parcel:") and owner == "player"]
    lines = [f"Your field deeds · {len(deeds)}"] if deeds else []
    physical = getattr(sim, "settlement_physicalization", None)
    plan = physical.skeleton_for(town.uid) if physical else None
    for field in _fields(plan):
        if field.uid in deeds:
            x, y = field.cells[len(field.cells)//2]
            lines.append(f"Field near {x}, {y} · {len(field.cells)} tiles · {_standing(sim.state, field)} planted")
    return lines + real_estate.summary(sim, town, plan)


def _standing(state, field):
    return sum(pos_key(x, y, 0) in state.crops for x, y in field.cells)


def _value(field):
    return 20 + len(field.cells) // 8 + max(0, field.fertility) // 4


def _reserved(state, sid):
    return {(r.x, r.y) for r in state.activity_reservations.values()
            if r.settlement_id == sid and r.z == 0 and r.status in {"reserved", "active"}}


@dataclass(frozen=True)
class Deed:
    action: str
    parcel: str
    owner: str
    price: int
    label: str
    terms: str = ""

    @property
    def token(self):
        # A title changing hands must invalidate even an otherwise identical offer.
        return f"{self.parcel}|{self.owner}" + ("|" + self.terms if self.terms else "")


def offers(sim, npc):
    town = sim.state.settlements.get(npc.settlement_id)
    point = sim.player_pos
    if (not town or npc.migration_uid or npc.uid.startswith("bandit:") or point.z != 0
            or abs(point.x-town.x) + abs(point.y-town.y) > 120
            or town.uid not in sim.state.discovered_settlements or not personal_trade.willing(sim, npc)):
        return []
    plan = sim.settlement_physicalization.skeleton_for(town.uid)
    fields = _fields(plan)
    municipal = npc.occupation in {"merchant", "farmer", "steward"}
    reserved = _reserved(sim.state, town.uid)
    remaining = sum(_owner(town, p) != "player" for p in fields)
    result = []
    for field in fields:
        owner = _owner(town, field)
        if owner != npc.uid and not (municipal and owner in (town.uid, "player")):
            continue
        if not reserved.isdisjoint(field.cells):
            continue
        standing = _standing(sim.state, field)
        if owner == "player":
            if not municipal or standing:
                continue
            price = _value(field) * 3 // 4
            if town.wealth < price:
                continue
            action, label = "sell_field", "Sell"
        else:
            if remaining <= 1 and (len(fields) > 1 or town.food_stress >= 40):
                continue
            action, label = "buy_field", "Buy"
            price = _value(field) + 3 * standing
        x, y = field.cells[len(field.cells) // 2]
        line = f"{label} field near {x}, {y} · {len(field.cells)} tiles · {price}c"
        if standing:
            line += f" incl. {standing} planted"
        result.append(Deed(action, field.uid, owner, price, line))
    result.extend(real_estate.offers(sim, town, plan, npc))
    return result


def exchange(sim, npc, cmd):
    if cmd.actor != sim.player_id or type(cmd.copper) is not int:
        return "That offer is invalid."
    deed = next((d for d in offers(sim, npc) if d.token == cmd.item_id
                 and d.action == cmd.subject and d.price == cmd.copper), None)
    if not deed:
        return "The offer has changed. We should check the deed again."
    town = sim.state.settlements[npc.settlement_id]
    pack = sim.entities.get(sim.player_id, Inventory)
    if deed.action in real_estate.ACTIONS:
        reply = real_estate.exchange(sim, town, npc, pack, deed)
        place_knowledge.remember(sim.state, npc, cmd.subject, "Property", reply, sim.clock.minute)
        return reply
    if deed.action == "buy_field":
        if not pack.remove(personal_trade.COIN, deed.price):
            return "You don’t have enough copper to buy the field."
        if deed.owner == npc.uid:
            npc.wealth += deed.price
            record_work_trade(sim.state, npc, sim.clock.minute, "field_sale", deed.price, {})
        else:
            town.wealth += deed.price
        town.property_owners[deed.parcel] = "player"
        reply = f"{deed.label}. The field is yours. You can sell it back after the harvest."
    else:
        town.wealth -= deed.price
        pack.add(personal_trade.COIN, deed.price)
        town.property_owners[deed.parcel] = town.uid
        reply = f"{deed.label}. The field is now common land."
    place_knowledge.remember(sim.state, npc, cmd.subject, "Field deed", reply, sim.clock.minute)
    return reply


def field_accounts(state, town, plan, farmers, minute):
    """Local farmers lease cultivated land together. One fallow sale per season."""
    fields = _fields(plan)
    income = expense = 0
    owned, open_fields = set(), []
    for field in fields:
        uid = _owner(town, field)
        if uid == town.uid:
            open_fields.append(field)
            continue
        owned.add(uid)
        person = state.npcs.get(uid)
        if not person or not person.alive or person.settlement_id != town.uid or person.migration_uid:
            continue
        # Pay only for cultivation. The estate receives no crop or duplicated goods.
        rent = min(max(0, town.wealth), 4, _standing(state, field))
        if rent:
            town.wealth -= rent
            person.wealth += rent
            expense += rent
            record_work_trade(state, person, minute, "rent_received", rent, {})
    if len(open_fields) < 2 or not farmers or town.food_stress >= 40:
        return income, expense
    reserved = _reserved(state, town.uid)
    for field in sorted(open_fields, key=lambda p: (_value(p), p.uid)):
        if not reserved.isdisjoint(field.cells) or _standing(state, field):
            continue
        price = _value(field)
        buyers = [n for n in farmers if n.uid not in owned and n.wealth >= price + 20
                  and not n.migration_uid and not getattr(state.households.get(n.family_uid), "food_shortage", 0)]
        if not buyers:
            break
        winner = min(buyers, key=lambda n: (-n.skills.get("farming", 0), -n.wealth, n.uid))
        winner.wealth -= price
        town.wealth += price
        town.property_owners[field.uid] = winner.uid
        record_work_trade(state, winner, minute, "field_purchase", price, {})
        income += price
        break
    return income, expense
