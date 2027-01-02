"""World-scale furniture, workstations and lights for indoor and outdoor use."""
from functools import lru_cache

from .yard_art import timber
from .furniture_art import furniture_plate


# The indoor catalog contains full paintings for many tools that formerly
# showed a small abstract map icon outdoors. Each alias is presentation only.
_ALIASES = {
    'bed':'single_bed', 'workbench':'joiners_workbench', 'stone_hearth':'house_hearth',
    'storage_basket':'wicker_hamper', 'wood_storage_box':'house_chest',
    'wood_chest':'ironbound_coffer', 'tanning_frame':'tanning_rack',
    'crude_work_surface':'carpenter_bench', 'reed_screen':'partition_screen',
    'smith_bench':'toolmakers_workbench','sawbench':'joiners_workbench',
    'jeweler_bench':'toolmakers_workbench',
    'apothecary_shelf':'bottle_shelf','fish_smoker':'smoke_rack',
    'mine_lamp_post':'lamp_stand',
    'brew_bucket':'water_barrel','bark_tub':'water_barrel','logging_tool_rack':'smith_tool_rack',
}
_WORKTOPS = {'herbalist_table','butcher_table','masonry_bench','pottery_wheel',
             'anvil','bellows','spinning_wheel'}
_RACKS = {'smoke_rack','tanning_rack','drying_rack'}
_LAMPS = {'lamp_stand','brazier','campfire'}
_SHELVES = {'smith_tool_rack':'claw_hammer','bread_rack':'bread',
            'butcher_hooks':'carved_bone_hook',
            'bottle_shelf':'bitter_herbal_extract','mason_tools':'mason_hand_hammer',
            'net_rack':'fishing_net'}
_PROPS = {
    'hearth_wood':'wood', 'woodpile':'wood','wood_shavings':'wood_pieces',
    'carpenter_offcuts':'wood_pieces','metal_scrap':'metal_scraps',
    'flour_sacks':'flour','yarn_basket':'spun_yarn','cloth_roll':'woven_cloth',
    'hide_stack':'hide','cutting_board':'stone_knife',
    'herb_bundle':'medicinal_herb','stone_chips':'stone_flake','fish_basket':'smoked_fish',
    'domestic_crockery':'clay_pot','laundry_basket':'woven_cloth',
    'pantry_crate':'bread','grain_sacks':'wheat','fish_cleaning_table':'smoked_fish',
    'net_mending_bench':'knotted_cast_net','ore_pile':'iron_ore','haystack':'wheat',
    'coal_bin':'stone','stone_cutting_yard':'iron_chisel',
}


