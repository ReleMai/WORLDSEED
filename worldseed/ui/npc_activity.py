"""Observational labels for the task an actor is executing right now."""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from worldseed.systems.illumination import indoor_actor_visible, indoor_sources, interior_ambient
from worldseed.systems.npc_schedule import schedule_at, schedule_rows


def schedule_label(npc, seed: bytes, minute: int) -> str:
    """Read the current personal block without updating the actor's routine."""
    block = schedule_at(npc, seed, minute)
    start = f'{block.start_minute // 60:02d}:{block.start_minute % 60:02d}'
    end = f'{block.end_minute // 60:02d}:{block.end_minute % 60:02d}'
    return f'{start}–{end} | {block.label}'


def timeline_rows(npc, seed: bytes) -> list[tuple[str, str]]:
    """Expose the same deterministic daily timeline consumed by simulation."""
    return schedule_rows(npc, seed)


_ACTIONS = {
    'market_shift': 'Sorting market goods',
    'hired_shift': 'Working a paid shift',
    'tend_livestock': 'Tending animals', 'oven_duty': 'Tending the oven',
    'butcher_duty': 'Preparing cuts', 'market_duty': 'Tending shop',
    'clinic_duty': 'On clinic duty', 'kitchen_duty': 'On kitchen duty',
    'commerce_buy': 'Buying supplies', 'commerce_pickup': 'Collecting surplus',
    'commerce_sell': 'Selling goods', 'commerce_return': 'Returning goods',
    'profession_deposit': 'Storing goods', 'profession_withdraw': 'Collecting supplies',
    'mining_deposit': 'Storing ore', 'mine_extract': 'Mining',
    'farm_plant': 'Planting', 'farm_harvest': 'Harvesting', 'farm_tend': 'Tending',
    'farm_inspect': 'Checking crops', 'farm_weed': 'Pulling weeds', 'farm_trap': 'Clearing vermin', 'hunt_game': 'Hunting',
    'gather_herbs': 'Gathering herbs', 'gather_fiber': 'Stripping stems', 'fishing': 'Fishing',
    'dig_clay': 'Digging clay', 'farmer_work': 'Saving seed', 'scholar_work': 'Making parchment',
    'fell_tree': 'Felling a tree', 'draw_well_water': 'Drawing water',
    'drink_well': 'Drinking at the well', 'drink_freshwater': 'Drinking freshwater',
    'household_take_food': 'Taking food from the pantry', 'household_pickup': 'Collecting provisions',
    'household_dropoff': 'Putting away supplies',
    'smith_heat': 'Heating metal', 'smith_shape': 'Shaping metal',
    'stack_wood': 'Covering the charcoal stack', 'shovel_charcoal': 'Shoveling charcoal',
    'salvage_materials': 'Salvaging', 'territory_guard': 'Patrolling',
    'answer_door': 'Answering door', 'guard': 'Guarding', 'socialize': 'Talking',
    'eat': 'Eating', 'heal': 'Recovering', 'learn': 'Studying', 'rest': 'Resting',
    'worship': 'Worshipping', 'work': 'Working', 'drink': 'Drink',
}
_HAULING = {'commerce_sell', 'commerce_return', 'profession_deposit', 'mining_deposit', 'household_dropoff'}


