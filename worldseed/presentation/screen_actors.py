"""Software renderer adapter for the same models and planted gait as OpenGL."""
from dataclasses import replace
from time import monotonic

from .actor_poses import Gait
from .animal_models import AnimalLook, animal_size, animal_surface
from .character_models import model_surface


def posed_actors(term, space, current):
    if getattr(term,'_reduced_motion',False):
        return {uid:look for uid,(_,look) in current.items()}
    now = monotonic()
    pg = term.pg
    gait = getattr(term,'_actor_gait',None)
    if gait is None:
        term._actor_gait = gait = Gait()
    gait.sample(space,((uid,foot,look.pose,uid=='player') for uid,(foot,look) in current.items()),
                now, sprint=pg.get_init() and bool(pg.key.get_mods() & pg.KMOD_SHIFT))
    return {uid:replace(look,pose=gait.pose(uid,look.pose,now,keep_heading=isinstance(space,str)))
            for uid,(_,look) in current.items()}


def paint_actor(term, look, x, y, tile, *, shadow=True):
    pg = term.pg
    if isinstance(look,AnimalLook):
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
    term.screen.blit(image,image.get_rect(midbottom=(x,y)))
