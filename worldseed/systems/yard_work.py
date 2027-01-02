"""Local yard interactions use the real fixture, recipe and settlement stocks."""
from worldseed.config import MINUTES_PER_ACTION
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems.state import pos_key

BARREL = 'core:water_barrel_piece'
BLOCK = 'core:chopping_block_piece'
PILES = ('core:woodpile_piece', 'core:dev43_timber_stack_piece')
SPLIT = 'core:craft_split_sound_wood'
WATER = 'core:clean_water'
WOOD = 'core:wood'

DRILLS = {"core:training_dummy":"melee", "core:archery_target":"archery"}

LABELS = {
    "core:training_dummy": "Practice strikes · 10 min · 8 stamina",
    "core:archery_target": "Practice bow form · 10 min · 8 stamina",
    BARREL: 'Drink from barrel · 1 town water',
    BLOCK: 'Split sound wood · 1 wood',
    **{pile:'Donate 1 wood to town stores' for pile in PILES},
}


def details(piece):
    if piece.id in DRILLS:
        return ["Practice "+DRILLS[piece.id]+" technique alongside the town watch.",
                "A dry drill costs eight stamina and uses no ammunition."]
    if piece.id == BARREL:
        return ['Residents and travelers drink here. Each serving consumes one clean water from town stores.',
                'Farmers replenish those stores at wells. The barrel does not improve cooking.']
    if piece.id == BLOCK:
        return ['Requires the Split Sound Wood recipe and its usual tools.',
                f'Adjacent wood splitting gains +{piece.work_bonus} speed points before rounding and the minimum work time.']
    if piece.id in PILES:
        return ['Leave wood here to supply the town. Workers can draw on the same stock.',
                'This contribution is permanent. Private workshop chests remain separate.']
    return []


def exposed(sim, pos):
    if pos.z or pos_key(pos.x,pos.y,0) not in sim.visible_tiles_set:
        return None
    authority = sim.settlement_physicalization
    cell = authority.cell_at(pos)
    if not cell or authority.shell_at(pos):
        return None
    if cell.structure_id and getattr(authority.structure_by_id(cell.structure_id),'destroyed',False):
        return None
    return authority.piece_def_at(pos)


def adjacent_bonus(sim):
    if sim.interiors.player_presence() or sim.player_pos.z:
        return 0
    for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)):
        piece = exposed(sim, sim.player_pos.moved(dx,dy))
        if piece and piece.id == BLOCK:
            return piece.work_bonus
    return 0


def drink(town):
    if not town or town.stocks.get(WATER,0) < 1:
        return False
    town.stocks[WATER] -= 1
    return True


def use(sim, cmd):
    p, target = sim.player_pos, cmd.target
    if (cmd.actor != sim.player_id or sim.interiors.player_presence() or sim.combat_active()
            or p.z != target.z or abs(p.x-target.x)+abs(p.y-target.y) != 1):
        return 0, 'Stand beside the object to use it.'
    piece = exposed(sim,target)
    if not piece or piece.id != cmd.piece_id:
        return 0, 'That yard fixture is no longer here.'
    cell = sim.settlement_physicalization.cell_at(target)
    town = sim.state.settlements.get(cell.settlement_id)
    if not town:
        return 0, 'These stores have no settlement.'
    if piece.id in DRILLS:
        from .skills import practice
        vitals = sim.entities.get(sim.player_id, Vitals)
        from .pack_load import stamina_cost
        cost = stamina_cost(sim.state,8)
        if vitals.stamina < cost or vitals.hp <= 0:
            return 0, "Rest before attempting a drill."
        vitals.stamina -= cost
        skill = DRILLS[piece.id]
        practice(sim,skill,4)
        return 10, "You practice "+skill+" technique in the training yard."
    if piece.id == BARREL:
        vitals = sim.entities.get(cmd.actor,Vitals)
        if vitals.thirst <= 0:
            return 0, 'You are already hydrated.'
        if not drink(town):
            return 0, 'The town has no clean water left in storage.'
        vitals.thirst = max(0,vitals.thirst - 55)
        return MINUTES_PER_ACTION, 'You drink one serving of town water.'
    if piece.id in PILES:
        inv = sim.entities.get(cmd.actor,Inventory)
        if inv.count(WOOD) < 1:
            return 0, 'Bring one wood to contribute.'
        inv.remove(WOOD,1)
        town.stocks[WOOD] = town.stocks.get(WOOD,0) + 1
        from .meal_quality import move
        move(sim.state, {WOOD:1}, "player", cell.settlement_id)
        return MINUTES_PER_ACTION, 'You leave one wood for the town.'
    return 0, 'That fixture has no store.'
