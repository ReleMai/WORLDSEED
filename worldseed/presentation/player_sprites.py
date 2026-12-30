"""PixelLab player plates. Columns run S, SE, E, NE, N, NW, W, SW.
Row zero stands and rows 1–8 follow distance travelled.
"""
from functools import lru_cache
from pathlib import Path

from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_attire import FABRIC
from .field_gear import swatch

ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'sprites' / 'player_motion'
DIRECTIONS = ((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1))
KIT = {
    'legs': ('bottoms','core:leather_leggings'),
    'body': ('top','core:leather_vest'),
    'abdomen': ('waist','core:leather_sash'),
    'hands': ('arms','core:leather_bracers'),
    'head': ('head','core:bark_lined_forester_hood'),
}
BOOT = 'core:walking_boot'
TAILORED = frozenset(('core:watch_mail','core:pasture_winter_coat','core:iron_helmet',
                      'core:plated_mining_gauntlets'))


@lru_cache(maxsize=28)
def sheet(pg, sex, layer):
    return pg.image.load(str(ROOT / f'{sex}_{layer}.png'))


def plate(pg, sex, col, row, layer):
    return sheet(pg, sex, layer).subsurface((col*96, row*96, 96, 96))


@lru_cache(maxsize=256)
def dyed(pg, sex, col, row, layer, color):
    """Retain transparent holes and the fold highlights of this exact pose."""
    original = plate(pg, sex, col, row, layer)
    value = pg.transform.grayscale(original)
    light = 185 if layer in ('skin','linen') else 100
    # Scale each channel after applying the dye, retaining warm highlights.
    value.fill(color, special_flags=pg.BLEND_RGB_MULT)
    extra = value.copy()
    if light == 100:
        value.blit(extra, (0,0), special_flags=pg.BLEND_RGB_ADD)
    gain = round(255*((255/light)%1))
    extra.fill((gain,)*3, special_flags=pg.BLEND_RGB_MULT)
    value.blit(extra, (0,0), special_flags=pg.BLEND_RGB_ADD)
    return value


def _pairs(pg, image, reverse):
    """Resolve the near and far limb from the fitted plate, including overlaps."""
    parts = sorted(pg.mask.from_surface(image, 40).get_bounding_rects(),
                   key=lambda r:r.w*r.h, reverse=True)
    if len(parts)>=2 and parts[1].width*parts[1].height>=14:
        left, right = sorted(parts[:2], key=lambda b:b.centerx)
    else:
        box = image.get_bounding_rect()
        left, right = box.copy(), box.copy()
        left.width = max(1,box.width//2)
        right.left = left.right
        right.width = max(1,box.right-right.left)
    return (right,left) if reverse else (left,right)


@lru_cache(maxsize=144)
def joints(pg, sex, col, row):
    dx,dy = DIRECTIONS[col]
    # A stride swaps which limb leads in profile, while the front-facing
    # poses keep the character's right hand on screen left.
    reverse = dy < 0 if dy else (dx > 0) == (row in (2,3,4))
    arms = _pairs(pg,plate(pg,sex,col,row,'arms'),reverse)
    feet = _pairs(pg,plate(pg,sex,col,row,'shoes'),dy < 0 if dy else not reverse)
    return arms,feet


class Wardrobe:
    def __init__(self, pg, look):
        from .actor_poses import heading
        self.pg = pg
        self.look = look
        self.sex = 'female' if look.sex == 'female' else 'male'
        self.col = DIRECTIONS.index(heading(look.pose.dx,look.pose.dy))
        self.row = (1+look.pose.phase%8 if look.pose.action=='walk' and look.pose.phase>=0 else 0)
        self.gear = dict(look.gear)

    def layer(self, name, dye=None):
        if dye:
            return dyed(self.pg,self.sex,self.col,self.row,name,dye)
        return plate(self.pg,self.sex,self.col,self.row,name)

    def body(self):
        s = self.layer('body').copy()
        if self.look.skin != COLORS['sand']:
            s.blit(self.layer('skin',self.look.skin),(0,0))
        if self.look.hair_color != COLORS['chestnut']:
            s.blit(self.layer('hair',self.look.hair_color),(0,0))
        if self.gear.get('shirt') or self.look.resident:
            s.blit(self.layer('linen',self.look.tunic),(0,0))
        return s

    def wear(self, surface, slot):
        layer, original = KIT[slot]
        item = self.gear.get(slot)
        if item in TAILORED:
            surface.blit(self.layer(item[5:]),(0,0))
        elif item:
            dye = None if item == original else swatch(self.pg,item,FABRIC.get(item,(140,110,90)))
            surface.blit(self.layer(layer,dye),(0,0))

    def shoes(self, surface, feet):
        right, left = self.gear.get('right_foot'),self.gear.get('left_foot')
        if right == left:
            if right:
                surface.blit(self.layer('shoes',None if right==BOOT else swatch(self.pg,right,FABRIC.get(right,(120,90,60)))),(0,0))
            return
        # A single boot follows its leg as the projected foot order reverses.
        cut = (feet[0].centerx+feet[1].centerx)//2
        for i,item in enumerate((right,left)):
            if item:
                start,end = (0,cut) if feet[i].centerx < feet[1-i].centerx else (cut,96)
                layer = self.layer('shoes',None if item==BOOT else swatch(self.pg,item,FABRIC.get(item,(120,90,60))))
                surface.blit(layer,(start,0),(start,0,end-start,96))

    @property
    def custom_head(self):
        look = self.look
        if self.gear.get('head') in (KIT['head'][1],'core:iron_helmet'):
            return False
        return bool(self.gear.get('head')) or look.hair != 'swept'
