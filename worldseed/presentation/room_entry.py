"""Display a committed entrance without replaying movement or changing sight."""
from __future__ import annotations

from dataclasses import dataclass, replace

from .actor_poses import Pose, heading

DURATION = .46


@dataclass(frozen=True, slots=True)
class RoomEntry:
    started: float
    space_id: str
    approach: tuple[float,float]
    facing: tuple[int,int]
    street_height: float

    def frame(self, snapshot, viewport, now):
        scene=snapshot.interior_scene
        progress=max(0.,(now-self.started)/DURATION)
        if not scene or scene.space_id!=self.space_id or progress>=1:
            return None
        t=progress*progress*(3.-2.*progress)
        floor=snapshot.floor_camera
        camera=floor.camera if floor else snapshot.camera
        ratio=snapshot.camera.scale/camera.scale if floor else .58
        scale=ratio+(1.-ratio)*t
        cx=viewport.x+camera.width_px*camera.anchor_x
        cy=viewport.y+camera.height_px*camera.anchor_y
        # A large room can pan independently of the static exterior. Its
        # first frame still covers precisely the house the player entered.
        x,y=snapshot.camera.to_screen(camera.center)
        dx=cx*(1.-scale)+(x+viewport.x-cx)*(1.-t)
        dy=cy*(1.-scale)+(y+viewport.y-cy)*(1.-t)
        return EntryFrame(scale,dx,dy,t,self,
                          Pose(*self.facing,'idle',round(progress*8)%8))


def begin_entry(previous, current, now, reduced=False):
    """Only cross the threshold on an exterior-to-room transition."""
    scene=current.interior_scene
    if reduced or previous is None or previous.interior or not scene:
        return None
    if not current.viewer_look or current.viewer_look.pose.action in ('dead','downed'):
        return None
    pose=current.viewer_look.pose
    facing=pose.dx,pose.dy
    if current.floor_camera:
        dx=current.viewer.x-previous.viewer.x
        dy=current.viewer.y-previous.viewer.y
        if abs(dx)+abs(dy)>.01:
            facing=heading(dx,dy)
    stride=previous.camera.scale*.94
    return RoomEntry(now,scene.space_id,(-stride*facing[0],-stride*facing[1]),
                     facing,previous.camera.scale*1.55)


@dataclass(frozen=True, slots=True)
class EntryFrame:
    scale: float
    dx: float
    dy: float
    fraction: float
    entry: RoomEntry
    pose: Pose

    def inverse(self, point):
        return ((point[0]-self.dx)/self.scale,(point[1]-self.dy)/self.scale)

    def rect(self, bounds):
        a,b,c,d=bounds
        s=self.scale
        return (a*s+self.dx,b*s+self.dy,c*s+self.dx,d*s+self.dy)

    def transform(self, commands):
        """Scale only admitted indoor draws and the same mask and clip geometry."""
        result=[]
        masks={}
        for row in commands:
            if not row.visual_id.startswith(('interior-','interior:')):
                result.append(row)
                continue
            if row.visual_id=='interior-actor:player':
                # Start at street scale one step outside the sill. The actor
                # arrives at the exact in-room foot, with no change to state.
                a,b,c,d=self.rect(row.bounds)
                left=1.-self.fraction
                x=(a+c)/2+self.entry.approach[0]*left
                y=d+self.entry.approach[1]*left
                height=(d-b)/self.scale*self.fraction+self.entry.street_height*left
                half=(c-a)/(d-b)*height/2
                body=(x-half,y-height,x+half,y)
                result.append(replace(row,bounds=body,clip_rects=(body,)))
                continue
            mask=row.sight_mask
            if mask is not None:
                if id(mask) not in masks:
                    masks[id(mask)]=replace(mask,bounds=self.rect(mask.bounds))
                mask=masks[id(mask)]
            opacity=row.opacity
            if row.visual_id=='interior-actor-contact:player':
                opacity*=self.fraction**4
            result.append(replace(row,bounds=self.rect(row.bounds),opacity=opacity,
                                  clip_rects=tuple(map(self.rect,row.clip_rects)),sight_mask=mask))
        return tuple(result)
