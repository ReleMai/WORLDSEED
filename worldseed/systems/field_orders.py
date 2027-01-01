"""Ephemeral crop orders. Only movement and normal field commands commit work."""
from worldseed.core.coords import WorldPos
from worldseed.sim.commands import HarvestCommand, WeedCommand
from . import harvest_rights, land_titles
from .state import pos_key


MAX_PLOTS = 512
MAX_SIDE = 32


def rank(x, y, points):
    """Integer walking priority. Stable ties keep selection order."""
    return [3*max(abs(px-x),abs(py-y)) + min(abs(px-x),abs(py-y)) for px,py in points]


def eligible(sim, plot, action):
    if action == 'harvest':
        return plot.mature and plot.health > 0 and harvest_rights.permission(sim, plot)[0] != 'theft'
    if action == 'weed':
        return plot.weeds > 0 and land_titles.player_work_allowed(sim, WorldPos(plot.x, plot.y, plot.z))
    return False


def select(sim, first, last, action):
    """Only touch the highlighted area of the current view. No discovery."""
    x0, x1 = sorted((first[0], last[0]))
    y0, y1 = sorted((first[1], last[1]))
    if x1-x0 >= MAX_SIDE or y1-y0 >= MAX_SIDE:
        return None
    chosen, skipped = {}, 0
    visible = sim.visible_tiles_set
    for y in range(y0, y1+1):
        for x in range(x0, x1+1):
            key = pos_key(x,y,sim.player_pos.z)
            if key not in visible:
                continue
            plot = sim.state.crops.get(key)
            if plot is None:
                continue
            if not eligible(sim, plot, action):
                skipped += 1
                continue
            chosen[x,y] = plot
            if len(chosen) > MAX_PLOTS:
                return None
    return chosen, skipped


def execute(sim, actor, action, chosen, walk, cancel):
    """One visit per selected plant. Never transfer permission to a replacement."""
    if action not in ('weed','harvest') or not 0 < len(chosen) <= MAX_PLOTS:
        return 'Select a smaller area with eligible plants.'
    pending = dict(chosen)
    z = sim.player_pos.z
    start = sim.clock.minute
    completed = 0
    problem = ''
    while pending:
        if sim.combat_active() or sim.interiors.player_presence() or sim.player_pos.z != z:
            problem = 'Work interrupted.'
            break
        if cancel():
            problem = 'Stopped.'
            break
        choices = list(pending)
        costs = rank(sim.player_pos.x,sim.player_pos.y,choices)
        x,y = choices[min(range(len(choices)), key=costs.__getitem__)]
        plant = pending.pop((x,y))
        key = pos_key(x,y,z)
        target = WorldPos(x,y,z)
        def current():
            return (key in sim.visible_tiles_set and sim.state.crops.get(key) is plant
                    and eligible(sim, plant, action))
        if not current():
            continue
        if sim.player_pos != target:
            _, problem = walk(sim,actor,target,landing=target)
            if problem or sim.player_pos != target:
                problem = problem or 'Path blocked.'
                break
        if sim.combat_active() or cancel():
            problem = 'Stopped before working.'
            break
        if not current():
            continue
        minute = sim.clock.minute
        sim.execute((HarvestCommand if action == 'harvest' else WeedCommand)(actor))
        if sim.clock.minute == minute:
            problem = sim.log[-1].message if sim.log else 'Cannot work here.'
            break
        completed += 1
    verb = 'Harvested' if action == 'harvest' else 'Weeded'
    return f'{verb} {completed}/{len(chosen)} · {sim.clock.minute-start} min. {problem}'.rstrip()