def _prop(pg,materials,visuals,kind):
    if kind=='chopping_block':
        from .yard_art import yard_surface
        return yard_surface(pg,('chopping_block',))
    """Build decorative clusters from catalog illustrations, never live stock."""
    sprite=pg.Surface((96,96),pg.SRCALPHA)
    if kind in ('water_barrel','keg_stack'):
        from .yard_art import yard_surface
        barrel=yard_surface(pg,('barrel',))
        if kind=='water_barrel':
            return barrel
        for point in ((0,32),(41,32),(21,1)):
            sprite.blit(pg.transform.smoothscale(barrel,(55,59)),point)
        return sprite
    item=_SHELVES.get(kind) or _PROPS[kind]
    path=visuals.resolve(visuals.ref('items','core:'+item))
    if path is None:
        return None
    _,_,rgba,w,h=materials.asset(path)
    icon=pg.image.frombytes(rgba,(w,h),'RGBA')
    icon=icon.subsurface(icon.get_bounding_rect(20))
    def place(x,y,size):
        scale=size/max(1,*icon.get_size())
        dims=tuple(max(1,round(n*scale)) for n in icon.get_size())
        sprite.blit(pg.transform.smoothscale(icon,dims),(x-dims[0]//2,y-dims[1]))
    if kind in _SHELVES:
        for x in (8,86): timber(pg,sprite,(x,9),(x,90))
        for y in (45,83):
            timber(pg,sprite,(4,y),(91,y),9)
            for x in (29,64):place(x,y-3,34)
    elif kind in ('cutting_board','net_mending_bench','fish_cleaning_table','stone_cutting_yard'):
        for x in (14,81):timber(pg,sprite,(x,57),(x,89))
        for y in (39,51,63):timber(pg,sprite,(5,y),(90,y),13)
        place(48,57,70)
    elif kind in ('laundry_basket','yarn_basket','fish_basket','pantry_crate','coal_bin'):
        pg.draw.rect(sprite,(53,37,31),(5,32,86,58))
        for x in (23,48,72):place(x,48,40)
        for y in (50,66,82):timber(pg,sprite,(7,y),(88,y),15)
        for x in (12,82):timber(pg,sprite,(x,44),(x,87),9)
    else:
        for x,y in ((27,88),(69,88),(48,61)):
            place(x,y,51)
    return sprite


def _worktop(pg,s,kind):
    rect, oval, line = pg.draw.rect, pg.draw.ellipse, pg.draw.line
    for x in (16,80):
        timber(pg,s,(x,50),(x,90),11)
    for y in (44,56,68):
        timber(pg,s,(6,y),(90,y),12)
    rect(s,(48,32,26),(5,73,87,5))
    if kind=='anvil':
        pg.draw.polygon(s,(39,38,36),((16,56),(24,46),(35,41),(32,25),(14,22),
            (1,12),(26,12),(27,7),(89,7),(89,23),(68,25),(62,41),(82,50),(82,56)))
        pg.draw.polygon(s,(103,110,115),((28,49),(41,40),(37,22),(66,22),(57,39),(71,49)))
        rect(s,(84,91,105),(28,10,59,11))
        line(s,(215,221,215),(29,9),(87,9),4)
        line(s,(145,149,149),(7,14),(34,14),4)
        line(s,(165,163,153),(29,50),(67,50),3)
    elif kind=='bellows':
        timber(pg,s,(37,21),(90,6),7)
        timber(pg,s,(42,40),(90,54),7)
        line(s,(53,55,61),(1,31),(31,31),10)
        for i in range(3):
            pg.draw.polygon(s,(94,45,25),((12,32+i*3),(73,12+i*16),(74,29+i*15)))
            line(s,(198,118,62),(14,33+i*3),(72,13+i*16),5)
            pg.draw.circle(s,(255,203,113),(64,16+i*16),3)
    elif kind=='spinning_wheel':
        timber(pg,s,(18,64),(44,24))
        timber(pg,s,(68,64),(44,24))
        for x,y in ((0,28),(28,0),(19,19),(-19,19)):
            line(s,(157,94,52),(43+x,31+y),(43-x,31-y),4)
        pg.draw.circle(s,(66,36,25),(43,31),31,8)
        pg.draw.circle(s,(206,145,79),(43,31),29,4)
        pg.draw.circle(s,(231,175,99),(43,31),6)
        line(s,(227,213,168),(45,31),(89,18),2)
        rect(s,(227,213,168),(81,11,11,22))
    elif kind=='herbalist_table':
        for x,h,c in ((17,17,(132,53,32)),(33,12,(28,113,113)),(49,22,(58,99,32))):
            rect(s,(45,31,26),(x-5,47-h,11,h),border_radius=4)
            rect(s,c,(x-4,49-h,9,h-4),border_radius=3)
            rect(s,(219,155,79),(x-3,42-h,7,5))
            line(s,(238,218,171),(x-2,51-h),(x-2,55-h),2)
        for i in range(7):
            x=53+i*5
            line(s,(103,146,61),(68,46),(x,13+i%3*5),3)
            oval(s,(181,117,173),(x-3,9+i%3*5,7,12))
        oval(s,(77,53,38),(54,39,29,18))
        oval(s,(195,171,119),(56,40,26,8))
        line(s,(223,189,134),(68,44),(86,22),5)
    elif kind=='pottery_wheel':
        oval(s,(55,43,37),(5,34,85,27))
        oval(s,(192,147,94),(5,29,85,25))
        oval(s,(94,45,27),(23,11,46,35))
        oval(s,(183,82,41),(26,11,39,31))
        oval(s,(227,146,79),(31,14,10,23))
        rect(s,(206,102,46),(34,6,23,14))
        oval(s,(242,176,103),(29,4,33,10))
        oval(s,(69,36,22),(34,6,23,6))
    elif kind=='butcher_table':
        rect(s,(72,35,23),(16,39,62,26),border_radius=5)
        rect(s,(208,156,93),(17,39,60,21),border_radius=4)
        pg.draw.polygon(s,(62,58,51),((36,42),(66,24),(57,10),(25,24)))
        pg.draw.polygon(s,(196,197,178),((36,39),(64,23),(57,12),(27,24)))
        timber(pg,s,(55,15),(78,4),7)
        line(s,(248,236,210),(36,40),(65,23),3)
    else:
        for x,y in ((10,30),(43,30),(26,14)):
            rect(s,(55,47,39),(x,y,33,19))
            rect(s,(149,144,124),(x+1,y+1,30,15))
            line(s,(224,213,186),(x+2,y+2),(x+29,y+2),3)
        timber(pg,s,(52,59),(76,29),6)
        line(s,(57,61,62),(60,22),(85,37),12)
        line(s,(166,169,162),(60,17),(85,32),3)


def _rack(pg,s,kind):
    for x in (11,84):
        timber(pg,s,(x,9),(x,88))
    timber(pg,s,(4,14),(92,14))
    timber(pg,s,(6,74),(90,74),7)
    if kind=='tanning_rack':
        for x in (19,73):
            for y in (17,64):
                pg.draw.line(s,(222,192,128),(x,y),(48,41),3)
        points=((22,21),(47,26),(73,20),(66,44),(76,66),(50,60),(21,66),(29,43))
        pg.draw.polygon(s,(167,89,43),points)
        pg.draw.lines(s,(226,163,92),True,points,3)
        pg.draw.lines(s,(106,49,27),False,((29,32),(35,43),(29,56)),4)
    else:
        for x in range(23,79,15):
            y=26+(x%8)
            pg.draw.line(s,(237,202,153),(x,11),(x,y+8),2)
            pg.draw.ellipse(s,(56,34,27),(x-6,y,13,33))
            pg.draw.ellipse(s,(163,71,41) if kind=='smoke_rack' else (168,150,96),(x-5,y+2,10,28))
            pg.draw.line(s,(229,158,104),(x-2,y+4),(x-2,y+19),2)


def _light(pg,s,kind):
    line, rect = pg.draw.line, pg.draw.rect
    y=39 if kind=='lamp_stand' else 66
    if kind=='lamp_stand':
        timber(pg,s,(48,27),(48,82),9)
        for x in (22,74):
            timber(pg,s,(48,69),(x,87),9)
        rect(s,(49,35,23),(29,11,38,37),border_radius=5)
        rect(s,(240,148,50),(34,15,28,29))
        pg.draw.polygon(s,(143,92,47),((20,14),(48,1),(76,14)))
        line(s,(241,181,107),(20,14),(76,14),3)
    elif kind=='brazier':
        for x in (25,71):
            line(s,(48,38,30),(x,89),(96-x,48),9)
        pg.draw.ellipse(s,(64,56,48),(12,44,72,29))
        pg.draw.ellipse(s,(151,92,45),(11,40,74,19))
        y=48
    else:
        for x in range(11,89,17):
            pg.draw.ellipse(s,(61,57,52),(x-10,65+x%7,21,18))
            pg.draw.ellipse(s,(158,146,123),(x-7,66+x%7,13,8))
        timber(pg,s,(19,57),(78,82),11)
        timber(pg,s,(21,82),(77,55),11)
    for x in ((48,) if kind=='lamp_stand' else (29,63,51,38,54)):
        h=21 if kind=='lamp_stand' else 26+x%19
        for size,color in ((1,(255,106,22)),(.7,(255,183,31)),(.43,(255,250,168))):
            w,k = round(9*size),round(h*size)
            pg.draw.polygon(s,color,((x-w,y),(x-w,y-k//2),(x+2,y-k),(x+w,y-k//3),(x+w,y)))
    if kind=='lamp_stand':
        for x in (33,62):line(s,(63,35,22),(x,15),(x,44),3)


NEW_FITTINGS = frozenset(("pottery_wheel", "kiln", "butcher_table", "cutting_board",
                          "smelter", "ingot_mold", "anvil", "quench_trough",
                          "hospital_bed", "instrument_table", "medicine_cabinet", "medicine_chest"))


def fixture_kind(content_id):
    """Use the same core furniture silhouette across both game renderers."""
    kind = content_id.removeprefix('core:').removesuffix('_piece')
    return _ALIASES.get(kind, kind)


@lru_cache(maxsize=32)
def workshop_plate(pg, kind):
    """Share fitted light and workshop silhouettes with the placement preview."""
    if kind in NEW_FITTINGS:
        from worldseed.config import PACKAGE_ROOT
        source = pg.image.load(str(PACKAGE_ROOT / "assets" / "sprites" / "interiors" / (kind+".png")))
        return source.subsurface(source.get_bounding_rect(min_alpha=16)).copy()
    if kind not in _WORKTOPS and kind not in _RACKS and kind not in _LAMPS:
        return None
    sprite=pg.Surface((96,96),pg.SRCALPHA)
    paint = _worktop if kind in _WORKTOPS else _rack if kind in _RACKS else _light
    paint(pg,sprite,kind)
    return sprite


def fixture_source(materials, visuals, content_id):
    """Return a bounded cutout, never a painted room or a light source."""
    if not (content_id.startswith('core:') and hasattr(materials,'pg') and hasattr(materials,'_read')):
        return None
    kind = fixture_kind(content_id)
    prop = kind in _SHELVES or kind in _PROPS or kind in ('water_barrel','keg_stack','chopping_block')
    cutout=workshop_plate(materials.pg,kind) if kind in NEW_FITTINGS else furniture_plate(materials.pg,kind)
    custom = cutout is not None or prop or kind in _WORKTOPS or kind in _RACKS or kind in _LAMPS
    path = None if custom else visuals.resolve(visuals.ref('interiors','core:'+kind+'_piece'))
    if kind.startswith("frontier_"):
        from worldseed.systems.outlaws import ROOT
        from worldseed.systems.frontier_sites import SITES
        key=kind.removeprefix("frontier_")
        if key in SITES:
            path=ROOT/"frontier"/(key+"_fixture.png")
    if not custom and path is None:
        return None
    pg=materials.pg
    def load():
        if cutout is not None:
            sprite=cutout
        elif prop:
            sprite=_prop(pg,materials,visuals,kind)
            if sprite is None:
                return None
        elif custom:
            sprite=workshop_plate(pg,kind)
        else:
            # The indoor art bundle contains downsampled copies ready for GL.
            # Trim large paint margins, give dark timber readable edges and
            # pin the carved silhouette firmly to the same physical footprint.
            _,_,rgba,w,h=materials.asset(path)
            sprite=pg.image.frombytes(rgba,(w,h),'RGBA')
        box=sprite.get_bounding_rect(30)
        if box.width and box.height:
            sprite=sprite.subsurface(box)
        w,h=sprite.get_size()
        scale=min(1.,144/max(w,h))
        size=max(1,round(w*scale)),max(1,round(h*scale))
        sprite=pg.transform.smoothscale(sprite,size)
        sprite.fill((14,10,4,0),special_flags=pg.BLEND_RGB_ADD)
        cut=pg.mask.from_surface(sprite,64)
        ink=cut.to_surface(setcolor=(42,27,19,218),unsetcolor=(0,0,0,0))
        result=pg.Surface((size[0]+4,size[1]+4),pg.SRCALPHA)
        for offset in ((1,2),(3,2),(2,3),(2,4)):
            result.blit(ink,offset)
        result.blit(sprite,(2,2))
        return ('gpu:fixture:'+kind,2,pg.image.tobytes(result,'RGBA'),*result.get_size())
    return materials._read(('fixture-art',kind),load)
