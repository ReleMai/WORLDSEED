"""Clock-based fuel for constructed stations and temporary hand torches."""
from array import array
from functools import lru_cache

from worldseed.core.daylight import fuel_levels
from worldseed.systems.state import pos_key

CAPACITY = 360
WOOD = 120
TORCH = 90
EMBERS = 12
STATIONS = frozenset(('core:campfire','core:forge','core:stone_hearth','core:bakery_oven'))


def remaining(station, minute):
    expiry = getattr(station,'fuel_until',None)
    return CAPACITY if expiry is None else min(CAPACITY,expiry-minute)


@lru_cache(maxsize=640)
def brightness(left, capacity=CAPACITY):
    """Thousandths of full light. Burning, dying coals, then darkness."""
    return fuel_levels(array('i',(min(capacity,max(-EMBERS,left)),capacity,EMBERS)))[0]


def free_hand(state, registry):
    from .gear_slots import in_hand
    item = registry.items.get(in_hand(state))
    return not (state.player_equipment.get('offhand') or (item and item.two_handed)
                or getattr(state,'carried_carcass',None))


def tend(sim, command):
    from worldseed.entities.components import Inventory
    now, state = sim.clock.minute, sim.state
    if command.actor != sim.player_id or sim.interiors.player_presence() is not None:
        return False, 'Tend fires outside.'
    inv = sim.entities.get(command.actor, Inventory)
    if command.operation == 'snuff':
        if state.player_torch_until <= now:
            return False, 'Your torch is already out.'
        state.player_torch_until = 0
        return True, 'You stamp out the torch.'
    if command.operation == 'torch':
        if state.player_torch_until > now:
            return False, 'Your torch is already lit.'
        if not free_hand(state, sim.registry):
            return False, 'Free your off hand before lighting a torch.'
        if not inv.consume({'core:wood':1,'core:brush':1}):
            return False, 'A torch needs one wood and one brush.'
        state.player_torch_until = now + TORCH + 1
        return True, 'You light a torch. It will burn for 90 minutes.'
    if command.operation != 'wood':
        return False, 'Unknown fire action.'
    p = sim.player_pos
    key = pos_key(command.x,command.y,command.z)
    station = state.structures.get(key)
    if (not station or station.condition <= 0 or station.structure_id not in STATIONS
            or (station.x,station.y,station.z)!=(command.x,command.y,command.z)
            or p.z != station.z or abs(p.x-station.x)+abs(p.y-station.y)>1
            or ((p.x,p.y)!=(station.x,station.y) and key not in sim.visible_tiles_set)):
        return False, 'Stand beside a visible fire to feed it.'
    if sim.building.wet_station(station, now):
        return False, 'The fire is too wet. Cover it or wait for the rain to ease.'
    left = max(0, remaining(station,now))
    if left >= CAPACITY:
        return False, 'The fire is fully fueled.'
    if not inv.consume({'core:wood':1}):
        return False, 'You need one wood to feed the fire.'
    total = min(CAPACITY,left+WOOD)
    station.fuel_until = now+1+total
    name = sim.registry.structures[station.structure_id].name.lower()
    verb = 'feed' if left else 'relight'
    return True, f'You {verb} the {name}. {total} minutes of fuel remain.'
