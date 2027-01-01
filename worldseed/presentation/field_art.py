"""Quiet pixel materials shared by the two field renderers."""
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'sprites' / 'field'
# Retain the registered material keys and edge-blending contracts.
MATERIALS = {
    'forrest_ground_01': ('forest', (255,255,255)),
    'leafy_grass': ('grass', (255,255,255)),
    'coast_sand_01': ('sand', (255,255,255)),
    'rocky_terrain_02': ('rock', (255,255,255)),
    'gravelly_sand': ('soil', (253,255,237)),
    'brown_mud_dry': ('soil', (219,210,201)),
    'aerial_grass_rock': ('grass', (251,219,200)),
    'brown_mud_leaves_01': ('forest', (195,223,231)),
    'cave': ('rock', (160,158,171)),
    'water': ('water', (255,255,255)),
    'deep': ('water', (151,157,182)),
    'shallow': ('water', (255,255,233)),
}


def material_key(terrain):
    from .gpu_ground import SURFACE_DETAIL
    if terrain in SURFACE_DETAIL:
        return SURFACE_DETAIL[terrain]
    if terrain == 'core:cave_floor':
        return 'cave'
    if terrain in ('core:water','core:river','core:stream','core:river_rapids',
                   'core:ocean_shelf','render:stream','render:rapids','render:estuary_mix'):
        return 'water'
    if terrain in ('core:ocean_wade','render:ocean_wade'):
        return 'shallow'
    if terrain and terrain.startswith(('core:','render:')) and terrain.split(':')[1].split('_')[0] in (
            'river','lake','ocean','estuary','freshwater'):
        if terrain.endswith(('_shallow','_deep')):
            return terrain.rsplit('_',1)[1]
    return None


@lru_cache(maxsize=16)
def tile(pg, name):
    source, tint = MATERIALS[name]
    image = pg.image.load(str(ROOT / (source+'.png')))
    # Native grass detail is shared with field margins. Light undergrowth
    # breaks up open stretches of the old 4-cell texture on both renderers.
    if source in ('forest','grass','soil','rock'):
        from .surface_margins import texture, GRASS, DIRT, GRAVEL
        kind, strength = {'forest': (GRASS,52), 'grass': (GRASS,122),
                          'soil': (DIRT,72), 'rock': (GRAVEL,28)}[source]
        detail = pg.transform.smoothscale(texture(pg,kind),image.get_size())
        detail.set_alpha(strength)
        image.blit(detail,(0,0))
    image.fill(tint, special_flags=pg.BLEND_RGB_MULT)
    return image


@lru_cache(maxsize=64)
def scaled(pg, name, size):
    return pg.transform.scale(tile(pg,name), (size,size))


def relief(pg, name):
    """Pack subtle luminance relief in alpha at the renderer's native scale."""
    material = tile(pg,name)
    # The shader projects roughly twenty cells per texture. Repeat every four.
    image = pg.Surface((240,240))
    for x in range(0,240,48):
        for y in range(0,240,48):
            image.blit(material,(x,y))
    rgb = pg.transform.scale(image,(320,320))
    light = pg.transform.smoothscale(pg.transform.grayscale(image),(320,320))
    packed = bytearray(pg.image.tobytes(rgb,'RGBA'))
    levels = pg.image.tobytes(light,'RGB')[::3]
    mid = sum(levels)//len(levels)
    packed[3::4] = levels.translate(bytes(128+(i-mid)//2 for i in range(256)))
    return bytes(packed)