def activity_label(npc) -> str:
    """Only describe the current step. An old goal alone is not evidence of work."""
    task = npc.tasks[0] if npc.tasks else {}
    kind = task.get('kind')
    if kind == 'move':
        if task.get('_route_failures'):return 'Route blocked — retrying'
        if task.get('_yield_until'):return 'Giving way'
        if task.get('departure'):return 'Meeting family for departure'
        if task.get('hired_by'):return 'To a paid shift'
        if task.get('storage_task'):return 'To storage'
        if task.get('commerce_task'):return 'To market'
        if task.get('water_use') == 'field' and npc.inventory.get('core:clean_water', 0):
            return 'Hauling water to the field'
        if task.get('water_use'):return 'Fetching water'
        if task.get('interior_home_door_uid'):return 'Heading home'
        if task.get('farm_action'):return 'To the field'
        if task.get('reservation_uid'):return 'To work'
        return 'Walking — work' if npc.goal == 'work' else 'Walking'
    if kind == 'social':return 'Talking'
    if kind == 'wait':
        if task.get('reason') == 'water':return 'Waiting for water'
        return 'Waiting for work' if task.get('reason') == 'work' else 'Waiting'
    if kind == 'mining_transition':return 'Entering mine' if task.get('target_z') else 'Leaving mine'
    if kind == 'activity' or kind == 'perform':
        if task.get('water_use') == 'field' and npc.inventory.get('core:clean_water', 0):
            return 'Irrigating'
        default = 'Working' if kind == 'activity' else 'Busy'
        if task.get('on_complete') == 'profession_process':
            default = 'Crafting'
        return _ACTIONS.get(task.get('action'), default)
    return 'Awaiting supplies' if npc.routine_phase == 'waiting_for_supplies' else 'Idle'


def in_sight(sim, npc) -> bool:
    """Use the same current sight, floor and wall checks as the live scene."""
    if not npc.alive or npc.hp <= 0:
        return False
    occupants = sim.state.interior_actors
    viewer, actor = occupants.get('player'), occupants.get(npc.uid)
    if viewer or actor:
        if not viewer or not actor or actor.space_id != viewer.space_id:
            return False
        plan = sim.state.interiors.get(viewer.space_id)
        if not plan:return False
        minute = getattr(getattr(sim, 'clock', None), 'minute', sim.state.clock_minute)
        ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
        from worldseed.systems.workroom_doors import sight_plan
        return indoor_actor_visible(sight_plan(sim,plan), viewer.x, viewer.y, actor.x, actor.y, minute,
                                    ambient_light=ambient,sources=indoor_sources(plan,sim))
    if f'{npc.x},{npc.y},{npc.z}' not in getattr(sim, 'visible_tiles_set', ()):
        return False
    physical = sim.settlement_physicalization
    pos = WorldPos(npc.x, npc.y, npc.z)
    cell = physical.cell_at(pos)
    return not (physical.shell_at(pos) or (cell and (cell.room_id or cell.roof_piece_id)))


@dataclass(frozen=True, slots=True)
class ActivityView:
    label: str
    rows: tuple[tuple[str, str], ...] = ()

    @property
    def brief(self):
        return ' · '.join([self.label, *(value for _, value in self.rows)])


def _cargo(npc, transfer, registry):
    """A requested transfer is only cargo once the worker has picked it up."""
    if transfer.get('action') not in _HAULING:
        return ''
    items = transfer.get('items', ())
    stacks = []
    for iid in sorted(items):
        count = int(npc.inventory.get(iid, 0))
        if isinstance(items, dict):
            count = min(count, int(items[iid]))
        if count > 0 and iid in registry.items:
            stacks.append(f'{registry.items[iid].name} ×{count}')
    return ', '.join(stacks)


