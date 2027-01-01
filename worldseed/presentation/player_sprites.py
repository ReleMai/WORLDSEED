"""PixelLab player plates. Columns run S, SE, E, NE, N, NW, W, SW.
The walk starts with a standing row. Separate actions start at phase zero.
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
TAILORED = frozenset(('core:watch_mail','core:pasture_winter_coat','core:quilted_jerkin','core:iron_helmet',
                      'core:plated_mining_gauntlets'))


HAIR = frozenset(('dreadlocks', 'braided_bun', 'undercut'))


@lru_cache(maxsize=48)
def sheet(pg, sex, layer):
    return pg.image.load(str(ROOT / f'{sex}_{layer}.png'))


def plate(pg, sex, col, row, layer):
    return sheet(pg, sex, layer).subsurface((col*96, row*96, 96, 96))


@lru_cache(maxsize=256)
def dyed(pg, sex, col, row, layer, color):
    """Retain transparent holes and the fold highlights of this exact pose."""
    original = plate(pg, sex, col, row, layer)
    value = pg.transform.grayscale(original)
    light = 185 if layer in ('skin','linen','town_linen','civic_skin') else 100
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
        self.dune_mail = look.dune_mail and bool(self.gear.get('body'))

    def layer(self, name, dye=None):
        if dye:
            return dyed(self.pg,self.sex,self.col,self.row,name,dye)
        return plate(self.pg,self.sex,self.col,self.row,name)

    def trail_run(self):
        """Keep the full articulated outfit when any required layer is missing."""
        look = self.look
        if (look.pose.action != 'sprint' or look.pose.phase < 0
                or not look.player or look.resident or look.cargo
                or look.uniform or look.watch_torch or look.dune_mail
                or look.skin != COLORS['sand'] or look.hair_color != COLORS['chestnut']
                or look.eyes != COLORS['hazel'] or look.hair != 'swept'
                or look.scar != 'none' or look.facial_hair != 'none'
                or (self.gear and self.gear != {'body': 'core:quilted_jerkin'})):
            return None
        row = look.pose.phase % 8
        body = plate(self.pg, self.sex, self.col, row, 'run_body').copy()
        if self.gear:
            body.blit(plate(self.pg, self.sex, self.col, row, 'run_quilted_jerkin'), (0, 0))
        return body

    def body(self):
        s = self.layer('body').copy()
        if self.look.skin != COLORS['sand']:
            s.blit(self.layer('skin',self.look.skin),(0,0))
        if self.look.hair_color != COLORS['chestnut']:
            s.blit(self.layer('hair',self.look.hair_color),(0,0))
        if self.gear.get('shirt') or self.look.resident:
            s.blit(self.layer('linen',self.look.tunic),(0,0))
        if self.sex == 'female' and self.look.hair in HAIR and not self.gear.get('head'):
            # Clear the trailing tie before drawing a new cut in profile.
            if self.col in (1,2,3,5,6,7):
                dx,dy = self.offset()
                s.fill((0,0,0,0),((22 if self.col < 4 else 56)+dx,19+dy,17,9))
        return s

    def offset(self):
        def crown(row):
            head = plate(self.pg,self.sex,self.col,row,'body').subsurface((0,0,96,18))
            return head.get_bounding_rect().midtop
        x,y = crown(0)
        a,b = crown(self.row)
        return a-x,b-y

    def hair(self, surface, origin=0):
        style = self.look.hair
        if style not in HAIR or self.gear.get('head'):
            return
        dx,dy = self.offset() if self.row else (0,0)
        if self.look.hair_color == COLORS['chestnut']:
            locks = plate(self.pg,self.sex,self.col,0,style)
        else:
            locks = dyed(self.pg,self.sex,self.col,0,style,self.look.hair_color)
        surface.blit(locks,(origin+dx,dy))

    def wear(self, surface, slot):
        layer, original = KIT[slot]
        item = self.gear.get(slot)
        if slot == 'body' and self.dune_mail:
            surface.blit(self.layer('dune_mail'),(0,0))
        elif slot == 'body' and not item and self.gear.get('shirt'):
            surface.blit(self.layer('town_linen', self.look.tunic),(0,0))
        elif item == 'core:alder_robe':
            surface.blit(self.layer('civic_doublet'),(0,0))
        elif item in TAILORED:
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
        return bool(self.gear.get('head')) or (look.hair != 'swept' and look.hair not in HAIR)
