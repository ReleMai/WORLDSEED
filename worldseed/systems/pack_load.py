"""Admit pack transfers before ownership changes. Always allow unloading."""
from dataclasses import dataclass
from worldseed.core.pack import modifiers
from worldseed.entities.components import Inventory


@dataclass(frozen=True, slots=True)
class PackLoad:
    mass: int
    volume: int
    mass_limit: int
    volume_limit: int

    @property
    def percent(self):
        return min(200, (self.mass*100 + self.mass_limit-1)//self.mass_limit)

    @property
    def pace(self):
        return modifiers(self.percent, 5)[0] / 1000

    @property
    def band(self):
        return "Light" if self.percent <= 50 else "Medium" if self.percent < 85 else "Heavy"

    def refusal(self, delta):
        over = self.mass + delta - self.mass_limit
        if delta <= 0 or over <= 0:
            return ""
        return (f"Too heavy · {self.mass_limit/1000:g} kg limit. "
                f"Store or drop {over/1000:g} kg first.")

    @property
    def extra_stamina(self):
        # One extra point per started half load, using the tighter constraint.
        return min(4, max(0, (2*self.mass-1)//self.mass_limit-1,
                          (2*self.volume-1)//self.volume_limit-1))


def effective_attribute(state, key, default=5):
    from . import talents, workshop_perks
    from worldseed.systems.metabolism import attribute_penalty
    base = int(getattr(state, "player_attributes", {}).get(key, default))
    extra = min(3, talents.attribute_bonus(state, key) + workshop_perks.fit(state, key))
    return max(0, min(20, base + extra) - attribute_penalty(state, key))


def exertion_percent(state):
    return modifiers(0, effective_attribute(state, "endurance"))[1]


def stamina_cost(state, points):
    """Single-point actions always cost at least one. Sprint uses its own fractional accumulator."""
    return max(1, (points*exertion_percent(state)+50)//100) if points > 0 else 0


def player_load(state, registry, inventory):
    strength = effective_attribute(state, "strength")
    mass = volume = 0
    if getattr(state, "cargo", None):
        from .cargo_state import held
        from .cargo_rules import measure
        if load := held(state):
            mass, volume = measure(registry, load)
    if getattr(state, "carried_carcass", None):
        from worldseed.systems.fieldcraft import body_mass
        carcass = body_mass(state.carried_carcass, registry)
        mass += carcass
        volume += carcass
    for iid, count in inventory.items.items():
        item = registry.items.get(iid)
        if item and count > 0:
            mass += item.mass_g * count
            volume += item.volume_ml * count
    if vessel := getattr(state,"unfired_vessel",None):
        item = registry.items[vessel["id"]]
        mass += item.mass_g
        volume += item.volume_ml
    for job in getattr(inventory,"projects",{}).values():
        for iid,count in job["inputs"].items():
            item = registry.items.get(iid)
            if item:
                mass += item.mass_g * count
                volume += item.volume_ml * count
    # Worn gear leaves the pack. A readied weapon stays in its stack.
    equipment = getattr(state,"player_equipment",{})
    for iid in equipment.values():
        if iid in registry.items:
            mass += registry.items[iid].mass_g
    from .field_traits import ranks
    rank=ranks(state,"athletics")
    # At Strength 1 a new smith can still carry the 29.16 kg working kit.
    capacity=28000 + 2500*strength + 500*rank("load")
    room=36000 + 1000*rank("space")
    if getattr(state,"carried_carcass",None): capacity+=1000*rank("frame")
    if equipment.get("body"): capacity+=400*rank("strap")
    if not (getattr(state,"player_readied_weapon","") or equipment.get("hand") or equipment.get("offhand")):
        room+=500*rank("sling")
    return PackLoad(mass, volume, capacity, room)


def current(sim):
    """Preview and map clients may have no live player."""
    if not hasattr(sim,"player_id") or not hasattr(sim,"registry") or not hasattr(getattr(sim,"entities",None),"try_get"):
        return None
    inv = sim.entities.try_get(sim.player_id, Inventory)
    return player_load(sim.state, sim.registry, inv) if inv is not None else None


def check(state, registry, inventory, incoming, removed=None):
    """Reject the whole lot before debiting coins, stock or ownership metadata."""
    def weigh(goods):
        return sum(registry.items[iid].mass_g * count for iid, count in goods.items()
                   if count > 0 and iid in registry.items)
    delta = weigh(incoming) - weigh(removed or {})
    if delta <= 0:
        return ""
    return player_load(state,registry,inventory).refusal(delta)


def refusal(sim, incoming, removed=None):
    return check(sim.state, sim.registry, sim.entities.get(sim.player_id, Inventory), incoming, removed)


def trade_refusal(sim, item, quantity, copper, buying=True):
    goods, payment = {item:quantity}, {"core:copper_coin":copper}
    return refusal(sim, goods, payment) if buying else refusal(sim, payment, goods)


def fitting(sim, lots, inv):
    """Floor pickup has no quantity control. Leave overflow in its original pile."""
    load = player_load(sim.state, sim.registry, inv)
    remaining = max(0, load.mass_limit - load.mass)
    taken = {}
    for iid, count in sorted(lots.items()):
        item = sim.registry.items.get(iid)
        grams = item.mass_g if item else 0
        amount = min(count, remaining//grams) if grams else count
        if amount > 0:
            taken[iid] = amount
            remaining -= grams * amount
    return taken


def floor_pile(sim):
    """Find or create a physical pile on the player's current floor."""
    from .interior_state import InteriorPile
    from .state import GroundPile, pos_key
    if getattr(sim,"interiors",None) and (a := sim.interiors.player_presence()):
        plan = sim.interiors.current_plan()
        pile = next((p for p in plan.piles if (p.x-a.x)**2+(p.y-a.y)**2<=400**2),None)
        if pile is None:
            pile = InteriorPile(sim.state.uid('interior-pile'),a.x,a.y)
            plan.piles.append(pile)
        return pile, f'{plan.uid}:pile:{pile.uid}'
    p = sim.player_pos
    pile = sim.state.ground_piles.setdefault(pos_key(p.x,p.y,p.z), GroundPile(p.x,p.y,p.z,{}))
    return pile, f'ground:{p.x},{p.y},{p.z}'


def deliver(sim, inv, iid, count, grade=None):
    """Work already depleted a resource. Keep any unpacked yield and its grade at the player's feet."""
    from . import meal_quality
    taken = fitting(sim, {iid:count}, inv).get(iid, 0)
    if taken:
        inv.add(iid, taken)
        if grade is not None:
            meal_quality.mark(sim.state, 'player', iid, taken, grade)
    if rest := count-taken:
        pile, owner = floor_pile(sim)
        pile.items[iid] = pile.items.get(iid,0) + rest
        if grade is not None:
            meal_quality.mark(sim.state, owner, iid, rest, grade)
        sim._message(f"Too heavy · left {rest} {sim.registry.items[iid].name} at your feet.")
    return taken