def current_activity(sim, npc) -> ActivityView:
    """Read a known person's present work without advancing their reservation."""
    if npc.uid not in sim.state.introduced_npcs or npc.uid not in sim.state.discovered_npcs:
        return ActivityView('Unknown')
    if not in_sight(sim, npc):
        # Older profile callers without a live world retain basic labels only.
        return ActivityView('Out of sight' if hasattr(sim, 'visible_tiles_set') else activity_label(npc))
    task = npc.tasks[0] if npc.tasks else {}
    actor = sim.state.interior_actors.get(npc.uid)
    if actor and actor.action == 'mayor_count':
        town = sim.state.settlements.get(npc.settlement_id)
        return ActivityView('Counting the town treasury', (('Balance', f'{town.wealth} copper'),) if town else ())
    if actor and actor.action == 'mayor_write':
        partner = sim.state.settlements.get(npc.backstory.get('letter_to'))
        if partner:
            for note in sim.state.freight_orders.values():
                if note.requester_uid == npc.uid and note.status == 'open' and note.created//1440 == sim.state.clock_minute//1440:
                    item = sim.registry.items[note.item_id]
                    return ActivityView(f'Writing to {partner.name}', (('Request', f'{item.name} ×{note.quantity}'),))
        return ActivityView('Updating the town ledger')
    if actor and task.get('action') == 'tavern':
        return ActivityView(actor.action.capitalize())
    if actor and actor.action in {'leaving', 'using stairs'}:
        return ActivityView(actor.action.capitalize())
    if actor and not task:
        if actor.waypoints:return ActivityView('Walking')
        if actor.action in {'resting', 'relaxing', 'eating', 'arriving'}:
            return ActivityView(actor.action.capitalize())
    label = activity_label(npc)
    rows = []
    minute = sim.state.clock_minute
    started, end = task.get('started_minute', -1), task.get('complete_minute', -1)
    if task.get('kind') == 'activity':
        row = sim.state.activity_reservations.get(task.get('reservation_uid'))
        if (not row or row.actor_uid != npc.uid or row.status not in {'active', 'reserved'}
                or 0 <= row.expires_minute < minute):
            return ActivityView('Waiting')
        if row.status == 'reserved' or row.started_minute < 0:
            return ActivityView('Getting ready')
        started, end = row.started_minute, row.started_minute + row.duration_minutes
        crop = sim.registry.crops.get(task.get('crop_id'))
        if crop:
            rows.append(('Crop', crop.name))
        elif task.get('on_complete') == 'profession_process':
            process = sim.registry.settlement_processes.get(task.get('process_id'))
            if process:
                products = [sim.registry.items[iid].name for iid in sorted(process.outputs)
                            if iid in sim.registry.items]
                if products:rows.append(('Making', ', '.join(products)))
    elif task.get('kind') in {'move', 'perform'}:
        transfer = npc.tasks[1] if task['kind'] == 'move' and len(npc.tasks)>1 else task
        cargo = _cargo(npc, transfer, sim.registry)
        if task.get('water_use') == 'field' and npc.inventory.get('core:clean_water', 0):
            cargo = f"{sim.registry.items['core:clean_water'].name} ×{npc.inventory['core:clean_water']}"
        if cargo:rows.append(('Carrying',cargo))
    if 0 <= started <= minute and end > started:
        rows.append(('Progress', f'{end-minute} min left' if end > minute else 'Finishing'))
    return ActivityView(label, tuple(rows))


def possessions_rows(npc, registry) -> list[tuple[str, str]]:
    """Equipment references carried items; it is never extra inventory."""
    rows = [('Carried cash', f'{int(npc.wealth)}c')]
    # Equipment is a reference into the same stacks.
    load = [(registry.items[i], q) for i,q in npc.inventory.items() if q>0 and i in registry.items]
    if load:
        mass = sum(item.mass_g*q for item,q in load)
        volume = sum(item.volume_ml*q for item,q in load)
        rows.append(('Carried goods', f'{mass/1000:.2f} kg · {volume/1000:.2f} L including gear'))
    equipment = getattr(npc, 'equipment', {})
    for slot, item_id in sorted(equipment.items()):
        item = registry.items.get(item_id)
        if item is not None and npc.inventory.get(item_id, 0) > 0:
            rows.append((slot.replace('_', ' ').title(), item.name))
    for item_id, quantity in sorted(npc.inventory.items()):
        if int(quantity) <= 0:
            continue
        item = registry.items.get(item_id)
        rows.append((item.name if item else 'Unidentified item', str(int(quantity))))
    if not npc.inventory:
        rows.append(('Pack', 'Empty'))
    return rows
