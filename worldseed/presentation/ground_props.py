"""Shared art for loose ground resources and the caches they become.

A cache materializes as a structure in the simulation. Both names must reach
the same silhouette, scale and variant so opening it cannot swap it for a box.
The final number is sunlight height, independent of the footprint on screen.
"""
from functools import lru_cache
from .woodland_props import hollow_log,stump,branches,stones,contact
from .civic_art import shade

CACHE_NAMES={
    'core:natural_hollow_log':'core:hollow_log_cache',
    'core:natural_rotten_stump':'core:rotten_stump_cache',
    'core:natural_rock_cache':'core:rock_crevice_cache',
}
PROFILES={
    'core:hollow_log_cache':(.90,.65,.28),
    'core:rotten_stump_cache':(.81,.78,.53),
    'core:rock_crevice_cache':(.88,.65,.37),
    'core:loose_stone':(.35,.48,.08),
    'core:fallen_branches':(.56,.56,.06),
    'core:surface_boulder':(.97,1.02,.78),
    'core:clay_bank':(.90,.42,0.),
    'core:earthworm_patch':(.57,.35,0.),
    'core:blue_mussel_bed':(.62,.45,.08),
    'core:morel_patch':(.55,.46,.28),
    'core:bolete_patch':(.62,.48,.30),
    'cut_stump':(.9,.55,.31),
}
CROPS={
    'blueberry_bush':(.88,.99,.84),
    'raspberry_cane':(.86,.97,.83),
    'strawberry_patch':(.69,.50,.31),
    'dandelion_patch':(.65,.59,.49),
    'nettle_patch':(.72,.68,.58),
    'wild_onion_patch':(.56,.62,.51),
    'wild_carrot_patch':(.62,.63,.52),
    'yarrow_patch':(.71,.71,.58),
    'plantain_patch':(.61,.47,.34),
    'reed_bed':(.76,1.05,.82),
    'wild_grain_patch':(.76,1.03,.89),
    'cattail_bed':(.81,1.12,.94),
    'saltmarsh_grass_patch':(.75,.69,.45),
    'beachgrass_patch':(.74,.65,.44),
    'pickerelweed_patch':(.75,.84,.66),
    'water_lily_patch':(.89,.55,0.),
    'duckweed_mat':(.83,.6,0.),
    'eelgrass_bed':(.82,.60,0.),
    'kelp_bed':(.82,.66,0.),
}
PROFILES.update({'core:'+key:value for key,value in CROPS.items()})


def variant_at(x,y):
    return (((x*73856093) ^ (y*19349663)) & 0x7fffffff)%5


def _bed(pg,s,seed,kind):
    d=pg.draw
    clay=kind=='clay_bank'
    ground=(173,97,60) if clay else (104,74,52)
    contact(pg,s,64,93,127,65)
    for i in range(17):
        x=22+(i*47+seed*19)%81
        y=34+4*i
        c=shade(ground,(i*61+seed*3)%39-18)
        for offset,color in [(4,shade(c,-52)),(0,c)]:
            d.ellipse(s,color,(x-19,y+offset-12,39,24))
        d.line(s,shade(c,38),(x-8,y-7),(x+9,y-10),3)
    if clay:
        for x in (31,73):
            d.lines(s,(82,43,36),False,[(x,41),(x+11,48),(x+6,58),(x+22,86)],3)
            d.line(s,(102,63,46),(x+7,58),(x-12,69),3)
        return
    for i in range(7):
        x=24+(i*37+seed*11+i*i)%79
        y=40+i*9
        if kind=='earthworm_patch':
            if i%2:
                continue
            path=[(x-10,y+5),(x-3,y-5),(x+7,y-5),(x+9,y+3),(x+17,y+1)]
            for c,w in [((58,33,31),10),((207,123,96),6),((244,173,126),2)]:
                d.lines(s,c,False,path,w)
        else:
            d.ellipse(s,(19,32,51),(x-13,y-18,24,37))
            d.ellipse(s,(53,78,122),(x-11,y-18,18,33))
            d.line(s,(158,193,203),(x-6,y-12),(x+1,y+11),3)
            d.line(s,(116,135,167),(x+1,y-15),(x+2,y+6),2)


def _fungi(pg,s,seed,morel):
    d=pg.draw
    contact(pg,s,64,105,121,37)
    for i,(x,y,size) in enumerate([(67,93,36),(26,109,22),(97,112,24)]):
        x+=seed*2-4
        top=y-size
        for w,c in [(19,(66,43,28)),(15,(172,132,86)),(10,(253,226,176))]:
            d.line(s,c,(x-4,top-10),(x,y),w if not morel else w-3)
        h=round(size*1.45) if morel else size
        w=size if morel else size*2
        d.ellipse(s,(79,48,32),(x-w//2,top-h,w,h+7))
        d.ellipse(s,(205,144,68) if morel else (173,73,31),(x-w//2+2,top-h,w-5,h))
        d.ellipse(s,(242,180,94),(x-w//4,top-h+6,w//3,h//5))
        if morel:
            for j in range(11):
                a=x-w//4+j*13%(w//2)
                b=top-h+6+j*(h-10)//11
                d.ellipse(s,(89,57,36),(a-3,b,7,10))
        else:
            d.line(s,(238,190,109),(x-w//3,top-3),(x+w//3,top-3),3)


@lru_cache(maxsize=180)
def surface(pg,key,variant):
    from .meadow_props import herb
    s=pg.Surface((128,128),pg.SRCALPHA)
    kind=key.removeprefix('core:')
    if kind in CROPS:
        herb(pg,s,kind,variant)
    elif kind=='hollow_log_cache':
        hollow_log(pg,s,variant)
    elif kind in ('rotten_stump_cache','cut_stump'):
        stump(pg,s,variant,cut=kind=='cut_stump')
    elif kind=='fallen_branches':
        branches(pg,s,variant)
    elif kind in ('loose_stone','surface_boulder','rock_crevice_cache'):
        stones(pg,s,variant,kind)
    elif kind in ('morel_patch','bolete_patch'):
        _fungi(pg,s,variant,kind=='morel_patch')
    else:
        _bed(pg,s,variant,kind)
    return pg.transform.flip(s,True,False) if variant%2 else s


def source(materials,key,cell):
    key=CACHE_NAMES.get(key,key)
    if key not in PROFILES or not hasattr(materials,'pg') or not hasattr(materials,'_read'):
        return None
    variant=variant_at(*cell[:2])
    def make():
        pg=materials.pg
        sprite=surface(pg,key,variant)
        return (f'gpu:earth:{key}:{variant}',1,pg.image.tobytes(sprite,'RGBA'),128,128)
    return materials._read(('earth',key,variant),make)


@lru_cache(maxsize=192)
def _scaled(pg,key,variant,w,h):
    return pg.transform.smoothscale(surface(pg,key,variant),(w,h))


@lru_cache(maxsize=512)
def field_sprite(pg, path, width, height):
    """Use the same projected bounds as the GPU, including transparent margins."""
    return pg.transform.smoothscale(pg.image.load(str(path)), (width,height))


def software_sprite(pg,key,cell,size):
    key=CACHE_NAMES.get(key,key)
    if key in PROFILES:
        w,h,_=PROFILES[key]
        return _scaled(pg,key,variant_at(*cell[:2]),max(1,round(w*size)),max(1,round(h*size)))
    return None
