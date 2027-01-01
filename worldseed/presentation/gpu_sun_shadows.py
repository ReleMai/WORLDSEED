"""Read-only daylight shadows for currently authorized outdoor ground.

No physics or time changes; shadows never reveal unknown or indoor cells.
"""
from __future__ import annotations
from array import array
from functools import lru_cache
from math import ceil, floor, pi, sin
from worldseed.core import daylight
from worldseed.world.lighting import LightingSystem

from .gl_worldspace import SpriteCommand
from .worldspace import WorldFoot

CONTACT_W,CONTACT_H=24,12
CONTACT_BYTES=bytes(
    channel for y in range(CONTACT_H) for x in range(CONTACT_W)
    for channel in (10,14,20,max(0,min(105,int(105*(1-((x+0.5-CONTACT_W/2)/(CONTACT_W/2))**2
                      -((y+0.5-CONTACT_H/2)/(CONTACT_H/2))**2)))))
)

def solar_position(minute, cloud=0.):
    """Use simulation sunrise and sunset, including the seasonal shift."""
    clock = LightingSystem().at(int(minute))
    span = clock.sunset_minute-clock.sunrise_minute
    t = (int(minute)%1440-clock.sunrise_minute)/span
    height = sin(pi*t) if 0. < t < 1. else 0.
    direct = min(1.,height*5.) * (1.-.78*cloud)
    # Horizontal projection of the shadow direction, not a movement vector.
    return (max(-1.,min(1.,1.-2.*t)), .51-.22*height, direct, height)


def sun_offset(minute,scale,cloud=0.):
    """Solar-noon short shadows and long dawn/dusk shadows."""
    sun = _sun(minute,cloud)
    if sun[3]<=0:
        return None
    offset = daylight.rays(sun, array('i', [0, 1024, 400]))
    return offset[2]*scale/1024, offset[3]*scale/1024, offset[4]/1024


def _sun(minute, cloud):
    dx, dy, direct, altitude = solar_position(minute, max(0., min(1., cloud)))
    return tuple(round(x*1024) for x in (dx, dy, altitude, direct, max(0., min(1., cloud))))


def ground_clips(camera,ground_cells,bounds,limit=480):
    """Intersect only cells touched by this shadow, coalescing contiguous spans."""
    clips=[]
    x0,y0,x1,y1=bounds
    z=camera.center.z
    lo=camera.to_world(x0,y0,ground_z=z)
    hi=camera.to_world(x1,y1,ground_z=z)
    left,right=floor(lo.x),ceil(hi.x)
    top,bottom=floor(lo.y),ceil(hi.y)
    if (right-left)*(bottom-top)>4096:
        return ()
    for y in range(top,bottom):
        start=None
        for x in range(left,right+1):
            if x<right and (x,y,z) in ground_cells:
                if start is None:start=x
            elif start is not None:
                a,b=camera.to_screen(WorldFoot(start,y,z))
                c,d=a+(x-start)*camera.scale,b+camera.scale
                if clips and clips[-1][0]==a and clips[-1][2]==c and abs(clips[-1][3]-b)<1e-5:
                    clips[-1]=(a,clips[-1][1],c,d)
                else:
                    clips.append((a,b,c,d))
                    if len(clips)>=limit:return tuple(clips)
                start=None
    return tuple(clips)

