"""Interpolate admitted Blood shadow projections on the pausable visual clock."""
from dataclasses import replace

from worldseed.config import REALTIME_SECONDS_PER_GAME_MINUTE
from .gpu_sun_shadows import ground_clips


def _shape(cmd):
    x, y, r, b = cmd.bounds
    return cmd.cast_skew * (r-x), b-y, cmd.opacity, cmd.cast_profile[1]


def _mix(start, end, t):
    return tuple(a+(b-a)*t for a,b in zip(start,end))


def _bounds(cmd, shape):
    # Preserve the current foot and size even while the camera or actor moves.
    x, y, r, _ = cmd.bounds
    offset = cmd.cast_skew*(r-x)
    dx, height = shape[:2]
    return x-min(0.,offset)+min(0.,dx), y, r-max(0.,offset)+max(0.,dx), y+height


class SolarMotion:
    """Only numeric ray endpoints survive a tick. No old texture, position or sight mask."""
    def __init__(self):
        self.minute = self.scale = None
        self.source = {}
        self.target = {}
        self.tracks = ()
        self.start = 0.

    def fraction(self, elapsed):
        return min(1., max(0., (elapsed-self.start)/REALTIME_SECONDS_PER_GAME_MINUTE))

    def capture(self, scene, commands, viewport, elapsed):
        if scene.interior or scene.camera.center.z:
            self.__init__()
            return
        scale = scene.camera.scale
        if self.minute != scene.minute or self.scale != scale:
            t = self.fraction(elapsed)
            if self.scale == scale and 0 < scene.minute-self.minute <= 15:
                self.source = {k:_mix(self.source.get(k,v),v,t) for k,v in self.target.items()}
            else:
                self.source = {}
            self.start = elapsed
            self.scale, self.minute = scale, scene.minute
        self.target = {}
        tracks = []
        ground = None
        dx, dy = viewport
        for index, cmd in enumerate(commands):
            if cmd.cast_skew is None:
                continue
            end = self.target[cmd.visual_id] = _shape(cmd)
            start = self.source.get(cmd.visual_id)
            if not start or start == end or self.fraction(elapsed) >= 1.:
                continue
            if ground is None:
                ground = scene.current_cells.intersection(cell for cell,_ in scene.terrain)
            a,b,c,d = _bounds(cmd,start)
            x,y,r,s = cmd.bounds
            extent = min(x,a)-dx,min(y,b)-dy,max(c,r)-dx,max(d,s)-dy
            # Even the swept area must be clipped to this frame's authorized ground.
            clips = ground_clips(scene.camera, ground, extent)
            if dx or dy:
                clips = tuple((l+dx,t+dy,r+dx,b+dy) for l,t,r,b in clips)
            if clips:
                tracks.append((index,start,end,clips))
        self.tracks = tuple(tracks)

    def frame(self, commands, elapsed):
        t = self.fraction(elapsed)
        if not self.tracks or t >= 1.:
            return commands
        result = list(commands)
        for index,start,end,clips in self.tracks:
            cmd = commands[index]
            shape = _mix(start,end,t)
            dx, height, opacity, spread = shape
            bounds = _bounds(cmd,shape)
            depth = cmd.cast_profile[0]*end[1]
            result[index] = replace(cmd, bounds=bounds, clip_rects=clips, opacity=opacity,
                                    cast_skew=dx/(bounds[2]-bounds[0]),
                                    cast_profile=(min(.999,depth/height),spread))
        return tuple(result)
