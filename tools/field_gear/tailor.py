"""Worn gear and personal ornaments at a three-quarter or front view."""
from . import INK, GILT, GOLD, LIGHT, HIDE, WOOD, BONE, GEM, RUST, CLOTH, IRON, shade


def shield(a):
    k,c=a.key,a.m
    if "tower" in k:rim=[(12,7),(51,5),(56,52),(15,58)]
    elif "heater" in k:rim=[(8,8),(54,8),(52,32),(45,46),(32,58),(16,46),(9,29)]
    elif "kite" in k:rim=[(10,16),(20,6),(41,6),(52,17),(48,32),(30,60),(14,32)]
    else:rim=[]
    if rim:
        a.poly(GILT,*rim)
        face=[(32+(x-32)*.85,32+(y-32)*.85) for x,y in rim]
        a.poly(c,*face)
        a.poly(shade(c,-25),(32,11),*face[1:4],(32,51),edge=None)
        a.rod((31,11),(31,51),GOLD,2)
        a.poly(a.trim,(15,17),(31,23),(47,17),(31,40))
    else:
        for r,tone in ((26,GILT),(23,shade(c,-32)),(21,c)):
            a.disk(32,32,r,tone,r+1)
        if 'wicker' in k:
            for i in range(9,21,3):a.disk(32,32,i,None,edge=shade(c,-36))
        elif 'buckler' in k:
            a.disk(32,32,16,a.trim)
            for x,y in ((17,31),(32,16),(46,32),(32,47)):a.pin(x,y)
        else:
            for i in (-12,-6,0,6,12):
                span=15 if abs(i)>=12 else 19
                a.line(shade(c,-53),1,(32+i,32-span),(32+i,32+span))
            if 'ribbed' in k:a.rod((20,16),(44,48),GILT,4)
            a.rod((13,32),(51,32),a.trim,4)
            a.rod((32,13),(32,51),a.trim,4)
        for xy in ((15,15),(49,15),(15,49),(49,49)):a.pin(*xy)
    a.disk(31,30,9,GILT)
    a.disk(31,30,6,IRON)
    a.disk(29,28,2,LIGHT,edge=None)


