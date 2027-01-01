"""Fit the registered PixelLab artwork to a pose, in native actor pixels."""
from functools import lru_cache
from math import atan2, degrees, hypot, radians, sin, cos

from .character_attire import _visuals

# Degrees from the painted handle-to-tip axis to vertical. In this space an
# axe's cutting edge faces right. Most inventory art runs from SW to NE.
HANDLE_ANGLES = {
    'core:gilt_stiletto': -135, 'core:hook_blade': -135,
    'core:stores_axe': 30, 'core:red_hatchet': 24, 'core:stone_axe': 39,
    'core:alder_cane': 39, 'core:gaoler_mace': 38, 'core:thorn_pike': 41,
    'core:metal_frame_saw': 45, 'core:tensioned_timber_saw': 45,
    'core:carpenter_brace': 45, 'core:felling_axe': 28,
    'core:garden_dibber': 34, 'core:long_handled_field_hoe': 40,
    'core:harvest_sickle': 39, 'core:winnowing_sickle': 38,
}
# The rock hammer's flat face is on the left in the source art.
STRIKING_FACE_LEFT = {'core:geologists_hammer'}


@lru_cache(maxsize=192)
def artwork(pg, iid, material=''):
    visuals = _visuals()
    path = visuals.resolve(visuals.ref('items',iid))
    if path is None or not path.is_file():
        return None
    source = pg.image.load(str(path))
    if material:
        from .material_finishes import finish
        source = finish(pg, source, iid, material)
    box = source.get_bounding_rect()
    if not box.w:
        return None
    return source.subsurface(box).copy()


@lru_cache(maxsize=256)
def swatch(pg, iid, fallback, material=''):
    """Carry the sprite's material through highlights on moving limbs."""
    if not iid:
        return fallback
    image = artwork(pg,iid,material)
    if image is None:
        return fallback
    r,g,b,_ = pg.transform.average_color(image,consider_alpha=True)
    return tuple(min(255, (base + channel*2)//3) for base,channel in zip(fallback,(r,g,b)))


@lru_cache(maxsize=256)
def panel(pg, iid, width, height, back=False, material=''):
    image = artwork(pg,iid,material)
    if image is None:
        return None
    if back:
        image = pg.transform.flip(image,True,False)
    return pg.transform.smoothscale(image,(width,height))


def chest(f, walk=False):
    """Seat the garment between the shoulders and belt without covering wrists."""
    if f.body in ("core:alder_robe", "core:counting_vest") and not f.look.uniform:
        # Work and combat use the articulated jacket. The walking plates use
        # the same brocade with their own shoulder and belt coordinates.
        if walk:
            from .exchange_art import jacket
            width = (10 if f.female else 12) - round(4 * abs(f.x))
            jacket(f, lambda x, y: (48 + x, 24 + y), width, 14 if f.coat else 5)
        return
    if not f.body or f.body=='core:leather_vest' or f.look.uniform or f.y<0:
        return
    w = (18 if f.female else 21)-round(8*abs(f.x))
    h = 30 if f.coat else 24
    image = panel(f.pg,f.body,w,h,material=f.look.material('body'))
    if image is None:
        return
    if walk:
        box = f.art.layer('top').get_bounding_rect()
        x,y = box.centerx,box.top+2
        f.image.blit(image,(x-w//2,y))
    else:
        nx,ny = f.neck
        hx,hy = f.hip
        angle = degrees(atan2(hx-nx,hy-ny))
        image = f.pg.transform.rotate(image,angle)
        f.image.blit(image,image.get_rect(center=((hx+nx)//2,(hy+ny)//2)))


@lru_cache(maxsize=256)
def _upright(pg,iid,length,breadth,material=''):
    original = artwork(pg,iid,material)
    if original is None:
        return None
    upright = pg.transform.rotate(original, HANDLE_ANGLES.get(iid, 45))
    upright = upright.subsurface(upright.get_bounding_rect())
    if iid in STRIKING_FACE_LEFT:
        upright = pg.transform.flip(upright, True, False)
    width = max(5,min(breadth,round(upright.get_width()*length/upright.get_height())))
    return pg.transform.smoothscale(upright,(width,length))


@lru_cache(maxsize=512)
def _rotated(pg,iid,length,breadth,tail,angle,mirror=False,material=''):
    upright = _upright(pg,iid,length,breadth,material)
    if upright is None:
        return None
    if mirror:
        upright = pg.transform.flip(upright, True, False)
    # Pick an actual handle pixel instead of assuming the axe head is symmetric.
    y = length-tail-1
    points = [x for x in range(upright.get_width()) if upright.get_at((x,y)).a>=100]
    x = points[len(points)//2] if points else upright.get_width()//2
    dx,dy = x-upright.get_width()/2, y-length/2
    a = radians(angle)
    image = pg.transform.rotate(upright,angle)
    return image, (round(dx*cos(a)+dy*sin(a)), round(dy*cos(a)-dx*sin(a)))


def held(f, iid, hand, tip, tail, breadth, *, facing, material=''):
    """Orient the item about the actual grasp, including a moving work handle."""
    x,y = hand
    dx,dy = tip[0]-x,tip[1]-y
    angle = round(degrees(atan2(-dx,-dy)))
    length = max(7,round(hypot(dx,dy))) + tail
    # Use the stance, never the current tip position. An overhead backswing
    # crosses the vertical twice without turning the blade in the hand.
    result = _rotated(f.pg,iid,length,breadth,tail,angle,facing < 0,material)
    if result is None:
        return False
    image,(ox,oy) = result
    rect = image.get_rect(center=(x-ox,y-oy))
    # Preserve the foot anchor and one-pixel safety margin during a long swing.
    old = f.image.get_clip()
    f.image.set_clip(old.clip((1,1,94,93)))
    f.image.blit(image,rect)
    f.image.set_clip(old)
    return True
