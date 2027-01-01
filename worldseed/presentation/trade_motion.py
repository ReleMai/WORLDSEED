"""Resolve visible work from an existing order, tool or occupied station."""
from .actor_poses import Pose, heading
from worldseed.systems.state import pos_key


CYCLES = {
    'tend_livestock': 1.6, 'feed_livestock': 1.5, 'water_livestock': 1.8,
    'lead_livestock': 1.35, 'milk': 1.2, 'shear': 1.0, 'pray': 2.8,
    'saw': .94, 'plane': 1.1, 'weave': 1.4, 'sew': 1.12, 'tan': 1.3,
    'grind': 1.12, 'smelt': 1.8, 'brew': 1.65, 'pump': 1.3, 'survey': 1.9,
    'bandage': 1.4, 'kneel': 1.6, 'sit': 2.4, 'write': 1.34, 'trade': 1.6,
    'mourn': 3.1, 'warm': 2.0, 'eat_meal': 1.7,
}
SAWS = ('core:tensioned_timber_saw', 'core:metal_frame_saw')
WORK_SURFACES = {'plane': 'core:workbench', 'weave': 'core:loom'}
_NEARBY = sorted(((x,y) for x in range(-2,3) for y in range(-2,3) if x or y),
                 key=lambda p: p[0]**2+p[1]**2)
_STATION = {
    'core:loom': 'weave', 'core:tanning_frame': 'tan', 'core:millstone': 'grind',
    'core:brewery_vat': 'brew', 'core:butcher_table': 'cut', 'core:bakery_oven': 'cook',
}
_PROCESS = {
    'core:iron_smelt': 'smelt', 'core:woodcraft': 'plane', 'core:grain_milling': 'grind',
    'core:bread_baking': 'cook', 'core:butcher_portions': 'cut', 'core:cloth_weaving': 'weave',
    'core:leather_tanning': 'tan', 'core:small_ale_brewing': 'brew', 'core:fish_smoking': 'cook',
}


def recipe_motion(recipe):
    tools = getattr(recipe, 'tool_qualities', {})
    if 'sew' in tools:
        return 'sew'
    if 'crush' in tools:
        return 'grind'
    rid = getattr(recipe, 'id', '')
    if rid in ('core:iron_bloom', 'core:copper_ingot', 'core:craft_smelt_sorted_iron_fragments',
               'core:craft_smelt_selected_copper_granules'):
        return 'smelt'
    if rid == 'core:craft_planed_board':
        return 'plane'
    if recipe.station == 'core:campfire' and getattr(recipe, 'skill', '') == 'cooking':
        return 'cook'
    return _STATION.get(recipe.station)


def process_motion(registry, process):
    if process in _PROCESS:
        return _PROCESS[process]
    order = getattr(registry, 'settlement_processes', {}).get(process)
    if order and order.recipe_id:
        recipe = registry.recipes.get(order.recipe_id)
        if recipe:
            return recipe_motion(recipe)


def shift_motion(state, registry):
    job = getattr(state, 'player_employment', {})
    role = job.get('specialty')
    if role == 'artisan':
        return process_motion(registry, job.get('process')) or 'craft'
    return {'pump engineer': 'pump', 'shipwright': 'build', 'freight handler': 'carry',
            'field hand': 'gather'}.get(role, 'work')


def seated(sim, uid):
    from worldseed.systems.interior_furnishing import furniture_base_piece
    plan = sim.interiors.current_plan()
    if plan:
        piece = next((row.piece_id for row in plan.furniture if row.uid == uid), None)
        if piece:
            return furniture_base_piece(piece) in ('core:chair_piece', 'core:bench_piece', 'core:stool_piece')
    return False


