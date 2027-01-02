"""Read-only half-metre floor panels, wall returns and threshold artwork."""
from functools import lru_cache
from dataclasses import replace



def interior_camera(camera, plan, zoom):
    """Look into the room at a portal, keeping the actual foot as focus.

    Shifting the projection anchor also updates the inverse camera used for
    pointer commands. The player stays within the central 60% at all zooms.
    """
    if plan is None:
        return camera
    from worldseed.systems.interior_state import UNIT
    scale=max(camera.tile_px,min(68,round(zoom*1.45)))
    def anchor(position, span, pixels):
        half=pixels/(2*scale)
        center=span/2 if span<=half*2 else min(span-half,max(half,position))
        return min(.8,max(.2,.5+(position-center)*scale/pixels))
    return replace(camera,tile_px=scale,
        anchor_x=anchor(camera.center.x,plan.width/UNIT,camera.width_px),
        anchor_y=anchor(camera.center.y,plan.height/UNIT,camera.height_px))


def floor_plate(materials, source):
    """One detailed painting spans 3 metres instead of repeating at 0.5m.

    Keep the exact per-cell visibility geometry. Each cell takes its fixed
    portion of the art, so camera movement and partial observation cannot
    change the floor's texture scale.
    """
    # Standalone interior providers own their UVs and need no GL plate cache.
    from .gpu_scene_bridge import GpuMaterialSource
    if source is None or not isinstance(materials,GpuMaterialSource):
        return None
    key,revision,rgba,w,h=source
    def plate():
        pg=materials.pg
        master=pg.image.frombytes(rgba,(w,h),'RGBA')
        # Pre-filter the detail before it is projected onto 14–28 screen pixels.
        edge=30
        surface=pg.transform.smoothscale(master,(edge*6,edge*6))
        # Compress the contrast of high-frequency mosaics at play scale.
        neutral=pg.transform.smoothscale(surface,(1,1))
        tint=pg.transform.scale(neutral,surface.get_size())
        tint.set_alpha(103)
        surface.blit(tint,(0,0))
        return (f'{key}:floor',revision,pg.image.tobytes(surface,'RGBA'),edge*6,edge*6)
    return materials._read(('floor-plate',key,revision),plate)


@lru_cache(maxsize=8)
def threshold(pg, side=(0,1)):
    """The open threshold seen from above, with the lit edge facing outside."""
    image=pg.Surface((140,72),pg.SRCALPHA)
    ink=(45,30,22)
    def beam(x,y,w,h,base,lip):
        pg.draw.rect(image,ink,(x,y,w,h),border_radius=3)
        pg.draw.rect(image,base,(x+2,y+2,w-4,h-4),border_radius=2)
        pg.draw.line(image,lip,(x+3,y+2),(x+w-4,y+2),2)
        pg.draw.line(image,lip,(x+2,y+3),(x+2,y+h-4))
    # Hewn stone lip, rubbed oak tread, brass strips and square iron shoes.
    for x in (8,49,90):
        beam(x,3,42,18,(115,104,86),(206,187,144))
    for i in range(3):
        beam(9,18+i*14,122,16,(124+i*20,71+i*18,36+i*7),(233,169,87))
    beam(5,59,130,13,(213,152,66),(255,235,159))
    for x in (3,111):
        beam(x,8,26,63,(102,55,29),(208,136,77))
        beam(x+6,10,15,56,(159,90,41),(235,156,84))
        for y in (16,49):
            beam(x-1,y,28,13,(61,58,51),(150,139,109))
            for dx in (6,20):
                pg.draw.circle(image,(242,196,107),(x+dx,y+6),2)
    for y in (23,39):
        for shift,width,color in ((3,10,ink),(0,6,(255,231,165))):
            pg.draw.lines(image,color,False,[(53,y+shift),(70,y+10+shift),(87,y+shift)],width)
    return pg.transform.rotate(image,{(0,1):0,(1,0):90,(0,-1):180,(-1,0):270}[side])


@lru_cache(maxsize=8)
def door_source(pg,side=(0,1)):
    image=threshold(pg,side)
    return (f'interior-threshold:{side}',2,pg.image.tobytes(image,'RGBA'),*image.get_size())


def door_bounds(camera,row):
    """Use the wall plane and the real landing's lateral offset, even in a corner bay."""
    space=camera.space
    x,y,dx,dy=space.threshold(row.uid)
    a,b=space.local(x+.5+dx*.5,y+.5+dy*.5)
    across=.97
    # Start inside the 18 cm perimeter so visibility cannot cut the outer step off.
    if dx:
        u=a/1000-dx*.68
        v=row.bounds[3]-.2
        w,h=.50,across
    else:
        u=(row.bounds[0]+row.bounds[2])*.5
        v=b/1000-dy*.68
        w,h=across,.50
    return (dx,dy),(u-w,v-h,u+w,v+h)


def wall_return(rect,parts,viewer,scale):
    """Add a bevel on the viewer side of each *observed* wall fragment.

    Never bridge a gap along a wall. Adjacent floor detail fragments stop up
    to 1/8 m short of a wall, so the sill closes that narrow unpainted seam.
    """
    x,y,r,b=rect
    amount=.15*scale
    if r-x>b-y:
        dx=0.
        dy=amount if viewer[1]>(y+b)*.5 else -amount
    else:
        dy=0.
        dx=amount if viewer[0]>(x+r)*.5 else -amount

    def extend(row):
        a,b,c,d=row
        return a+min(0.,dx), b+min(0.,dy), c+max(0.,dx), d+max(0.,dy)
    return extend(rect),tuple(extend(p) for p in parts)


def fit_object(bounds, source, row, scale, walls):
    """Keep tall cutouts readable even when backed against a north wall.

    The base, portal and collision always use the real fixture rectangle.
    Use only already visible wall fragments, never remote plan geometry.
    """
    x0,y0,x1,y1=bounds
    width,height=x1-x0,(y1-y0)*row.height_ratio
    cx=(x0+x1)/2
    if row.kind=='exit':
        # Leave a visible sill either side of the arriving player's boots.
        width,height = width*1.65,height*1.65
        y1+=.18*scale
    if row.kind=='furniture' and not row.flat:
        if row.content_id == "core:lamp_stand_piece":
            # The light's pedestal is narrow. Its branches and flame spread
            # above head height, well outside the floor contact rectangle.
            width = max(width, 1.28*scale)
            height = max(height, 1.95*scale)
        if row.content_id=='core:scroll_bookcase_piece':
            height=max(height,1.97*scale)
        # An upright cabinet against a partition projects toward the
        # viewer. Shift the painting, never the solid base or LOS mask.
        projected = min(height, width*source[4]/source[3])
        if projected>y1-y0:
            for a,b,c,d in walls.intersect((x0,y1-projected,x1,y0)):
                if c-a>width*.25:
                    y1=max(y1,min(y0,d+.04*scale)+projected)
    factor=min(width/source[3],height/source[4])
    sw,sh=source[3]*factor,source[4]*factor
    return cx-sw/2,y1-sh,cx+sw/2,y1
