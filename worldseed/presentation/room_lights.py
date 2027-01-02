"""Room fittings and view through an admitted outside wall. No world generation."""
from functools import lru_cache

from .gl_worldspace import SpriteCommand


def lamp_style(function, floor):
    if floor or function == "residence":
        return "candle"
    if function in {"temple", "shrine", "mayoral_manor", "guildhall"}:
        return "chandelier"
    if function in {"barracks", "guard_post", "stockade", "watchtower"}:
        return "torch_post"
    if function in {"prison", "smithy"}:
        return "brazier"
    if function in {"inn", "bakery", "market"}:
        return "candelabra"
    return "sconce"


def window_views(sim, plan, viewer, admitted):
    """Only public terrain on a short clear ray can appear beyond the jamb."""
    from worldseed.core.coords import WorldPos, split_world
    if plan.function in ("prison","stockade") or plan.width < 4400:
        return ()
    physical = getattr(sim, "settlement_physicalization", None)
    if not physical or not hasattr(physical, "structure_by_id"):
        return ()
    site = physical.structure_by_id(plan.building_id)
    if not site or not site.footprint:
        return ()
    west = min(x for x,y in site.footprint)
    east = max(x for x,y in site.footprint)
    result = []
    for cx in (plan.width//4, 3*plan.width//4):
        if not admitted((cx-120,250,cx+120,510)):
            continue
        wx = west + (east-west+1)*cx//plan.width
        north = min((y for x,y in site.footprint if x == wx), default=None)
        if north is None or (wx,north) == site.entrance:
            continue
        # Project the two jambs out from the viewer. An oblique view shows
        # a different strip of road as the player crosses the room.
        cells = []
        opaque = set()
        for row in (2,1,0):
            depth = (3-row)*1000/max(650,viewer.y)
            for col in range(5):
                offset = (col-2)*300
                x = wx + round((offset + depth*(cx+offset-viewer.x))/1000)
                y = north - (3-row)
                if col in opaque:
                    continue
                pos = WorldPos(x,y,0)
                if physical.shell_at(pos):
                    opaque.add(col)
                    continue
                # No generator fallback. Unprepared ground and the remainder
                # of a blocked ray stay dark. Never request actors or resources.
                key,lx,ly = split_world(pos)
                chunk = sim.world.cache.peek(key)
                if chunk is None:
                    opaque.add(col)
                    continue
                street = physical.cell_at(pos)
                ground = sim.world.registry.terrain_id(chunk.get(lx,ly))
                cells.append((col,row,x,y,"street" if street and street.road_ids else ground))
        result.append((cx,tuple(cells)))
    return tuple(result)


@lru_cache(maxsize=24)
def _pane(pg, cells, brightness):
    from .gpu_scene_bridge import terrain_source
    glass = pg.Surface((80,52), pg.SRCALPHA)
    glass.fill((20,31,43))
    for col,row,x,y,terrain in cells:
        if terrain=="street":
            pg.draw.rect(glass,(168,124,87),(col*16,row*16,16,16))
            continue
        path = terrain_source(terrain,x,y)
        if path:
            tile = pg.transform.scale(pg.image.load(str(path)),(16,16))
            glass.blit(tile,(col*16,row*16))
    glass.fill((72+brightness*18,90+brightness*16,123+brightness*12), special_flags=pg.BLEND_RGB_MULT)
    pg.draw.rect(glass,(53,32,22),(0,0,80,52),4)
    pg.draw.rect(glass,(155,103,55),(2,2,76,48),1)
    pg.draw.line(glass,(56,31,16),(40,0),(40,50),3)
    pg.draw.line(glass,(56,31,16),(0,22),(80,22),2)
    pg.draw.rect(glass,(177,121,68),(0,47,80,4))
    from zlib import crc32
    rgba = pg.image.tobytes(glass,"RGBA")
    return ("room-glass-"+str(crc32(rgba)),1,rgba,80,52)


def panes(scene, materials, project):
    for cx,cells in scene.windows:
        bounds = project((cx-980,-990,cx+980,290),1000)
        yield SpriteCommand("window:"+str(cx),*_pane(materials.pg,cells,min(10,scene.ambient//6554)),
                            bounds,(bounds,))
