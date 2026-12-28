"""A named merchant keeps the same miniature and company colors across journeys."""
from dataclasses import replace
from functools import lru_cache

from .character_attire import INK, WOOL, mix, ramp
from .character_models import CharacterLook
from .conversation_art import conversation_subject
from .portraits import portrait_catalog, portrait_spec

LIVERIES=((147,39,53),(22,115,111),(53,76,136),(145,75,24),
          (104,58,118),(54,96,56),(157,61,40),(61,80,93))
GOLD=((74,36,22),(151,82,36),(218,148,54),(245,198,103),(255,232,165))


@lru_cache(maxsize=1)
def _palettes():
    return portrait_catalog(2)['palettes']


@lru_cache(maxsize=128)
def merchant(identity,variant):
    name=identity.partition(' ')[0]
    female=name in ('Bryn','Ida','Maris','Yara','Enna','Petra')
    male=name in ('Cato','Oren','Tomas','Lucan','Hugo')
    sex='female' if female or not male and variant&16 else 'male'
    spec=portrait_spec(b'caravan-livery',identity,sex,32+variant%24,version=2)
    style=('bob','braid','waves','crop','swept')[variant%5]
    spec=replace(spec,tattoo='core:none',hair='core:'+style,
                 accessory='core:ear_hoop',bust='core:high_collar',cloth_detail='core:brocade')
    def color(key,index=1):
        return tuple(_palettes()[key][getattr(spec,key+'_palette')]['colors'][index])
    look=CharacterLook(sex,color('skin'),style,color('hair'),color('eye',0),color('cloth'),
                       (('body','core:sailcloth_travel_coat'),('legs','core:leather_leggings')))
    return spec,look


@lru_cache(maxsize=64)
def miniature(pg,identity,variant,color,size):
    # All details are in the 128px conversation portrait's coordinate system.
    spec,_=merchant(identity,variant)
    d=pg.draw
    image=pg.Surface((128,128))
    p=ramp(LIVERIES[color])
    def poly(c,*points,edge=None):
        d.polygon(image,c,points)
        if edge:
            d.polygon(image,edge,points,1)
    def line(c,*points,w=1):
        d.lines(image,c,False,points,w)
    for y in range(128):
        d.line(image,mix((35,15,24),(125,51,32),y/128),(0,y),(127,y))
    for r,c in ((61,GOLD[1]),(60,(61,25,32)),(56,GOLD[3]),(55,GOLD[1]),(54,(157,85,40))):
        d.circle(image,c,(64,62),r)
    for x in range(6,125,9):
        line((183,102,44),(64,58),(x,89-abs(x-64)//3),w=2)
    for x,y in ((8,9),(15,16),(111,16),(119,9),(5,91),(121,91)):
        line(GOLD[3],(x-2,y),(x+2,y))
        line(GOLD[3],(x,y-3),(x,y+3))
    image.blit(conversation_subject(spec),(0,0))
    # Wide tailored collar and figured shoulder mantle.
    for sign in (-1,1):
        def pt(x,y):
            return (64+sign*x,y)
        poly(p[2],pt(23,90),pt(51,102),pt(61,118),pt(63,128),pt(2,128),edge=INK)
        poly(p[3],pt(22,91),pt(46,101),pt(22,109),pt(10,125))
        poly(p[1],pt(26,100),pt(45,104),pt(56,127),pt(36,117))
        line(p[4],pt(23,91),pt(47,101),pt(53,108),w=2)
        line(GOLD[1],pt(29,93),pt(8,124),w=5)
        line(GOLD[3],pt(28,94),pt(8,124),w=2)
        for x in (19,26,33,40):
            y=119-abs(x-32)//2
            poly(GOLD[2],pt(x,y-3),pt(x-2,y),pt(x,y+3),pt(x+2,y))
        line(GOLD[3],pt(4,126),pt(41,100),w=2)
    for r,c in ((9,INK),(8,GOLD[2]),(6,GOLD[4]),(5,p[1]),(4,p[3])):
        d.circle(image,c,(64,120),r)
    d.circle(image,WOOL,(62,118),1)
    # Tricorn with an embroidered band, a curled brim and an ostrich plume.
    poly(p[1],(18,24),(33,26),(41,8),(62,5),(89,9),(96,25),(116,20),
         (105,38),(84,42),(46,41),(26,37),edge=INK)
    poly(p[3],(34,27),(42,9),(62,6),(80,10),(84,26))
    poly(p[4],(38,26),(43,11),(61,7),(50,13),(44,25))
    line(p[4],(58,8),(79,10),(87,14))
    line(GOLD[1],(32,23),(62,20),(97,24),w=6)
    line(GOLD[3],(32,21),(62,18),(97,22),w=2)
    poly(p[2],(10,22),(31,26),(67,24),(116,20),(108,32),(94,36),(48,38),(19,33),edge=INK)
    line(p[4],(11,22),(31,26),(67,24),(115,20),w=2)
    line(GOLD[2],(20,32),(48,36),(93,35),(107,31))
    for i in range(18):
        x=90+i
        y=22-i+max(0,i-12)
        line(GOLD[2],(x,y),(x+i//2+1,y-2))
        line(WOOL,(x,y),(x-2,y-6+i//4),w=2)
    line(GOLD[4],(87,26),(102,9),(114,8))
    for r,c in ((8,INK),(7,GOLD[1]),(6,GOLD[4]),(4,p[3]),(2,GOLD[3])):
        d.circle(image,c,(88,25),r)
    return pg.transform.smoothscale(image,(min(512,max(16,size)),)*2)
