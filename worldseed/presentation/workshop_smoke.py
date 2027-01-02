"""Small drifting wisps above exposed, burning fixtures. No particle history."""
from functools import lru_cache
from math import pi, sin, cos

from worldseed.systems.workshop_fire import HEATED, KILN, FORGES

WIDTH, HEIGHT = 48, 80
FRAMES = 48
MAX_VENTS = 12


@lru_cache(maxsize=4)
def lit_hood(pg,source):
    from pathlib import Path
    key,revision,rgba,w,h=source
    face=pg.image.frombytes(rgba,(w,h),"RGBA")
    fire=pg.image.load(str(Path(__file__).resolve().parents[1]/"assets/smithing/flameFX.png"))
    for x,size in ((.50,.19),(.61,.26),(.71,.16)):
        side=max(1,round(size*h))
        flame=pg.transform.scale(fire.subsurface((64,0,64,64)),(side,side))
        face.blit(flame,flame.get_rect(midbottom=(round(w*x),round(.78*h))))
    return "hot:"+key,revision,pg.image.tobytes(face,"RGBA"),w,h


@lru_cache(maxsize=16)
def cold_source(source):
    """Darken incandescent parts of the authored cutout without touching its atlas entry."""
    key, revision, rgba, width, height = source
    data = bytearray(rgba)
    for j in range(0, len(data), 4):
        red, green, blue, alpha = data[j:j+4]
        if alpha and ((red >= 112 and red > blue*2 and green < red*.91)
                      or (red >= 240 and green >= 210 and blue < 215)):
            ash = 24 + (red+green)//12
            data[j:j+3] = bytes((ash+6,ash+1,ash))
    return "cold:"+key, revision, bytes(data), width, height


@lru_cache(maxsize=FRAMES)
def wisp(step):
    """One soft-edged sprite per chimney. Each tuft thins as it rises."""
    data = bytearray(WIDTH*HEIGHT*4)
    phase = step/FRAMES
    for i in range(10):
        age = (phase+i/10) % 1
        # Curl around the draft, expanding into two plaits near the top.
        a = (age*1.4-phase+i*.1)*2*pi
        x = 23 + (2+6*age)*sin(a) + 6*age
        y = 75 - 69*age
        r = 3 + 10*age
        alpha = 154*(1-age)**.9*min(1,age*13)
        for k in range(3):
            u,v = x+r*.43*cos(k*2.1+a), y+r*.41*sin(k*2.1+a)
            for py in range(max(0,int(v-r)),min(HEIGHT,int(v+r)+1)):
                for px in range(max(0,int(u-r)),min(WIDTH,int(u+r)+1)):
                    d = ((px-u)**2+(py-v)**2)/(r*r)
                    if d>=1:
                        continue
                    j = (py*WIDTH+px)*4
                    opacity = round(alpha*(1-d)**2)
                    if opacity > data[j+3]:
                        shade = round(172+42*age-22*d+10*k)
                        data[j:j+4] = bytes((shade+4,shade,shade-9,opacity))
    return bytes(data)


@lru_cache(maxsize=FRAMES*3)
def _panel_frame(pg, step, height):
    image = pg.image.frombytes(wisp(step),(WIDTH,HEIGHT),"RGBA")
    return pg.transform.smoothscale(image,(round(height*.6),height))


def panel(pg, surface, x, base, height, seconds):
    """Bench coordinates are already clipped to the refractory arch."""
    image = _panel_frame(pg,int(seconds*18)%FRAMES,height)
    surface.blit(image,image.get_rect(midbottom=(x,base)))


def vents(snapshot, commands):
    inside = getattr(snapshot,"interior_scene",None)
    if inside:
        lit = {s.uid for s in getattr(inside,"visible_lights",())}
        if not lit:
            return ()
        fixtures = {"interior:"+row.uid:row for row in inside.objects
                    if row.content_id in HEATED and row.uid in lit}
    else:
        fixtures = {"object:"+fire.vent:fire for fire in getattr(snapshot,"fires",())
                    if getattr(fire,"vent","") and fire.cell in snapshot.current_cells}
    if not fixtures:
        return ()
    halos = {c.visual_id[14:]:c.clip_rects for c in commands
             if c.visual_id.startswith("interior-glow:") and not c.remembered} if inside else {}
    result = []
    for c in commands:
        source = fixtures.get(c.visual_id)
        if not source or c.remembered or not c.clip_rects:
            continue
        left,top,right,bottom = c.bounds
        x = (left+right)/2
        small = not inside and source.embers
        if inside:
            # Reuse the lamp's live floor clips. A remembered wall never leaks a plume.
            clips = halos.get(source.uid,())
            h = min(1.25*(bottom-top),1.55*snapshot.camera.scale)
        else:
            cx,cy,z = source.cell
            scale = snapshot.camera.scale
            # Outdoor props are bottom-centred on the southern edge of the tile.
            clips = tuple((x-scale/2,bottom-(j+1)*scale,x+scale/2,bottom-j*scale)
                          for j in range(4) if (cx,cy-j,z) in snapshot.current_cells)
            h = scale*(1.18 if small else 1.56)
        if not clips:
            continue
        y = top+(bottom-top)*(.29 if small else .23)
        if inside and source.content_id == KILN:
            x += (right-left)*.20
            y = top+(bottom-top)*.10
        elif inside and source.content_id in FORGES:
            # The hood sits against the back wall. Let smoke escape from
            # beneath its lip without crossing the wall's sight boundary.
            y = top+(bottom-top)*.63
        result.append((c.visual_id,(x-.3*h,y-h,x+.3*h,y),clips,.58 if small else .84))
        if len(result)>=MAX_VENTS:
            break
    return tuple(result)


def append_smoke(rows, sources, seconds):
    from .gl_worldspace import MAX_COMMANDS, SpriteCommand
    for i,(uid,bounds,clips,alpha) in enumerate(sources):
        if len(rows)>=MAX_COMMANDS:
            break
        step = (int(seconds*18)+i*17)%FRAMES
        rows.append(SpriteCommand("smoke:"+uid,"workshop-smoke:"+str(step),1,
                                  wisp(step),WIDTH,HEIGHT,bounds,clips,opacity=alpha))
