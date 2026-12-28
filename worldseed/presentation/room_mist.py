"""Atmospheric transitions between two already-admitted projections.

No spatial queries, discovery writes, framebuffer readbacks or new sight.
The outdoor cache stays at the head of the command list throughout entry.
"""
from dataclasses import dataclass, replace
from functools import lru_cache
from math import sin

from .gl_worldspace import SpriteCommand, MAX_COMMANDS, MAX_FRAME_DRAW_GROUPS
from .room_entry import RoomEntry, DURATION

EXIT_TIME=.53


@lru_cache(maxsize=1)
def _wisp():
    """Bounded, seamless-in-time smoke wash. Its texture never needs reupload."""
    pixels=bytearray()
    w,h=160,104
    for y in range(h):
        for x in range(w):
            u=x*.13
            v=y*.18
            curl=sin(u*.65+sin(v*.38))+sin(v*.83+sin(u*.49))
            ridge=sin(v+curl+u*.38)+.45*sin(v*2.16+curl*1.65-u*.56)
            depth=max(0.,min(1.,.43+.18*ridge+.13*curl))
            edge=min(1.,(x/w-.5)**2*3+(y/h-.5)**2*3)
            tone=int((7+18*depth)*(1.-.65*edge))
            pixels.extend((tone,tone+5,tone+10,232+int(depth*19)))
    return (bytes(pixels),w,h)


def _veil(rect,t):
    """Close the vignette over the street, never over the player or floor."""
    x,y,w,h=rect
    zoom=.04+.24*(1.-t)
    a,b=x-w*zoom,y-h*zoom
    bounds=a,b,x+w*(1+zoom),y+h*(1+zoom)
    return SpriteCommand('street-mist','street-mist',1,*_wisp(),bounds,
                         ((x,y,x+w,y+h),),opacity=1.-(1.-t)**2)


def veil_room(commands,rect,arrival):
    if len(commands)>=MAX_COMMANDS:
        return commands
    boundary=next((i for i,row in enumerate(commands)
                   if row.visual_id.startswith(('interior-','interior:'))),0)
    opacity=arrival.fraction if arrival else 1.
    return commands[:boundary]+(_veil(rect,opacity),)+commands[boundary:]


def begin_exit(previous,commands,rect,now):
    """Retain one brief impression of the visible room, without NPCs."""
    if not previous.interior_scene or not previous.floor_camera:
        return None
    floor=tuple(row for row in commands if row.visual_id.startswith(('interior-','interior:'))
                and (not row.visual_id.startswith('interior-actor') or row.visual_id=='interior-actor:player'))
    return Departure(now,previous,floor,tuple(rect))


@dataclass(frozen=True,slots=True)
class Departure:
    started: float
    inside: object
    floor: tuple
    viewport: tuple

    def active(self,rect,now):
        return now-self.started<EXIT_TIME and tuple(rect)==self.viewport

    def transition(self,commands,snapshot,rect,now,fx):
        # Use the actual landing and street camera. A player who keeps
        # walking during the fade still meets the live sprite precisely.
        if not self.active(rect,now):
            return commands,fx
        # The normal entrance releases its frame at t=1. Start a hair
        # short of it so an exit drawn on the same tick still starts indoors.
        remaining=min(.999999,1.-(now-self.started)/EXIT_TIME)
        camera=snapshot.camera
        a,b=camera.to_screen(snapshot.viewer)
        x,y=camera.to_screen(self.inside.viewer)
        entry=RoomEntry(0.,self.inside.interior_scene.space_id,(a-x,b-y),(0,1),camera.scale*1.55)
        frame=entry.frame(replace(self.inside,camera=camera),rect,remaining*DURATION)
        if not frame or len(commands)>=MAX_COMMANDS:
            return commands,fx
        mist=_veil(rect,frame.fraction)
        if (len(commands)+len(self.floor)+1<=MAX_COMMANDS
                and sum(len(row.clip_rects) for row in commands+self.floor)<MAX_FRAME_DRAW_GROUPS):
            retained=frame.transform(self.floor)
            person=next((r for r in commands if r.visual_id=='actor:gpu-viewer'),None)
            if any(row.visual_id=='interior-actor:player' for row in retained):
                commands=tuple(row for row in commands if row.visual_id!='actor:gpu-viewer')
            opacity=min(1.,frame.fraction*3.)
            def emerge(row):
                if row.visual_id!='interior-actor:player':
                    return row if opacity==1. else replace(row,opacity=opacity*row.opacity)
                # Keep the actual walking sprite and heading during the last step.
                return (replace(person,bounds=row.bounds,clip_rects=row.clip_rects)
                        if person else row)
            room=tuple(map(emerge,retained))
        else:
            room=()
        # Restrict rain and cloud motion to the emerging outdoor portion.
        light=1.-mist.opacity
        fx=replace(fx,rain=fx.rain*light,snow=fx.snow*light,fog=fx.fog*light,
                   cloud=fx.cloud*light,interior_fade=mist.opacity,
                   lights=tuple(replace(l,strength=l.strength*light) for l in fx.lights))
        return commands+(mist,)+room,fx
