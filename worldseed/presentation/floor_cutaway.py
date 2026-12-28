"""Precision ground-floor drawing in the scrolling town viewport."""
from dataclasses import dataclass
from functools import lru_cache

from .gl_worldspace import SpriteCommand
from .worldspace import WorldFoot


@dataclass(frozen=True, slots=True)
class FloorCamera:
    camera: object
    space: object

    @property
    def center(self):
        return self.to_world(self.camera.width_px*self.camera.anchor_x,
                             self.camera.height_px*self.camera.anchor_y,
                             ground_z=self.camera.center.z)

    @property
    def width_px(self):
        return self.camera.width_px

    @property
    def height_px(self):
        return self.camera.height_px

    @property
    def scale(self):
        return self.camera.scale*1000*(self.space.sx*self.space.sy)**.5

    def to_screen(self, foot):
        x,y = self.space.world(foot.x*1000,foot.y*1000)
        return self.camera.to_screen(WorldFoot(x,y,foot.z))

    def to_world(self, x, y, *, ground_z=0):
        world = self.camera.to_world(x,y,ground_z=ground_z)
        u,v = self.space.local(world.x, world.y)
        return WorldFoot(u/1000,v/1000,ground_z)


@lru_cache(maxsize=16)
def _rafters(width, height):
    # Closed rooms keep their roof boards in silhouette. The texture
    # contains no live furniture, wall or occupant data.
    w,h = width*48,height*48
    pixels = bytearray()
    for y in range(h):
        for x in range(w):
            plank = (x//8*11+y//48*7)%9
            grain = ((x*607 + y*57)^(x*541+y*13))%7
            v = 32+plank+grain
            if x%8==0 or y%48==0:v = 25
            if y%48 in (1,2,3,4,5):v = 49+grain
            if y%48==1 or x%8==1:v += 6
            if x%48 < 4:v = (24,62,50,31)[x%48]
            pixels.extend((v, v*4//5, v*3//5, 255))
    return (f'cutaway-{width}-{height}',1,bytes(pixels),w,h)


def backing(camera):
    """A dark subfloor hides the street in rooms the player hasn't seen."""
    shell = camera.space.shell
    x0,y0,x1,y1 = shell.bounds
    width, height = x1-x0+1, y1-y0+1
    a,b = camera.camera.to_screen(WorldFoot(x0,y0,0))
    c,d = camera.camera.to_screen(WorldFoot(x1+1,y1+1,0))
    tile = camera.camera.scale
    clips = tuple((a+(x-x0)*tile,b+(y-y0)*tile,a+(x-x0+1)*tile,b+(y-y0+1)*tile)
                  for x,y in shell.footprint)
    return SpriteCommand('floor-cutaway', *_rafters(min(10,width),min(10,height)),(a,b,c,d),clips)


def frame_edges(camera):
    """Cut rafters and sills sit exactly on the boundary of the walkable floor."""
    space = camera.space
    shell = space.shell
    x0,y0,x1,y1 = shell.bounds
    a,b = camera.camera.to_screen(WorldFoot(x0,y0,0))
    size = camera.camera.scale
    cells = set(shell.footprint)
    rows = []
    def strip(bounds, label, color):
        rows.append(SpriteCommand('cutaway-'+str(len(rows)), 'floor-'+label, 1,
                                  bytes((*color,255)), 1,1,bounds,(bounds,)))
    for x,y in shell.footprint:
        l,t = a+size*(x-x0), b+size*(y-y0)
        r,h = l+size,t+size
        for dx,dy in ((1,0),(0,1),(-1,0),(0,-1)):
            if (x+dx,y+dy) in cells:
                continue
            at_door = (x,y) in shell.entrances
            if at_door:
                color, key = (233,183,97), 'sill'
            else:
                color, key = (141,98,61), 'wood'
            edge = (r if dx>0 else l) if dx else (h if dy>0 else t)
            p = edge - (dx or dy)*size*.105
            low,high = min(edge,p),max(edge,p)
            strip((low,t,high,h) if dx else (l,low,r,high), 'beam', (56,38,29))
            pad = max(.6,size*.021)
            strip((low+pad,t+pad,high-pad,h-pad) if dx else (l+pad,low+pad,r-pad,high-pad),
                  key,color)
    return tuple(rows)