def station_heading(sim, origin, action):
    """Aim at a nearby public work surface, never across an unseen wall."""
    from worldseed.core.coords import WorldPos
    from worldseed.systems.workshops import STATION_PIECE_ALIASES, station_type

    wanted = WORK_SURFACES[action]
    actor = sim.state.interior_actors.get('player')
    if actor:
        plan = sim.interiors.current_plan()
        if not plan:
            return None
        candidates = ((f.x+f.w//2-actor.x, f.y+f.h//2-actor.y)
                      for f in plan.furniture if STATION_PIECE_ALIASES.get(f.piece_id) == wanted
                      and sim.interiors.furniture_use_status(f.uid) == 'available')
        nearest = min(candidates, key=lambda p: p[0]**2+p[1]**2, default=None)
        return heading(*nearest) if nearest and any(nearest) else None
    if not origin:
        return None
    x, y, z = origin
    overlay = getattr(sim, 'settlement_physicalization', None)
    # Match the two-cell crafting reach with fixed point queries, nearest first.
    for dx, dy in _NEARBY:
        key = pos_key(x+dx,y+dy,z)
        if key not in sim.visible_tiles_set:
            continue
        item = sim.state.structures.get(key)
        if item and item.condition > 0 and station_type(item.structure_id) == wanted:
            return heading(dx, dy)
        if overlay and z == 0:
            cell = overlay.cell_at(WorldPos(x+dx,y+dy,z))
            if cell and any(STATION_PIECE_ALIASES.get(piece) == wanted
                            for piece in (cell.fixture_piece_id, cell.structure_piece_id)):
                return heading(dx, dy)


def fireside(sim, origin):
    """Inspect only the four neighbouring outdoor cells already in sight."""
    if not origin or 'player' in getattr(sim.state, 'interior_actors', {}):
        return None
    x,y,z = origin
    for dx,dy in ((0,1),(1,0),(0,-1),(-1,0)):
        cell = pos_key(x+dx,y+dy,z)
        if cell in getattr(sim, 'visible_tiles_set', ()):
            obj = sim.state.structures.get(cell)
            if obj and obj.structure_id == 'core:campfire' and obj.condition > 0:
                return dx,dy


def pen_pose(sim, npc, task, row, facing, minute):
    """Show product collection only on a supplied visit to an eligible animal.

    A trough shift alone grants neither a product nor an animal target. Read
    only immediate neighbours, with the same priority as outdoor_trades._tend.
    """
    neutral = Pose(*facing, 'tend_livestock')
    pen = row.metadata.get('pen_id')
    if (not pen or row.phase != 'husbandry' or task.get('on_complete') != 'profession_outdoor'
            or task.get('process_id') != 'core:livestock_husbandry'
            or (npc.x,npc.y,npc.z) != (row.use_x,row.use_y,0)):
        return neutral
    proc = sim.registry.settlement_processes.get(task['process_id'])
    if not proc or any(npc.inventory.get(i,0) < n for i,n in proc.inputs.items()):
        return neutral
    x,y = npc.x,npc.y
    nearby = getattr(sim.state.creatures, 'near_rect', None)
    if not nearby:
        return neutral
    visible = getattr(sim, 'visible_tiles_set', ())
    eligible = (a for a in nearby(x-1,y-1,x+1,y+1,0)
                if abs(a.x-x)+abs(a.y-y) == 1 and pos_key(a.x,a.y,0) in visible
                and a.domestic and a.hp > 0 and a.pen_id == pen and a.settlement_id == row.settlement_id)
    animal = min(eligible, key=lambda a: (a.last_product_day, -a.hunger, a.uid), default=None)
    if not animal:
        return neutral
    action = 'tend_livestock'
    if animal.hunger > 50:
        action = 'feed_livestock'
    elif animal.thirst > 50:
        action = 'water_livestock'
    elif animal.last_product_day < minute//1440:
        if animal.species_id == 'core:cow':
            action = 'milk'
        elif animal.species_id == 'core:sheep' and npc.inventory.get('core:bone_hand_shears'):
            action = 'shear'
    return Pose(animal.x-x,animal.y-y,action)
