"""PixelLab player plates. Columns run S, SE, E, NE, N, NW, W, SW.
The walk starts with a standing row. Separate actions start at phase zero.
"""
from functools import lru_cache
from pathlib import Path

from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_attire import FABRIC, INK, ramp
from .field_gear import swatch
from .material_finishes import finish

ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'sprites' / 'player_motion'
DUEL_CELL = (160, 120)
DIRECTIONS = ((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1))
KIT = {
    'legs': ('bottoms','core:leather_leggings'),
    'body': ('top','core:leather_vest'),
    'abdomen': ('waist','core:leather_sash'),
    'hands': ('arms','core:leather_bracers'),
    'head': ('head','core:bark_lined_forester_hood'),
}
BOOT = 'core:walking_boot'
STARTER_DYES = {'hearth': COLORS['teal'], 'forester': COLORS['pine'], 'watch': COLORS['indigo']}
STARTER_BOOTS = {'hearth': 'core:hide_shoe', 'forester': BOOT, 'watch': BOOT}
_CUTS = {'trail_mantle': 'forester', 'city_doublet': 'watch'}
# Centre and tolerance of each painted fabric palette. Warm piping, sleeves
# and ink outside those shades retain their original colours when dyed.
_TUNIC_COLORS = {
    'hearth_tunic': ((32, 85, 96, 127), (32, 39, 40, 128)),
    'forester_tunic': ((36, 82, 66, 127), (18, 40, 32, 128)),
    'watch_tunic': ((34, 68, 132, 127), (28, 42, 70, 128)),
}
TAILORED = frozenset(('core:watch_mail','core:pasture_winter_coat','core:quilted_jerkin','core:iron_helmet',
                      'core:plated_mining_gauntlets'))


HAIR = frozenset(('dreadlocks', 'braided_bun', 'undercut'))


def starter_style(look):
    """The saved cut selects artwork. The worn slots still decide what is visible."""
    return _CUTS.get(look.clothes, 'hearth') if look.player else ''


def starter_shoe_style(style, item):
    if style and item == STARTER_BOOTS[style]:
        return style
    return 'hearth' if style and item == STARTER_BOOTS['hearth'] else ''


@lru_cache(maxsize=68)
def sheet(pg, sex, layer):
    return pg.image.load(str(ROOT / f'{sex}_{layer}.png'))


def _source(pg, sex, col, row, layer):
    w, h = DUEL_CELL if layer.startswith('arena') else (96, 96)
    return sheet(pg, sex, layer).subsurface((col*w, row*h, w, h))


_PATTERNS = {layer: item for layer, item in KIT.values() if layer not in ('top', 'waist')}
_PATTERNS.update(shoes=BOOT, quilted_jerkin='core:quilted_jerkin',
                 run_quilted_jerkin='core:quilted_jerkin')


def plate(pg, sex, col, row, layer):
    if item := _PATTERNS.get(layer):
        return finished_layer(pg, sex, col, row, layer, item, '')
    return _source(pg, sex, col, row, layer)


_NEW_DYES = {'core:quilted_jerkin', 'core:pasture_winter_coat', 'core:layered_winter_trousers',
             'core:marshal_plate', 'core:iron_lamellar_vest', 'core:wool_lined_mitts',
             'core:layered_paper_coat', 'core:patched_jerkin'}


def finished_layer(pg, sex, col, row, layer, item, material, dye=None):
    # Don't evict fitted armour while reading the already finished starter
    # layers. Each has its own painted seams and a cached source or dye.
    if not material and (layer == 'town_linen' or layer.endswith(('_tunic', '_breeches', '_boots'))):
        if dye:
            return dyed(pg, sex, col, row, layer, dye)
        return _source(pg, sex, col, row, layer)
    return _fitted(pg, sex, col, row, layer, item, material, dye)


@lru_cache(maxsize=384)
def _fitted(pg, sex, col, row, layer, item, material, dye):
    # Work from the isolated garment, never the composite actor. Skin, hair
    # and neighboring equipment can share the same native palette.
    from .garment_patterns import CHESTS, tailor
    source = _source(pg, sex, col, row, layer)
    if material:
        mask = {'top': 'vest_plate', 'dune_mail': 'dune_mail'}.get(layer, item)
        source = finish(pg, source, mask, material)
    elif item in _NEW_DYES and layer != 'dune_mail':
        source = dyed(pg, sex, col, row, layer, FABRIC[item])
    elif dye:
        source = dyed(pg, sex, col, row, layer, dye)
    if layer == 'dune_mail':
        return source
    if layer == 'top' and item in CHESTS:
        from .torso_fit import fitted_vest
        return fitted_vest(pg, source, item, sex, col, row, material)
    if layer in ('bottoms', 'shoes'):
        from .leg_fittings import tailor_legs
        return tailor_legs(pg, source, item, material, sex, col, row)
    return tailor(pg, source, item, sex, DIRECTIONS[col], material)