@lru_cache(maxsize=128)
def _margin(pixels, width, height):
    # Ignore a transparent gutter when anchoring a ray to a trunk or foot.
    # Skip wisps of painted ambient shade below the actual object.
    stride = width*4
    for offset in range(height//3):
        start = (height-1-offset)*stride
        if max(pixels[start+3:start+stride:4]) >= 128:
            return offset/height
    return 0.


def _cast(camera, ground, sun, sources, blockers):
    # Each source uses the original, animated alpha channel. The shader traces
    # back through a footprint only for volumes such as houses and towers.
    hits = daylight.rays(sun, blockers)
    unit = camera.scale/1024
    for i, (key, texture, left, right, foot, depth, canvas) in enumerate(sources):
        x, y, tx, ty, light, spread = hits[i*6:i*6+6]
        if not light or ty <= y:
            continue
        if not depth and not x and not y and texture[3]*texture[4]<=65536:
            margin = _margin(*texture[2:])
            left -= margin*tx*unit
            right -= margin*tx*unit
            foot -= margin*(ty*unit + canvas)
        bounds = (left+min(x,tx)*unit, foot+y*unit-depth,
                  right+max(x,tx)*unit, foot+ty*unit)
        clips = ground_clips(camera, ground, bounds)
        if clips:
            yield SpriteCommand(key, *texture, bounds, clips, opacity=light/1024,
                                cast_skew=(tx-x)*unit/(bounds[2]-bounds[0]),
                                cast_profile=(depth/(bounds[3]-bounds[1]), min(5., spread/1024)))


def projected_shadows(camera, visible_ground, commands, visuals, minute, cloud):
    from .worldspace import VisualLayer
    from .ground_props import CACHE_NAMES, PROFILES
    if camera.center.z != 0:
        return ()
    sun = _sun(minute, cloud)
    if not sun[3]:
        return ()
    sources, blockers = [], array('i')
    for cmd in commands:
        row = visuals.get(cmd.visual_id)
        if not row or row.remembered_only or cmd.remembered:
            continue
        obj = row.instance
        if obj.foot.cell not in visible_ground or obj.layer < VisualLayer.GROUNDED:
            continue
        actor = cmd.visual_id.startswith('actor:')
        kind = 'cut_stump' if cmd.visual_id.endswith(':stump:base') else CACHE_NAMES.get(obj.content_id,obj.content_id)
        shape = PROFILES.get(kind)
        x0, y0, x1, y1 = cmd.bounds
        _, foot = row.screen_foot
        rise = min(32., (foot-y0)/camera.scale)
        base = max(0., (foot-y1)/camera.scale)
        if shape is not None:
            rise = shape[2]
            foot -= (y1-y0)*.16
        if rise <= base+.06:
            continue  # flat soil and loose twigs
        density = 475 if actor else 385 if cmd.precipitation_cover else 355
        texture = cmd.texture_id, cmd.revision, cmd.rgba, cmd.image_w, cmd.image_h
        sources.append(('sun-shadow:cast:'+cmd.visual_id, texture, x0, x1, foot, 0., y1-y0))
        blockers.extend((round(base*1024),round(rise*1024),density))
        if len(sources) >= 4096:
            break
    return tuple(_cast(camera, visible_ground, sun, sources, blockers))


def actor_contacts(camera, commands, ground, visuals, looks):
    """A short soft shadow stays at the footprint even in diffuse light."""
    from .animal_models import AnimalLook
    from .caravan_art import CaravanLook
    for command in commands:
        key = command.visual_id
        if not key.startswith('actor:') or key=='actor:gpu-viewer' or command.remembered:
            continue
        row = visuals.get(key)
        if not row or row.instance.foot.cell not in ground:
            continue
        x,y = row.screen_foot
        look = looks.get(key)
        if isinstance(look,CaravanLook) and look.kind in ('wagon','ox'):
            rx=camera.scale*(.5 if look.kind=='ox' else .7 if look.pose.dx else .55)
        elif isinstance(look,AnimalLook):
            rx = camera.scale*row.instance.width*.34
        else:
            prone = look and look.pose.action in ('sleep','dead')
            rx = camera.scale*(.72 if prone else .32)
        ry = min(.16*camera.scale, .27*rx)
        bounds = (x-rx, y-ry*1.35, x+rx, y+ry*.65)
        clips = ground_clips(camera,ground,bounds)
        if clips:
            yield SpriteCommand('sun-shadow:contact:'+key,'sun-shadow-contact',1,
                                CONTACT_BYTES,CONTACT_W,CONTACT_H,bounds,clips,opacity=.90)


def _facade(materials, row, source):
    """Never use unseen wings to block rays. Cache the admitted alpha with the art."""
    cells = row.visible_cells
    if len(cells) == len(row.shell.footprint):
        return source
    from zlib import crc32
    name, revision, pixels, w, h = source
    def mask():
        left, top, right, bottom = row.shell.bounds
        sx, sy = w/(right+1-left), h/(bottom+1-top)
        visible = bytearray(len(pixels))
        for x,y,_ in cells:
            start = round((x-left)*sx)
            stop = round((x-left+1)*sx)
            for i in range(round((y-top)*sy),round((y-top+1)*sy)):
                a,b = 4*(i*w+start),4*(i*w+stop)
                visible[a:b] = pixels[a:b]
        return "seen:"+name, crc32(visible), bytes(visible), w, h
    reader = getattr(materials,'_read',None)
    return reader(('seen',name,revision,cells),mask) if reader else mask()


def _wing_texture(materials, source, bounds, wing):
    """Use the facade painter's own wing extents, including recessed corners."""
    name, revision, pixels, w, h = source
    left, top, right, bottom = bounds
    dx, dy = w/(right+1-left), h/(bottom+1-top)
    x,y,u,v = wing
    l, t = round((x-left)*dx), round((y-top)*dy)
    r, b = round((u-left)*dx), round((v-top)*dy)
    if (l,t,r,b)==(0,0,w,h):
        return source
    if r <= l or b <= t:
        return None
    def crop():
        data = b''.join(pixels[4*(i*w+l):4*(i*w+r)] for i in range(t,b))
        if not any(data[3::4]):
            return None
        return (f'{name}:wing:{l}:{t}:{r}:{b}', revision, data, r-l, b-t)
    reader = getattr(materials, '_read', None)
    return reader(('wing',name,revision,l,t,r,b),crop) if reader else crop()


def sunlight_commands(camera,viewer,buildings,visible_ground,materials,minute,cloud=0.):
    if camera.center.z!=0:return ()
    sun = _sun(minute, cloud)
    commands=[]
    foot_x,foot_y=camera.to_screen(viewer)
    # Physical contact stays directly under the feet at every hour.
    # Directional daylight is a separate, weaker cast.
    player=(foot_x-camera.scale*.32,foot_y-camera.scale*.14,
            foot_x+camera.scale*.32,foot_y+camera.scale*.06)
    clip=ground_clips(camera,visible_ground,player)
    if clip:
        commands.append(SpriteCommand('sun-shadow:player','sun-shadow-contact',1,
            CONTACT_BYTES,CONTACT_W,CONTACT_H,player,clip,opacity=.86))
    if not sun[3] or not buildings:
        return tuple(commands)
    from .gpu_buildings import _art
    sources, blockers = [], array('i')
    from .modular_facade import wings
    for row in buildings:
        source = _facade(materials, row, _art(materials,row).body)
        for wing in wings(row.shell):
            left, top, right, bottom = wing
            part = _wing_texture(materials, source, row.shell.bounds, wing)
            if part is None:
                continue
            x0,y0 = camera.to_screen(WorldFoot(left,top,0))
            x1,y1 = camera.to_screen(WorldFoot(right,bottom,0))
            height = min(7., (bottom-top)*.82)
            key = f'sun-shadow:building:{row.shell.uid}:{left}:{top}'
            # Keep the rear wall below the eaves. The illustrated roof above
            # them is height, not a second extension of the ground footprint.
            wall = min(.42, 93/part[4])
            sources.append((key, part, x0, x1, y1, (y1-y0)*wall, y1-y0))
            blockers.extend((0, round(height*1024), 375))
    commands.extend(_cast(camera, visible_ground, sun, sources, blockers))
    return tuple(commands)
