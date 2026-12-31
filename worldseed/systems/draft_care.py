"""Local livestock hire, inspection, provisioning and return through Hands & cargo."""
from worldseed.entities.components import Inventory
from .artifacts import available_inventory_quantity
from . import draft_teams as draft, stolen_goods
from .cargo_state import loads
from .water_pails import EMPTY, FULL


def report(state, registry, cart):
    ox = state.draft_animals[cart.draft_uid]
    weight = draft.mass(state, registry, cart)
    limit = draft.capacity(ox, cart.work)
    energy = draft.remaining(ox, cart.work)
    pace = draft.pace(state, cart, weight)
    condition = f"{pace}% pace" if pace else "Needs rest, care or unloading"
    return (f"{ox.name} · {draft.PROFILES[ox.species_id].title} · {weight/1000:g}/{limit//1000} kg · {condition} · "
            f"Stamina {energy}/85 · Hunger {ox.hunger} · Thirst {ox.thirst} · "
            f"{cart.distance} cells hauled")


def local_market(sim):
    from .hauling import at_market
    state = sim.state
    # A local market must have been visited. Check activated settlements
    # only, even in a save with many distant herds.
    active = getattr(getattr(sim, "settlement_physicalization", None), "active_settlement_ids", ())
    ids = active or state.visited_settlements
    return next((t for uid in sorted(ids) if (t := state.settlements.get(uid))
                 and any(s in draft.PROFILES for s in t.livestock_species_ids)
                 and at_market(sim, uid)), None)


def offers(sim):
    town = local_market(sim)
    if town:
        for animal in sorted(draft.candidates(sim.state, town), key=lambda a:(a.species_id, a.uid)):
            spec = draft.PROFILES[animal.species_id]
            name = animal.name or draft._name(animal.uid, animal.species_id)
            yield animal.uid, spec.hire, f"{spec.title} {name} · {draft.capacity(animal)//1000} kg · {spec.hire}c"


def handle(sim, cart, op, target="", quote=0):
    from .hauling import at_market
    state = sim.state
    inv = sim.entities.get(sim.player_id, Inventory)

    def spare(iid):
        return available_inventory_quantity(state, inv, iid) > stolen_goods.count(state, iid)

    if cart.puller:
        return 0, "Park the cart before tending the team."
    if op == "team":
        if cart.animal or cart.z:
            return 0, "Bring a parked handcart to a livestock market."
        town = local_market(sim)
        if not town:
            return 0, "Bring a parked handcart to a market that raises draft animals."
        # A legacy command requested an ox specifically. Never silently
        # substitute another individual or change its quoted hire price.
        ox = next((a for a in draft.candidates(state, town)
                   if (a.uid == target if target else a.species_id == draft.COW)), None)
        if not ox:
            return 0, "That team is no longer available."
        price = draft.PROFILES[ox.species_id].hire
        if target and (type(quote) is not int or quote != price):
            return 0, "Check the current hire price at the market."
        if draft.mass(state, sim.registry, cart) > draft.capacity(ox):
            return 0, "Unload some freight or choose a stronger animal."
        coin = "core:copper_coin"
        if inv.count(coin) - stolen_goods.count(state, coin) < price:
            return 0, f"Hiring this animal requires {price} unmarked copper."
        if not draft.assign(state, cart, ox):
            return 0, "That animal is no longer available."
        inv.remove(coin, price)
        town.wealth += price
        return 5, f"{ox.name} takes the shafts. Six slots. Feed grain, offer water and park to rest."
    ox = state.draft_animals.get(cart.draft_uid)
    if not ox:
        return 0, "No animal is harnessed here."
    if op == "release_ox":
        home = ox.settlement_id
        if not (at_market(sim, home) if home else any(at_market(sim, uid) for uid in state.settlements)):
            return 0, "Return the hired animal at its home market."
        if len(loads(state, cart.uid)) > 3:
            return 0, "Unload down to three slots before returning this animal."
        pens = getattr(getattr(sim, "settlement_population", None), "active_pens", None)
        if not draft.release(state, cart, pens):
            return 0, "The home pen has no clear stall for this animal."
        return 5, f"{ox.name} returned to the keeper. This is now a three-slot handcart."
    if op == "feed_ox":
        if ox.hunger <= 0:
            return 0, f"{ox.name} is already full."
        grain = next((iid for iid in draft.GRAIN if spare(iid)), None)
        if not grain:
            return 0, "Bring unmarked barley, wheat or corn."
        inv.remove(grain, 1)
        ox.hunger = max(0, ox.hunger-32)
        return 3, f"Fed {ox.name} one measure of {sim.registry.items[grain].name}."
    if op == "water_ox":
        if ox.thirst <= 0:
            return 0, f"{ox.name} has already had a drink."
        if state.player_held_tool == FULL and inv.count(FULL) > stolen_goods.count(state, FULL):
            inv.remove(FULL, 1)
            inv.add(EMPTY, 1)
            state.player_held_tool = EMPTY
            ox.thirst = 0
        elif spare(draft.WATER):
            inv.remove(draft.WATER, 1)
            ox.thirst = max(0, ox.thirst-38)
        else:
            return 0, "Bring clean water or ready a filled bucket."
        return 2, f"Watered {ox.name}."
    return 0, "Unknown draft animal action."