@lru_cache(maxsize=256)
def dyed(pg, sex, col, row, layer, color):
    """Retain transparent holes and the fold highlights of this exact pose."""
    original = _source(pg, sex, col, row, layer)
    value = pg.transform.grayscale(original)
    if layer.startswith(('clips_', 'run_', 'arena_')):
        light = {'tunic': 185, 'breeches': 80, 'boots': 90}.get(layer.split('_', 1)[1], 100)
    else:
        light = 185 if layer in ('skin','linen','town_linen','civic_skin') else 100
    # Scale each channel after applying the dye, retaining warm highlights.
    value.fill(color, special_flags=pg.BLEND_RGB_MULT)
    extra = value.copy()
    for _ in range(255 // light - 1):
        value.blit(extra, (0,0), special_flags=pg.BLEND_RGB_ADD)
    gain = round(255*((255/light)%1))
    extra.fill((gain,)*3, special_flags=pg.BLEND_RGB_MULT)
    value.blit(extra, (0,0), special_flags=pg.BLEND_RGB_ADD)
    if palette := _TUNIC_COLORS.get(layer.removeprefix('run_')):
        pg.transform.threshold(value, original, *palette, set_color=None, set_behavior=2)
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


# Rows with the wearer's right foot on screen right. The eight painted
# columns are independent takes, so the crossing frame differs by bearing.
_RIGHT_FOOT_ON_RIGHT = (
    (), (6, 7, 8), (5, 6, 7, 8), (0, 1, 5, 6, 7, 8),
    range(9), (0, 1, 2, 3, 4, 5), (1, 2, 3, 4), (2, 3, 4),
)


@lru_cache(maxsize=144)
def joints(pg, sex, col, row):
    dx,dy = DIRECTIONS[col]
    # A stride swaps which limb leads in profile, while the front-facing
    # poses keep the character's right hand on screen left.
    reverse = dy < 0 if dy else (dx > 0) == (row in (2,3,4))
    arms = _pairs(pg,_source(pg,sex,col,row,'arms'),reverse)
    feet_reversed = row in _RIGHT_FOOT_ON_RIGHT[col]
    feet = _pairs(pg,_source(pg,sex,col,row,'shoes'),feet_reversed)
    return arms,feet


@lru_cache(maxsize=144)
def _painted_palms(pg, sex, col, row):
    """A missing palm is behind the torso. Never split the remaining hand."""
    gloves = _source(pg, sex, col, row, 'plated_mining_gauntlets')
    parts = pg.mask.from_surface(gloves, 0).connected_components(10)
    boxes = sorted((part.get_bounding_rects()[0] for part in parts), key=lambda b: b.centerx)
    arms, _ = joints(pg, sex, col, row)

    def palm(box):
        y = box.bottom - 4
        strip = gloves.subsurface((box.left, y-1, box.width, 3)).get_bounding_rect()
        return box.left + strip.centerx, y

    if len(boxes) == 1:
        near = palm(boxes[0])
        return (near, None) if DIRECTIONS[col][0] > 0 else (None, near)
    left, right = palm(boxes[0]), palm(boxes[-1])
    return (left, right) if arms[0].centerx < arms[1].centerx else (right, left)


@lru_cache(maxsize=144)
def wrist_points(pg, sex, col, row):
    """Continue the hand's arc behind the body until it reappears."""
    palms = _painted_palms(pg, sex, col, row)
    if None not in palms:
        return palms
    side = palms.index(None)
    dx, dy = DIRECTIONS[col]
    far = 48 + dx * dy * 7, 55
    if row:
        def neighbour(step):
            for distance in range(1, 8):
                key = 1 + (row-1 + step*distance) % 8
                visible = _painted_palms(pg, sex, col, key)[side]
                if visible:
                    return distance, visible
            return 1, far
        back, a = neighbour(-1)
        ahead, b = neighbour(1)
        t = back/(back+ahead)
        # The hand dips at the passing pose, then rises toward the next key.
        far = (round(a[0]+(b[0]-a[0])*t),
               round(a[1]+(b[1]-a[1])*t + 16*t*(1-t)))
    # A missing palm is occluded. On diagonal strides the projected arc
    # between two visible keys can otherwise land outside the narrow hip.
    body = _source(pg, sex, col, row, 'body')
    x, y = far
    hip = body.subsurface((0, y, 96, 1)).get_bounding_rect()
    far = max(hip.left+2, min(x, hip.right-3)), y
    return tuple(palm or far for palm in palms)


def _blit_limb(pg, surface, layer, screen_left, *, boot=None):
    """Keep the whole moving boot or glove, including diagonal toes and thumbs."""
    mask = pg.mask.from_surface(layer, 0)
    pieces = sorted(mask.connected_components(), key=lambda piece: piece.count(), reverse=True)
    if len(pieces) >= 2 and pieces[1].count() >= 10:
        left, right = sorted(pieces[:2], key=lambda piece: piece.get_bounding_rects()[0].centerx)
        keep = left if screen_left else right
        # Any detached stitches belong to the nearest sleeve.
        if len(pieces) > 2:
            axis = (left.get_bounding_rects()[0].centerx + right.get_bounding_rects()[0].centerx) // 2
            for part in pieces[2:]:
                if (part.get_bounding_rects()[0].centerx < axis) == screen_left:
                    keep.draw(part, (0, 0))
        image = layer.copy()
        image.blit(keep.to_surface(setcolor='white', unsetcolor=(0,0,0,0)),
                   (0,0), special_flags=pg.BLEND_RGBA_MULT)
        surface.blit(image, (0,0))
    elif boot:
        # The near toe can reach right across the rear instep in profile.
        from .leg_fittings import crossing_boot
        surface.blit(crossing_boot(pg, layer, *boot), (0, 0))
    else:
        surface.blit(layer, (0,0))


@lru_cache(maxsize=144)
def _unshod(pg, sex, col, row, skin):
    """Use the footprint of the low shoe without its cuff, laces and sole."""
    footprint = pg.mask.from_surface(_source(pg, sex, col, row, 'hearth_boots'), 0)
    _, _, shadow, _, light, _ = ramp(skin)
    feet = footprint.to_surface(setcolor=skin, unsetcolor=(0,0,0,0))
    for part in footprint.connected_components(5):
        outline = part.outline()
        if len(outline) >= 3:
            pg.draw.lines(feet, INK, True, outline)
            for x, y in outline:
                if y > 0 and part.get_at((x, y-1)) and (y == 95 or not part.get_at((x, y+1))):
                    feet.set_at((x, y-1), shadow)
            box = part.get_bounding_rects()[0]
            dx, dy = DIRECTIONS[col]
            if dy > 0 and box.width < 20:
                tip = box.bottom-3
                center = box.centerx + dx*2
                for x in range(center-2, center+3):
                    if part.get_at((x, tip)) and part.get_at((x, tip+1)):
                        feet.set_at((x, tip), light if (center-x)%2 == 0 else shadow)
    return feet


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
        self.style = starter_style(look)
        self.starter_tunic = bool(self.style) and self.gear.get('shirt') == 'core:linen_shirt'

    def layer(self, name, dye=None):
        if dye:
            return dyed(self.pg,self.sex,self.col,self.row,name,dye)
        return plate(self.pg,self.sex,self.col,self.row,name)

    def garment(self, slot, layer, dye=None):
        if slot in self.gear:
            return finished_layer(self.pg, self.sex, self.col, self.row, layer, self.gear[slot],
                                  self.look.material(slot), dye)
        return self.layer(layer, dye)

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
            body.blit(finished_layer(self.pg, self.sex, self.col, row, 'run_quilted_jerkin',
                                     self.gear['body'], look.material('body')), (0, 0))
        return body

    def body(self):
        s = self.layer('body').copy()
        if self.look.skin != COLORS['sand']:
            s.blit(self.layer('skin',self.look.skin),(0,0))
        if self.look.hair_color != COLORS['chestnut']:
            s.blit(self.layer('hair',self.look.hair_color),(0,0))
        if self.custom_head and self.look.pose.action in ('idle', 'walk'):
            # Remove the original face and tie before dressing. Cropping the
            # composite here used to take a rectangular bite out of a pauldron.
            x,y = self.crown()
            s.fill((0,0,0,0),(0,0,96,y+21))
            if self.sex == 'female' and self.col not in (0,4):
                depth = 6 if self.col in (2,6) else 4
                s.fill((0,0,0,0),(x-20 if self.col < 4 else x+5,y+21,15,depth))
        if self.gear.get('shirt') or self.look.resident:
            s.blit(self.garment('shirt','linen',self.look.tunic),(0,0))
        if self.sex == 'female' and self.look.hair in HAIR and not self.gear.get('head'):
            # Clear the trailing tie before drawing a new cut in profile.
            if self.col in (1,2,3,5,6,7):
                dx,dy = self.offset()
                s.fill((0,0,0,0),((22 if self.col < 4 else 56)+dx,19+dy,17,9))
        return s

    def crown(self, row=None):
        body = plate(self.pg,self.sex,self.col,self.row if row is None else row,'body')
        return body.subsurface((0,0,96,18)).get_bounding_rect().midtop

    def offset(self):
        x,y = self.crown(0)
        a,b = self.crown()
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
        if slot == 'body' and self.starter_tunic:
            # Keep the painted cuffs and hem beneath the actual equipped coat.
            dye = self.look.tunic if self.look.tunic != STARTER_DYES[self.style] else None
            surface.blit(self.garment('shirt', self.style + '_tunic', dye), (0,0))
        if slot == 'body' and self.dune_mail:
            surface.blit(self.garment(slot, 'dune_mail'),(0,0))
        elif slot == 'body' and not item and self.gear.get('shirt') and not self.starter_tunic:
            surface.blit(self.garment('shirt','town_linen', self.look.tunic),(0,0))
        elif slot == 'legs' and self.style and item == 'core:canvas_trousers':
            surface.blit(self.garment(slot, self.style + '_breeches'), (0,0))
        elif item == 'core:alder_robe':
            surface.blit(self.garment(slot, 'civic_doublet'),(0,0))
        elif item in ('core:wool_lined_mitts', 'core:riveted_work_gloves'):
            # The bracer layer ends before the knuckles. Use the full glove cut.
            surface.blit(self.garment(slot, 'plated_mining_gauntlets', FABRIC[item]), (0,0))
        elif item in TAILORED:
            surface.blit(self.garment(slot, item[5:]),(0,0))
        elif item:
            dye = None
            if item != original and not self.look.material(slot):
                dye = swatch(self.pg,item,FABRIC.get(item,(140,110,90)))
            if item in ('core:layered_paper_coat', 'core:sailcloth_travel_coat'):
                from .torso_fit import coat_skirt
                surface.blit(coat_skirt(self.pg, self.sex, self.col, self.row, item), (0,0))
            surface.blit(self.garment(slot,layer,dye),(0,0))
            if (slot == 'body' and self.gear.get('shirt') and item != original
                    and item not in ('core:layered_paper_coat', 'core:sailcloth_travel_coat')):
                from .torso_fit import cuffs
                surface.blit(cuffs(self.pg, self.sex, self.col, self.row, self.look.tunic), (0,0))

    def _shoe(self, slot, item):
        style = starter_shoe_style(self.style, item)
        if style:
            return self.garment(slot, style + '_boots')
        dye = None if item == BOOT else swatch(self.pg, item, FABRIC.get(item, (120,90,60)))
        return self.garment(slot, 'shoes', dye)

    def shoes(self, surface, feet):
        right, left = self.gear.get('right_foot'),self.gear.get('left_foot')
        if right == left and self.look.material('right_foot') == self.look.material('left_foot'):
            if right:
                surface.blit(self._shoe('right_foot', right), (0,0))
            return
        # A single boot follows its leg as the projected foot order reverses.
        for i,item in enumerate((right,left)):
            slot = 'right_foot' if i == 0 else 'left_foot'
            # A single equipped boot must not leave the base model's painted
            # brown slipper looking like a second item on the exposed foot.
            layer = self._shoe(slot, item) if item else _unshod(
                self.pg, self.sex, self.col, self.row, self.look.skin)
            _blit_limb(self.pg, surface, layer, feet[i].centerx < feet[1-i].centerx,
                       boot=(self.sex, self.col, self.row, i))

    def palms(self):
        return _painted_palms(self.pg, self.sex, self.col, self.row)

    def gloves(self, surface):
        """Follow the visible forearm and fingers before putting tools in hand."""
        arms, _ = joints(self.pg, self.sex, self.col, self.row)
        for i, prefix in enumerate(('right_', 'left_')):
            if self.palms()[i] is None:
                continue
            for slot, cut in ((prefix+'arm', 'arms'), (prefix+'hand', 'plated_mining_gauntlets')):
                if item := self.gear.get(slot):
                    layer = self.garment(slot, cut, FABRIC.get(item))
                    _blit_limb(self.pg, surface, layer, arms[i].centerx < arms[1-i].centerx)

    @property
    def custom_head(self):
        look = self.look
        if self.gear.get('head') in (KIT['head'][1],'core:iron_helmet'):
            return False
        return bool(self.gear.get('head')) or (look.hair != 'swept' and look.hair not in HAIR)
