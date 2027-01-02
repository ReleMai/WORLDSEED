"""A soft carrying limit. Overloaded players can always walk back to storage."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PackLoad:
    mass: int
    volume: int
    mass_limit: int
    volume_limit: int

    @property
    def extra_stamina(self):
        # One extra point per started half load, using the tighter constraint.
        return min(4, max(0, (2*self.mass-1)//self.mass_limit-1,
                          (2*self.volume-1)//self.volume_limit-1))


def player_load(state, registry, inventory):
    from worldseed.systems.metabolism import attribute_penalty
    strength = max(0, getattr(state,"player_attributes",{}).get("strength", 5)
                   - attribute_penalty(state,"strength"))
    mass = volume = 0
    if getattr(state, "cargo", None):
        from .cargo_state import held
        from .cargo_rules import measure
        if load := held(state):
            mass, volume = measure(registry, load)
    if getattr(state, "carried_carcass", None):
        from worldseed.systems.fieldcraft import body_mass
        mass = body_mass(state.carried_carcass, registry)
        volume = mass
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
    for iid in state.player_equipment.values():
        if iid in registry.items:
            mass += registry.items[iid].mass_g
    from .field_traits import ranks
    rank=ranks(state,"athletics")
    capacity=12000 + 2000*strength + 500*rank("load")
    room=36000 + 1000*rank("space")
    if getattr(state,"carried_carcass",None): capacity+=1000*rank("frame")
    if state.player_equipment.get("body"): capacity+=400*rank("strap")
    if not (getattr(state,"player_readied_weapon","") or state.player_equipment.get("hand") or state.player_equipment.get("offhand")):
        room+=500*rank("sling")
    return PackLoad(mass, volume, capacity, room)
