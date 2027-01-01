"""Colour a piece's working part on the original, uncropped inventory canvas.

The caller owns the surface cache. Only the small colour ramps are shared.
"""
from functools import lru_cache
from math import isqrt


# Ink, shadow, body, reflection, glint. Dull scrap has a much lower white
# point than polished steel. The midtone is also the small UI colour sample.
_RAMPS = {
    'crude_metal': ('16151b', '34282b', '765044', 'ae8064', 'e6c49c'),
    'copper':      ('26121d', '6f2b24', 'd2623d', 'ffa86c', 'ffeace'),
    'bronze':      ('20151a', '62411e', 'c39432', 'f2ca68', 'fff4c3'),
    'iron':        ('12141c', '373942', '87888d', 'c0bfc1', 'f3f0e8'),
    'steel':       ('0b1429', '21486d', '80afd0', 'c0e8fa', 'ffffff'),
    'wood':        ('1c1214', '55311c', 'ad7135', 'dca85d', 'ffdfad'),
    'leather':     ('190e15', '46211f', '8e4129', 'b76840', 'e0a06a'),
    'bone':        ('21171a', '724935', 'cfaa75', 'f2dca8', 'fff9dc'),
    'stone':       ('161420', '3f414b', '777079', 'a59d94', 'cdc8b7'),
    'fiber':       ('20181a', '624429', 'b6925c', 'dbc289', 'fff0bd'),
    'organic':     ('131914', '33421c', '788847', 'b6be60', 'eaedab'),
    'clay':        ('23141a', '632b22', 'ba5133', 'dc8461', 'ffb28d'),
}


@lru_cache(maxsize=len(_RAMPS))
def _palette(key):
    stops = [bytes.fromhex(rgb) for rgb in _RAMPS[key]]
    colors = []
    for value in range(256):
        band, mix = divmod(value, 64)
        colors.append(bytes((a * (64 - mix) + b * mix) // 64
                            for a, b in zip(stops[band], stops[band + 1])))
    return colors


def color(material, fallback=(159, 155, 143)):
    """Representative RGB colour for small swatches and procedural parts."""
    key = (material or '').removeprefix('core:')
    return tuple(_palette(key)[128]) if key in _RAMPS else fallback


# Most handles run NE. The point where the shaft meets the ferrule is an
# x - y contour in native pixels. A negative cut includes a longer blade.
_CUT = {
    'barbed_fishing_trident': 3, 'barbed_hunting_spear': 11, 'basalt_head_mace': 3,
    'bone_awl': 4, 'bone_hand_shears': -4, 'butcher_cleaver': -7,
    'carpenter_brace': -30, 'claw_hammer': 20,
    'crude_knife': -14, 'felling_axe': 10, 'fishing_spear': 24,
    'folding_pole_spear': 3, 'geologists_hammer': 0, 'greataxe': 8,
    'greatsword': -12, 'harvest_sickle': -10,
    'heavy_quarry_pick': 8, 'iron_chisel': -5,
    'iron_pick': 17, 'leatherworker_awl': 13,
    'lockpick': -1, 'loggers_mattock': 1, 'mason_hand_hammer': 18,
    'metal_frame_saw': -20, 'quarry_sledge': 21, 'root_lifting_spade': 1,
    'salvage_driver': 2, 'sledgehammer': 14,
    'soil_turning_fork': 4, 'splitting_maul': 16,
    'stone_hammer': -3, 'stone_knife': -3, 'timber_hook': -6,
    'wood_boring_auger': -9, 'wooden_spear': 28,
    'antler_skinning_knife': -4, 'antler_throwing_dart': 30,
    'articulated_bone_awl': 3, 'bone_hunting_knife': -16, 'club': -12,
    'crafted_pick': 19, 'crystal_burnisher': 0,
    'crystal_edge_scalpel': 19, 'flint_hide_scraper': -3, 'gaoler_mace': 14,
    'hardened_ceramic_edge': 5, 'hollow_crown': -7, 'kiln_piercing_spike': -5,
    'notched_stone_knife': -6, 'red_hatchet': 12,
    'ruby_sword': -10, 'sinew_stripper': 1, 'steel_pick': 18,
    'stone_flake': -6, 'stores_axe': 14,
    'tempered_lockpick': 3, 'tensioned_timber_saw': -25, 'thorn_pike': 16,
    'watch_pike': 13, 'winnowing_sickle': -15, 'wood_arrow': 26,
    'woodworking_mallet': 7,
}

# On these heads a warm pixel is wood, cord or leather crossing the metal.
_BOUND = frozenset("""
    basalt_head_mace stone_hammer iron_pick steel_pick
    heavy_quarry_pick loggers_mattock claw_hammer quarry_sledge carpenter_brace
    metal_frame_saw tensioned_timber_saw tracker_skinning_set greataxe
    geologists_hammer brigand_bow felling_axe ore_sifting_screen
    bookbinders_needle sledgehammer
""".split())
_HAFT = {'felling_axe', 'loggers_mattock', 'carpenter_brace', 'timber_hook',
         'tensioned_timber_saw', 'folding_pole_spear', 'wood_boring_auger',
         'fishing_spear'}
