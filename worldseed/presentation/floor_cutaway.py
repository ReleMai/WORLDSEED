"""Precision ground-floor drawing in the scrolling town viewport."""
from dataclasses import dataclass, replace
from functools import lru_cache

from .gl_worldspace import SpriteCommand
from .worldspace import WorldFoot


def focus_floor(camera, space):
    """Hold the view still where the house fits. Pan along long wings only."""
    x0,y0,x1,y1=space.shell.bounds
    def axis(foot, start, end, pixels):
        margin=max(0,pixels/(2*camera.scale)-.75)
        if end-start<=2*margin:
            return (start+end)/2
        return max(start+margin,min(foot,end-margin))
    return replace(camera,center=WorldFoot(
        axis(camera.center.x,x0,x1+1,camera.width_px),
        axis(camera.center.y,y0,y1+1,camera.height_px),camera.center.z))


def room_cameras(camera, space):
    """Keep the town at street scale and enlarge only the occupied floor.

    A 3-tile cabin and a 7-tile bazaar have very different metres per
    exterior tile. Aim for legible joinery in *metres* on both floors.
    Anchor the remembered backdrop to the building independently. The
    street projection stays cached while the player walks across a room.
    """
    units_per_metre = 1000*(space.sx*space.sy)**.5
    density = max(36., min(68., camera.scale*1.13))
    # Let a compact hut occupy a useful part of the viewport at play zoom.
    left,top,right,bottom=space.shell.bounds
    fit=min(camera.width_px/(right-left+1),camera.height_px/(bottom-top+1))
    tile = max(camera.scale*2.15, density/units_per_metre,
               min(fit*.70, camera.scale*3.1, 62./units_per_metre))
    detail = focus_floor(replace(camera, tile_px=tile/camera.zoom), space)
    return focus_floor(camera, space), detail


def player_projection(snapshot):
    """The same feet and sprite height as the indoor or street draw pass."""
    floor=getattr(snapshot,'floor_camera',None)
    if floor:
        return (*floor.to_screen(floor.center),1.5*min(floor.camera.scale,1.35*floor.scale))
    return (*snapshot.camera.to_screen(snapshot.viewer),1.55*snapshot.camera.scale)


@dataclass(frozen=True, slots=True)
class FloorCamera:
    camera: object
    space: object
    viewer: WorldFoot | None = None

    @property
    def center(self):
        if self.viewer is not None:
            x,y=self.space.local(self.viewer.x,self.viewer.y)
            return WorldFoot(x/1000,y/1000,self.viewer.z)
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


def corner_matte(camera,ground,offset):
    """Continue the remembered yard in narrow notches between two eaves.

    As with pitched facade backings, this is a matte beneath actual scenery.
    It makes no world queries and contributes no visibility or interaction.
    """
    shell=camera.space.shell
    if len(shell.footprint)>1024:
        return ()
    left,top,right,bottom=shell.bounds
    if len(shell.footprint)==(right-left+1)*(bottom-top+1):
        return ()
    cells=set(shell.footprint)
    base={c.ground.cell:c for c in ground if c.ground and c.remembered and c.ground.kind!=-1}
    fill=[]
    for x,y in sorted(cells):
        for dx in (-1,1):
            a=x+dx
            if ((a,y) in cells or (a,y) in base or
                    ((a,y-1) not in cells and (a,y+1) not in cells)):
                continue
            tile=base.get((a+dx,y)) or base.get((a,y-1)) or base.get((a,y+1))
            if not tile:
                continue
            u,v=camera.camera.to_screen(WorldFoot(a,y,0))
            u+=offset[0]
            v+=offset[1]
            bounds=u,v,u+camera.camera.scale,v+camera.camera.scale
            base[a,y]=tile
            fill.append(replace(tile,visual_id=f'footing:{shell.uid}:{a}:{y}',
                          bounds=bounds,clip_rects=(bounds,),sight_mask=None,
                          ground=replace(tile.ground,cell=(a,y),widths=(0.,)*4)))
    return tuple(fill)


def backing(camera):
    """A dark subfloor hides the street in rooms the player hasn't seen."""
    shell = camera.space.shell
    x0,y0,x1,y1 = shell.bounds
    width, height = x1-x0+1, y1-y0+1
    a,b = camera.camera.to_screen(WorldFoot(x0,y0,0))
    c,d = camera.camera.to_screen(WorldFoot(x1+1,y1+1,0))
    tile = camera.camera.scale
    # A floor can extend beyond the final viewport but starts at street
    # scale during entry. Keep the whole silhouette behind that animation.
    complete = len(shell.footprint)<=256
    clips = tuple((a+(x-x0)*tile,b+(y-y0)*tile,a+(x-x0+1)*tile,b+(y-y0+1)*tile)
                  for x,y in shell.footprint
                  if complete or (-tile<a+(x-x0)*tile<camera.width_px and -tile<b+(y-y0)*tile<camera.height_px))
    from .gpu_interiors import _merge_spans
    return SpriteCommand('interior-cutaway', *_rafters(min(10,width),min(10,height)),
                         (a,b,c,d),tuple(_merge_spans(clips)))


def frame_edges(camera):
    """Cut rafters and sills sit exactly on the boundary of the walkable floor."""
    from worldseed.systems.ground_floor import outward
    space = camera.space
    shell = space.shell
    x0,y0,x1,y1 = shell.bounds
    a,b = camera.camera.to_screen(WorldFoot(x0,y0,0))
    size = camera.camera.scale
    cells = set(shell.footprint)
    groups={}
    def strip(bounds, label, color):
        groups.setdefault((label,color),[]).append(bounds)
    for x,y in shell.footprint:
        l,t = a+size*(x-x0), b+size*(y-y0)
        r,h = l+size,t+size
        if len(cells)>256 and (l>=camera.width_px or t>=camera.height_px or r<=0 or h<=0):
            continue
        for dx,dy in ((1,0),(0,1),(-1,0),(0,-1)):
            if (x+dx,y+dy) in cells:
                continue
            at_door = (x,y) in shell.entrances and outward(shell,(x,y))==(dx,dy)
            if at_door:
                color, key = (181,132,73), 'sill'
            else:
                color, key = (141,98,61), 'wood'
            edge = (r if dx>0 else l) if dx else (h if dy>0 else t)
            # Physical perimeter walls are 180 mm thick. An exterior tile
            # can span over four metres in a market. A fixed 10.5% strip
            # would cover the walkway and even furniture near the entrance.
            thickness = min(size*.105, max(3., camera.scale*.19))
            p = edge - (dx or dy)*thickness
            low,high = min(edge,p),max(edge,p)
            strip((low,t,high,h) if dx else (l,low,r,high), 'beam', (56,38,29))
            pad = max(.6,thickness*.2)
            strip((low+pad,t+pad,high-pad,h-pad) if dx else (l+pad,low+pad,r-pad,high-pad),
                  key,color)
    # A single constant UV per material covers all disjoint edge spans.
    rows=[]
    for (label,color),clips in groups.items():
        bounds=(min(c[0] for c in clips),min(c[1] for c in clips),
                max(c[2] for c in clips),max(c[3] for c in clips))
        rows.append(SpriteCommand('interior-cutaway-'+label, 'floor-'+label, 1,
                                  bytes((*color,255)), 1,1,bounds,tuple(clips)))
    return tuple(rows)
