"""Read-only daylight shadows for currently authorized outdoor ground.

No physics or time changes; shadows never reveal unknown or indoor cells.
"""
from __future__ import annotations
from math import ceil, floor, pi, sin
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
    dx,dy,direct,altitude = solar_position(minute,cloud)
    if direct<=0.:
        return None
    distance=(1.55-altitude*.95)*float(scale)
    return dx*distance,dy*distance,(.23+.17*altitude)*direct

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

def _silhouette(materials,source):
    key=('shadow-outline',source[0],source[1])
    def prepare():
        rgba=source[2]
        pixels=bytearray(len(rgba))
        for i in range(0,len(rgba),4):
            pixels[i:i+4]=bytes((10,14,19,rgba[i+3]))
        return ('shadow:'+str(source[0]),source[1],bytes(pixels),source[3],source[4])
    reader=getattr(materials,'_read',None)
    return reader(key,prepare) if callable(reader) else prepare()

def projected_shadows(camera, visible_ground, commands, visuals, minute, cloud):
    """Project the alpha of admitted actors, canopies and substantial props."""
    if camera.center.z!=0:return ()
    solar=sun_offset(minute,camera.scale,cloud)
    if solar is None:return ()
    from .worldspace import VisualLayer
    from .ground_props import CACHE_NAMES, PROFILES
    dx,dy,strength=solar
    casts=[]
    for cmd in commands:
        row=visuals.get(cmd.visual_id)
        if not row or row.remembered_only or cmd.remembered:continue
        obj=row.instance
        if obj.foot.cell not in visible_ground or obj.layer==VisualLayer.GROUND_SHADOW:continue
        actor=cmd.visual_id.startswith('actor:')
        kind='cut_stump' if cmd.visual_id.endswith(':stump:base') else CACHE_NAMES.get(obj.content_id,obj.content_id)
        shape=PROFILES.get(kind)
        if shape is not None:
            if shape[2]<.12:
                continue  # soil, twigs and floating mats have only contact shade
        elif not actor and not cmd.precipitation_cover and (not obj.resource_id or obj.height<.48):
            continue
        # Project from the sprite's ground anchor. A crown already includes
        # its vertical offset, so it can share a direction with its trunk.
        x0,y0,x1,y1=cmd.bounds
        _,foot=row.screen_foot
        length=max(.15,(foot-y0)/camera.scale)
        base=max(0.,(foot-y1)/camera.scale)
        if shape is not None:
            # The artwork contains the horizontal ground footprint too.
            # Project only the actual rise and start at the contact patch.
            length=shape[2]
            foot-=(y1-y0)*.16
        if length<=base:continue
        shift=dx*(length-base)
        drop=dy+.14*camera.scale
        bounds=(x0+dx*base+min(0.,shift),foot+drop*base,
                x1+dx*base+max(0.,shift),foot+drop*length)
        clips=ground_clips(camera,visible_ground,bounds)
        if clips:
            casts.append(SpriteCommand('sun-shadow:cast:'+cmd.visual_id,
                cmd.texture_id,cmd.revision,cmd.rgba,cmd.image_w,cmd.image_h,bounds,clips,
                opacity=min(.52,strength*(1.32 if actor else .98)),cast_skew=shift/(bounds[2]-bounds[0])))
            if len(casts)>=128:break
    return tuple(casts)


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


def sunlight_commands(camera,viewer,buildings,visible_ground,materials,minute,cloud=0.):
    if camera.center.z!=0:return ()
    solar=sun_offset(minute,camera.scale,cloud)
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
    if solar is None or not buildings:return tuple(commands)
    dx,dy,strength=solar
    from .gpu_buildings import _art
    for row in buildings:
        left,top,right,bottom=row.shell.bounds
        x0,y0=camera.to_screen(WorldFoot(left,top,0))
        x1,y1=camera.to_screen(WorldFoot(right+1,bottom+1,0))
        bounds=(x0+dx,y0+dy,x1+dx,y1+dy)
        clip=ground_clips(camera,visible_ground,bounds)
        if not clip:continue
        source=_silhouette(materials,_art(materials,row).body)
        commands.append(SpriteCommand('sun-shadow:building:'+row.shell.uid,*source,
                                      bounds,clip,opacity=strength*.9))
    return tuple(commands)
