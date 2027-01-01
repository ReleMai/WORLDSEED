"""Software renderer adapter for the same models and planted gait as OpenGL."""
from dataclasses import replace
from time import monotonic

from .actor_poses import Gait
from .animal_models import AnimalLook, animal_size, animal_surface
from .character_models import model_surface
from .caravan_art import CaravanLook, caravan_surface


def posed_actors(term, space, current, *, sim=None):
    # A label-only clock can display a room, but cannot date a recent death.
    if sim and (minute := getattr(sim.clock, 'minute', None)) is not None:
        from .human_actions import mourners
        mourners(current, sim.state, minute, indoor=isinstance(space, str))
    if 'player' in current:
        term._visible_hand = dict(current['player'][1].gear).get('hand', '')
        term._visible_hand_material = current['player'][1].material()
    if getattr(term,'_reduced_motion',False):
        term._actor_gait = None
        result = {uid:look for uid,(_,look) in current.items()}
        if 'player' in result and getattr(term,'_gesture',None):
            look = result['player']
            result['player'] = replace(look,pose=term._gesture_pose(look.pose))
        return result
    now = monotonic()
    pg = term.pg
    gait = getattr(term,'_actor_gait',None)
    if gait is None:
        term._actor_gait = gait = Gait()
    gait.sample(space,((uid,foot,look.pose,uid=='player') for uid,(foot,look) in current.items()),
                now, sprint=pg.get_init() and bool(pg.key.get_mods() & pg.KMOD_SHIFT))
    from .work_motion import instant_poses
    instant = instant_poses(term, gait, 'player', '' if isinstance(space, str) else 'npc:', now)
    result = {}
    for uid,(_,look) in current.items():
        if uid == 'player' and getattr(term,'_gesture',None) and uid not in gait.transitions:
            pose = term._gesture_pose(look.pose)
        elif uid in instant and look.pose.action != 'swim':
            pose = instant[uid]
        else:
            pose = gait.pose(uid,look.pose,now,keep_heading=isinstance(space,str))
        result[uid] = replace(look,pose=pose)
    return result


def paint_actor(term, look, x, y, tile, *, shadow=True):
    pg = term.pg
    if isinstance(look,CaravanLook):
        size=tuple(max(1,round(d*tile)) for d in look.size)
        image=pg.transform.smoothscale(caravan_surface(pg,look),size)
        width=round(size[0]*(.55 if look.kind in ('ox','wagon') else .4))
    elif isinstance(look,AnimalLook):
        size = tuple(max(1,round(d*tile)) for d in animal_size(look))
        image = pg.transform.smoothscale(animal_surface(pg,look),size)
        width = round(size[0]*.7)
    else:
        image = model_surface(pg,look,round(1.55*tile))
        width = round((1.3 if look.pose.action in ('dead','sleep') else .6)*tile)
    if shadow:
        pad = pg.Surface((max(1,width),max(2,round(tile*.18))),pg.SRCALPHA)
        pg.draw.ellipse(pad,(15,17,24,88),pad.get_rect())
        term.screen.blit(pad,pad.get_rect(center=(x,y)))
    rect = image.get_rect(midbottom=(x,y))
    term.screen.blit(image,rect)
    return image,rect
