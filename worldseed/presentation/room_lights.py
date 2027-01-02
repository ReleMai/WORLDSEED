"""Room fittings and view through an admitted outside wall. No world generation."""
from functools import lru_cache

from .gl_worldspace import SpriteCommand


from worldseed.systems.illumination import lamp_style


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
                # of a blocked ray stay dark. Only these clear rays admit street actors.
                key,lx,ly = split_world(pos)
                chunk = sim.world.cache.peek(key)
                if chunk is None:
                    opaque.add(col)
                    continue
                street = physical.cell_at(pos)
                ground = sim.world.registry.terrain_id(chunk.get(lx,ly))
                if sim.registry.terrains[ground].blocks_sight or sim.building.blocks_sight(pos):
                    opaque.add(col)
                    continue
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


def passers_by(sim, windows):
    """Admit feet through prepared public ground only, even if a roof hides a head."""
    from .live_gpu_scene import _fraction, npc_look
    result = []
    for cx, cells in windows:
        if not cells or not hasattr(getattr(sim, 'npcs', None), 'indexed_npcs_in_rect'):
            continue
        xs, ys = [r[2] for r in cells], [r[3] for r in cells]
        for actor in sim.npcs.indexed_npcs_in_rect(min(xs), min(ys), max(xs), max(ys), 0):
            if not actor.alive or actor.hp <= 0 or actor.uid in sim.state.interior_actors:
                continue
            hits = [(i,j) for i,j,x,y,_ in cells if (x,y)==(actor.x,actor.y)]
            if hits:
                col = sum(i for i,_ in hits)/len(hits)
                result.append((cx, actor.uid, col+_fraction(actor.fx), hits[0][1]+_fraction(actor.fy),
                               npc_look(sim,actor,actor.uid)))
            if len(result) >= 8:
                return tuple(result)
    return tuple(result)


def panes(scene, materials, project):
    from .gpu_scene_bridge import actor_material
    for cx,cells in scene.windows:
        bounds = project((cx-1270,-1430,cx+1270,220),1000)
        yield SpriteCommand("window:"+str(cx),*_pane(materials.pg,cells,min(10,scene.ambient//6554)),
                            bounds,(bounds,))
        left,top,right,bottom = bounds
        w,h = right-left, bottom-top
        for pane,uid,x,y,look in scene.passers:
            if pane != cx:
                continue
            src = actor_material(materials,look,'core:npc')
            if src:
                foot,center = top+h*y/3,left+w*x/5
                rect = (center-h*.34,foot-h*.68,center+h*.34,foot)
                clips = tuple((left+w*a,top+h*c,left+w*b,top+h*d)
                              for a,b in ((.055,.48),(.53,.945))
                              for c,d in ((.08,.39),(.46,.88)))
                yield SpriteCommand('window:guest:'+str(cx)+':'+uid,*src,rect,clips,opacity=.86)


@lru_cache(maxsize=8)
def bracket(pg,style,facing,source):
    """Keep flames upright even on north and south brackets."""
    key,rev,rgba,w,h=source
    pic=pg.image.frombytes(rgba,(w,h),"RGBA")
    pic=pic.subsurface(pic.get_bounding_rect(24))
    canvas=pg.Surface((60,80),pg.SRCALPHA)
    px,py=((30,32),(10,56),(30,68),(50,56))[facing]
    pg.draw.rect(canvas,(43,25,21),(px-7,py-8,14,16),border_radius=3)
    pg.draw.line(canvas,(103,80,63),(px,py),(30,50),6)
    pic=pg.transform.flip(pic,facing in (1,2),False)
    scale=min(49/pic.get_width(),67/pic.get_height())
    pic=pg.transform.scale(pic,(round(pic.get_width()*scale),round(pic.get_height()*scale)))
    canvas.blit(pic,pic.get_rect(midbottom=(30,70 if facing==0 else 61)))
    return key+":mount:"+str(facing),rev,pg.image.tobytes(canvas,"RGBA"),60,80