def armor(a,slot):
    k,c,t=a.key,a.m,a.trim
    if slot=='offhand':return shield(a)
    if k=='linen_shirt':
        a.poly(BONE,(6,17),(24,6),(32,13),(40,6),(57,16),(61,36),(51,41),
               (45,30),(48,55),(31,59),(15,55),(18,30),(12,41),(3,37))
        for s in (-1,1):
            a.line(LIGHT,2,(32+s*11,10),(32+s*21,17),(32+s*25,31))
            a.line(shade(BONE,-43),2,(32+s*10,26),(32+s*6,46),(32+s*9,53))
            a.poly(LIGHT,(32+s*9,7),(32,13),(32+s*5,21),(32+s*14,12))
            a.rod((32+s*19,37),(32+s*27,34),CLOTH,3)
        a.line(HIDE,2,(32,13),(32,26))
        for y in (19,23,27):
            a.line(HIDE,1,(29,y),(35,y-3))
            a.line(HIDE,1,(35,y),(29,y-3))
        a.line(LIGHT,2,(17,51),(31,55),(46,52))
        return
    if k=='canvas_trousers':
        p=(92,108,120)
        a.poly(p,(13,7),(49,7),(54,24),(50,56),(36,57),(30,30),(24,57),(8,54),(8,24))
        a.rod((11,12),(51,12),shade(p,-23),6)
        for x in (17,43):
            a.line(shade(p,39),2,(x,16),(x-4,28),(x-3,45))
            a.line(shade(p,-28),2,(x+4,23),(x+3,36),(x+2,47))
            a.rod((x-8,51),(x+7,52),shade(p,30),6)
        a.line(BONE,2,(24,21),(31,12),(33,22))
        a.pin(31,12)
        return
    if k=='hide_shoe':
        a.poly(HIDE,(6,19),(27,27),(34,21),(44,34),(56,37),(60,43),(57,51),(15,55),(4,48))
        a.poly(shade(HIDE,-39),(11,22),(26,24),(34,22),(32,30),(21,34),(11,30))
        a.line(BONE,2,(6,23),(14,30),(22,32),(30,29))
        a.rod((7,49),(55,46),WOOD,5)
        a.line(shade(HIDE,51),2,(43,37),(52,39),(56,43))
        for x,y in ((27,29),(31,32),(35,35)):
            a.line(BONE,2,(x,y+6),(x+8,y))
        return
    if k=='felt_cap':
        a.poly(CLOTH,(5,37),(9,23),(20,14),(40,10),(51,16),(55,31),(49,43),(22,49))
        a.line(shade(CLOTH,45),3,(9,30),(18,20),(36,14))
        a.poly(RUST,(6,34),(33,32),(53,26),(54,34),(32,40),(7,43))
        a.poly(shade(CLOTH,-20),(5,41),(30,39),(53,32),(60,38),(48,47),(23,51),(7,46))
        a.line(shade(CLOTH,30),2,(11,43),(29,42),(53,36))
        a.disk(19,36,5,GILT)
        a.disk(19,36,3,GOLD)
        return
    if slot=='head':
        metal='helmet' in k
        a.poly(c,(8,26),(12,14),(22,7),(35,4),(47,10),(54,21),(54,40),
               (47,55),(39,51),(35,58),(18,55),(9,43))
        a.poly(shade(c,-44),(12,36),(47,28),(53,23),(51,42),(45,53),(22,54),edge=None)
        a.poly(INK,(17,31),(48,23),(46,39),(34,53),(22,45))
        a.line(shade(c,70),2,(13,22),(18,14),(26,10),(34,9))
        if metal:
            a.poly(GILT,(12,24),(50,19),(55,23),(43,28),(39,45),(33,47),(34,30),(11,33))
            a.rod((30,6),(37,23),shade(c,44),4)
            a.poly(c,(8,31),(18,30),(27,44),(25,57),(13,52))
            for x in (14,18,22):a.line(INK,1,(x,39),(x+2,47))
        else:
            rim=BONE if 'fur' in k else t
            a.line(rim,4,(21,48),(15,36),(20,25),(36,18),(47,22),(48,33))
            for i in range(8):
                a.line(shade(c,27),1,(10+i*5,44+i%2),(13+i*5,52))
            a.poly(t,(8,41),(29,53),(45,46),(55,35),(55,52),(26,60),(5,53))
        if 'mining' in k:
            a.disk(32,20,8,GILT)
            a.disk(32,20,5,GOLD)
            a.disk(30,18,2,LIGHT)
        if 'steel' in k:a.rod((19,8),(33,5),CLOTH,5)
        if 'paper' in k:a.rod((15,18),(43,11),BONE,7)
        a.pin(16,28)
        return
    if slot=='body':
        heavy='coat' in k
        a.poly(c,(8,14),(23,6),(32,14),(42,6),(55,13),(48,32),
               (52 if heavy else 47,54),(31,59),(11 if heavy else 16,54),(15,32))
        for sign in (-1,1):
            def points(*pairs):return [(32+x*sign,y) for x,y in pairs]
            a.poly(shade(c,22 if sign<0 else -19),*points((1,15),(11,7),(23,14),(14,29),(1,32)))
            a.poly(shade(c,11),*points((10,11),(17,6),(24,12),(28,24),(19,27),(17,16)))
            a.line(shade(c,57),2,*points((13,9),(21,14),(25,22)))
            a.line(t,3,*points((1,24),(11,10)))
            if 'lamellar' in k or 'cuirass' in k:
                for y in (22,28,34,50):
                    a.rod(*points((3,y+2),(14,y)),c,4)
            elif 'quilted' in k:
                for i in range(4):a.line(shade(c,-32),1,*points((2,21+i*5),(14,27+i*5)))
            elif heavy:
                a.line(shade(c,-29),3,*points((12,29),(9,46),(13,52)))
                for x,y in points((8,13),(11,11),(15,9)):a.disk(x,y,3,BONE,edge=None)
            for x,y in points((20,18),(5,25),(5,34)):a.pin(x,y)
        if 'sailcloth' in k:a.rod((12,12),(44,43),HIDE,5)
        if 'pasture' in k:a.rod((14,50),(48,51),BONE,8)
        a.rod((15,43),(48,41),HIDE,6)
        a.poly(GILT,(26,39),(35,38),(36,46),(26,47))
        a.line(INK,2,(29,42),(34,42))
        return
    if slot in ('legs','left_leg'):
        if slot=='legs':
            a.poly(c,(12,6),(48,7),(55,55),(37,59),(29,26),(23,57),(7,54))
            a.rod((11,10),(48,11),HIDE,5)
            a.pin(30,11)
            for x in (17,43):
                a.line(shade(c,57),2,(x-2,17),(x-3,32),(x-1,51))
                for y in (32,46):
                    a.rod((x-7,y),(x+7,y-1),t,3)
                    a.pin(x+4,y)
            return
    if slot=='left_foot':
        a.poly(HIDE,(13,6),(38,8),(35,34),(55,44),(58,54),(8,55),(10,37))
        a.rod((11,51),(56,50),WOOD,5)
        a.rod((12,13),(39,15),t,7)
        for y in (25,33):
            a.rod((11,y),(34,y-4),HIDE,4)
            a.pin(29,y-3)
        return
    if slot in ('neck','abdomen'):
        a.poly(CLOTH if slot=='neck' else HIDE,(8,18),(19,10),(48,12),(58,24),(53,42),
               (26,48),(14,43),(7,36))
        a.disk(32,19,18,INK,6)
        a.rod((10,28),(50,36),GILT if slot=='abdomen' else RUST,6)
        a.poly(t,(20,24),(28,29),(17,57),(7,51))
        a.pin(21,34)
        return
    if slot in ('hands','left_hand') and 'bracer' not in k:
        for dx,dy in ((0,0),(12,10)) if slot=='hands' else ((6,6),):
            x,y=dx+8,dy+4
            a.poly(c,(x+4,y+3),(x+27,y+2),(x+27,y+18),(x+36,y+29),(x+30,y+35),
                   (x+27,y+31),(x+24,y+45),(x+5,y+44),(x,y+39))
            a.rod((x+3,y+9),(x+26,y+8),t,7)
            a.pin(x+10,y+9)
            if 'mitt' not in k:
                for i in (7,13,19):
                    a.line(shade(c,48),2,(x+i,y+25),(x+i,y+39))
                    a.line(INK,1,(x+i+2,y+29),(x+i+1,y+43))
        return
    # Rigid forearm and lower-leg protection.
    if 'forearm' in k:c=BONE
    a.poly(c,(8,12),(37,5),(55,46),(30,58),(12,38))
    for i in range(4):
        a.rod((14+i*4,16+i*11),(39+i*4,10+i*11),t if i in (0,3) else c,6)
        a.pin(23+i*4,14+i*11)
    if 'shin' in k:a.rod((23,11),(40,51),IRON,6)


def ornament(a,slot):
    if slot=='necklace':
        for i in range(16):
            x=i*3+9
            y=43-((x-32)**2)//16
            a.disk(x,y,3,GOLD if i%2 else GEM,4)
        a.poly(GOLD,(32,37),(43,46),(31,60),(21,46))
        a.disk(32,47,6,GEM)
        a.disk(30,44,1,LIGHT)
    else:
        for x,y,r in (((23,26,16),(40,38,16)) if slot=='earrings' else ((32,34,22),)):
            a.disk(x,y,r,a.m,r+1)
            a.disk(x,y,r-5,shade(a.m,-37))
            a.disk(x+2,y+3,r-9,(0,0,0,0))
            a.line(LIGHT,2,(x-r+3,y-4),(x-r+8,y-10))
            a.disk(x,y-r,6,GILT)
            a.disk(x,y-r,4,GEM if slot=='left_ring' else RUST)
            a.line(LIGHT,1,(x-2,y-r-1),(x,y-r-3))