_PLANKS = {'wood_round_shield', 'ribbed_wood_shield', 'hide_kite_shield',
           'rawhide_buckler', 'wicker_shield'}
_METALS = {'steel', 'iron', 'bronze', 'copper', 'crude_metal'}
_RODS = {'reed_rod', 'wood_rod', 'jointed_fishing_rod', 'spring_tension_fishing_rod'}
_TRIMMED = {'iron_helmet', 'steel_helmet', 'crafted_helmet', 'iron_lamellar_vest', 'marshal_plate',
            'watch_mail', 'plated_mining_gauntlets', 'steel_tower_shield'}


def _part(key, material):
    """Return a selector once per icon. The input coordinates are 64px."""
    # Bound stone tools have two separate working ends around a cord lashing.
    if key in ('stone_pick', 'stone_axe'):
        return lambda x, y, warm: x - y >= 11 and (x + y < 54 or x + y > 67)
    if key == 'crude_hoe':
        return lambda x, y, warm: x - y >= 6 and (x + y < 51 or x + y > 65)
    if key in _PLANKS:
        metal = material in _METALS
        return lambda x, y, warm: warm != metal
    if key in ('watch_mail', 'dune_mail', 'vest_plate'):
        # Keep the blue or green tabard and sleeves under the fitted plates.
        return lambda x, y, warm: warm
    if key in ('gilt_stiletto', 'hook_blade'):
        return lambda x, y, warm: x - y <= 12
    if key in ('iron_sword', 'crafted_sword', 'steel_sword'):
        # Both the guard and pommel take the finish. The grip stays wrapped.
        return lambda x, y, warm: x - y >= -23 or x - y < -43
    if key in ('socketed_iron_hoe', 'long_handled_field_hoe'):
        return lambda x, y, warm: x >= 46 and not warm
    if key == 'hardened_ore_auger':
        return lambda x, y, warm: x - y >= -14 or not warm
    if key == 'alder_cane':
        return lambda x, y, warm: x - y < 31
    if key == 'wood_plane':
        return lambda x, y, warm: warm if material == 'wood' else not warm
    if key == 'iron_adze':
        return lambda x, y, warm: x >= 38 or y <= 24
    if key in _RODS:
        return lambda x, y, warm: x + y < 74
    if key == 'lens_mounted_needle':
        return lambda x, y, warm: y < 39
    if key == 'brigand_bow' and material == 'wood':
        return lambda x, y, warm: warm
    if key in ('oak_bucket', 'water_bucket', 'hide_fleshing_beam'):
        return lambda x, y, warm: warm
    if key == 'bone_hand_shears' and material == 'bone':
        return lambda x, y, warm: x - y < -4
    cut = _CUT.get(key, -64)
    if key in _HAFT and material == 'wood':
        if key in _BOUND:
            return lambda x, y, warm: warm
        return lambda x, y, warm: x - y < cut
    if key in _BOUND:
        return lambda x, y, warm: x - y >= cut and not warm
    return lambda x, y, warm: x - y >= cut


def finish(pg, source_surface, iid, material):
    """Re-map local light to a material ramp without changing alpha or shape."""
    key = (material or '').removeprefix('core:')
    if key not in _RAMPS or source_surface is None:
        return source_surface
    item = (iid or '').removeprefix('core:')
    select = _part(item, key)
    warmth = 8 if item == 'ribbed_wood_shield' else 4
    w, h = source_surface.get_size()
    data = bytearray(pg.image.tobytes(source_surface, 'RGBA'))
    samples = []
    for i, alpha in enumerate(data[3::4]):
        if not alpha:
            continue
        p = i * 4
        r, g, b = data[p], data[p + 1], data[p + 2]
        light = (3 * r + 6 * g + b) // 10
        if light < 19:  # Keep the outline and deep seams.
            continue
        if item in _TRIMMED and (light < 35 or r - g > 48 or r - b > 40):
            # Brass helmet bands, buckles and red leather cuffs stay intact.
            continue
        if item in ('horn_seam_needle', 'bone_needle') and r > g * 2:
            continue  # Thread through the eye.
        y, x = divmod(i, w)
        if select(x * 64 // w, y * 64 // h, r - b > max(12, light // warmth)):
            samples.append((p, light))
    if not samples:
        return source_surface
    # Bone, flint and bright steel have very different exposure. Stretch the
    # local range gently so the old highlights stay brighter than the flats.
    mean = sum(v for _, v in samples) // len(samples)
    spread = isqrt(sum((v - mean)**2 for _, v in samples) // len(samples))
    ramp = _palette(key)
    gain = min(96, 3000 // max(1, spread))
    lookup = {v: ramp[min(255, max(0, 124 + (v - mean) * gain // 64))]
              for v in {v for _, v in samples}}
    for index, light in samples:
        data[index:index+3] = lookup[light]
    return pg.image.frombytes(bytes(data), (w, h), 'RGBA')
