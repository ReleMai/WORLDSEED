"""Portable tools, tackle and armaments. One pixel equals one export pixel."""
from . import INK, GILT, GOLD, LIGHT, HIDE, WOOD, BONE, GEM, RUST, CLOTH, IRON, shade


def grip(a,end=21):
    a.rod((9,54),(end,63-end),HIDE,7)
    for x in range(10,end+1,4):
        a.line(a.trim,2,(x-2,61-x),(x+2,65-x))
    a.pin(9,54)


def edge(a):
    c,k=a.m,a.key
    sword='sword' in k
    grip(a,20 if sword else 24)
    if 'skinning_set' in k:
        a.rod((6,28),(26,8),BONE,4)
        a.rod((10,35),(31,13),IRON,3)
        a.rod((23,57),(49,40),HIDE,5)
        a.pin(45,42)
    if 'cleaver' in k:
        a.poly(c,(17,27),(42,4),(60,23),(34,45))
        a.line(LIGHT,3,(59,22),(34,43))
        a.disk(40,12,2,INK)
    elif 'flake' in k or 'scraper' in k or 'ceramic_edge' in k:
        a.poly(c,(8,34),(16,13),(37,7),(54,13),(59,32),(46,48),(24,51))
        for n in range(4):
            a.line(shade(c,45),3,(18+n*10,15),(24+n*8,28),(21+n*9,39))
        a.rod((10,33),(31,53),HIDE,8)
        a.pin(21,43)
    elif sword:
        a.poly(c,(16,37),(48,8),(59,4),(55,17),(27,49))
        a.poly(shade(c,55),(17,38),(48,9),(58,5),(25,42),edge=None)
        a.line(shade(c,-38),1,(22,43),(55,9))
        a.line(LIGHT,1,(21,35),(48,9),(57,6))
        a.rod((10,29),(34,53),GILT,5)
        a.poly(a.trim,(16,42),(22,35),(29,41),(24,47))
        a.pin(22,41)
        for x,y in ((10,29),(34,53)):a.disk(x,y,3,GOLD)
    else:
        bevel='notched' in k or 'stone' in k or 'crude' in k
        tip=7 if not bevel else 14
        a.poly(c,(18,35),(34,16),(56,tip),(52,26),(43,37),(31,47))
        a.poly(shade(c,-32),(21,36),(38,19),(55,tip+1),(31,41),edge=None)
        a.line(LIGHT,2,(30,45),(42,36),(51,26),(55,tip+3))
        if bevel:
            for x,y in ((36,35),(42,27),(47,20)):
                a.line(shade(c,60),1,(x-7,y-4),(x,y),(x-6,y+3))
        elif 'hunting' in k:
            a.rod((43,20),(47,13),GILT,2)
        a.rod((17,31),(32,46),a.trim,5)
        a.pin(24,38)


def long_weapon(a):
    c,k=a.m,a.key
    if 'bow' in k:
        chord=((6,44),(11,31),(18,24),(30,19),(40,8),(53,7))
        if 'recurve' in k:chord=((5,50),(9,37),(19,34),(30,20),(39,14),(50,13),(55,6))
        if 'reflex' in k:chord=((6,51),(7,40),(13,23),(33,21),(43,8),(55,9))
        a.line(BONE,1,chord[0],(46,44),chord[-1])
        a.line(INK,8,*chord)
        a.line(WOOD,5,*chord)
        a.line(GOLD,1,*chord)
        a.rod(chord[2],chord[3],a.trim,6)
        a.rod((16,7),(54,56),WOOD,2)
        a.poly(IRON,(11,4),(24,9),(15,16))
        for i in (0,5,10):a.line(a.trim,3,(42+i,44+i),(41+i,50+i))
        return
    if 'sling' in k:
        a.line(INK,6,(15,14),(17,27),(26,46),(42,50),(54,39),(51,13))
        a.line(WOOD,3,(15,14),(17,27),(26,46),(42,50),(54,39),(51,13))
        a.poly(HIDE,(11,26),(26,30),(41,46),(43,55),(27,57),(14,46))
        a.disk(27,42,10,IRON)
        a.rod((12,11),(23,7),a.trim,6)
        if 'weighted' in k:a.pin(51,14)
        return
    a.rod((7,57),(49,15),WOOD,5)
    for i in (17,21,25,35,39):
        a.rod((i-2,62-i),(i+2,66-i),a.trim if i<30 else HIDE,2)
    if 'arrow' in k or 'dart' in k:
        for i in (10,14,18):
            a.rod((i-6,57-i),(i+6,69-i),RUST if i%3 else a.trim,3)
    if 'trident' in k:
        for x,y in ((0,0),(-11,0),(0,11)):
            a.rod((35,28),(54+x,8+y),c,3)
            a.poly(IRON,(57+x,4+y),(55+x,13+y),(49+x,9+y))
    elif 'staff' in k:
        a.rod((40,24),(55,9),BONE,7)
        a.pin(51,13)
        a.rod((4,55),(11,60),IRON,3)
    elif 'mace' in k or 'club' in k:
        a.poly(c if 'mace' in k else WOOD,(29,22),(32,11),(48,5),(58,18),(49,33),(37,36))
        for x,y in ((36,20),(41,14),(45,27),(50,19)):a.pin(x,y)
        a.rod((30,23),(40,34),GILT,4)
    else:
        a.poly(c,(33,22),(57,5),(54,24),(43,32),(45,22))
        a.line(LIGHT,2,(34,22),(56,6))
        a.line(shade(c,-39),2,(55,8),(40,25))
        a.rod((34,20),(44,30),GILT,4)
        if 'barbed' in k or 'fishing' in k:
            a.poly(c,(46,16),(35,9),(39,19))
            a.rod((14,49),(22,56),CLOTH,3)


def handle_tool(a):
    k,c=a.key,a.m
    a.rod((10,56),(44,19),WOOD,7)
    grip(a)
    if 'axe' in k or 'adze' in k:
        a.poly(c,(21,8),(29,5),(46,18),(58,21),(60,32),(51,45),(39,48),(34,38),(35,28))
        a.line(LIGHT,3,(40,46),(50,42),(57,32),(58,23))
        a.line(shade(c,-32),3,(37,33),(48,28),(53,19))
        if 'stone' in k:
            for p in range(4):a.line(BONE,2,(27+p*3,26+p),(38+p*3,11+p*2))
    elif 'hoe' in k:
        a.rod((33,13),(51,27),c,6)
        a.poly(c,(36,26),(50,18),(60,26),(52,45),(38,51),(26,44))
        a.line(shade(c,45),3,(28,43),(38,48),(49,43))
        if 'socketed' in k:a.rod((32,21),(44,31),GILT,6)
        if 'field' in k:a.rod((8,57),(29,33),HIDE,4)
    elif 'pick' in k or 'mattock' in k:
        a.poly(c,(7,10),(19,5),(36,7),(47,14),(54,24),(60,39),(59,55),(49,32),(37,23),(18,12))
        a.line(shade(c,76),2,(16,8),(30,7),(43,13),(54,28))
        if 'mattock' in k:
            a.poly(c,(49,26),(61,34),(50,51),(36,43))
            a.line(LIGHT,2,(38,42),(50,49))
        if 'heavy' in k:
            a.rod((10,7),(33,14),c,10)
        if 'stone' in k:a.rod((26,16),(34,6),BONE,3)
        if 'steel' in k:a.rod((28,25),(37,32),GILT,5)
        if 'crafted' in k:a.rod((12,12),(25,14),HIDE,4)
    elif 'sickle' in k or 'hook' in k:
        a.line(INK,12,(31,33),(48,30),(52,16),(42,7),(23,8),(14,18))
        a.line(c,9,(31,33),(48,30),(52,16),(42,7),(23,8),(14,18))
        a.line(LIGHT,2,(33,36),(48,31),(53,17),(43,6),(25,7))
        a.poly(c,(10,15),(13,34),(20,14))
        if 'winnowing' in k:
            for i in (0,5,10):a.rod((24+i,5),(20+i,14),GILT,2)
        if 'timber' in k:a.rod((14,21),(27,17),WOOD,6)
    elif 'fork' in k:
        a.rod((22,11),(52,40),IRON,4)
        for i in range(4):a.rod((22+i*10,11+i*10),(30+i*10,4+i*10),IRON,3)
    elif 'spade' in k:
        a.poly(c,(25,18),(42,7),(58,5),(57,23),(45,39))
        a.line(LIGHT,2,(55,24),(56,8),(44,9))
        a.rod((34,29),(46,17),IRON,4)
    else:
        if 'hammer' in k and ('claw' in k or 'geologist' in k):
            a.poly(c,(28,5),(40,7),(54,23),(58,39),(44,28),(26,17))
            a.rod((24,13),(33,6),c,12)
            if 'claw' in k:a.line(INK,2,(48,21),(56,37))
        else:
            if 'mallet' in k:c=WOOD
            a.poly(c,(19,15),(30,4),(39,5),(60,25),(49,40),(40,39))
            a.line(shade(c,58),3,(23,15),(31,7),(39,8),(55,24))
            a.line(shade(c,-54),4,(29,20),(46,36),(55,28))
            a.poly(shade(c,20),(40,38),(52,24),(59,26),(49,40))
            if 'maul' in k:a.poly(c,(20,13),(12,23),(17,5),(36,6),(35,19))
            if 'sledge' in k:a.rod((25,15),(48,32),shade(c,-30),8)
    a.pin(38,22)


def tackle(a):
    k=a.key
    if 'rod' in k or 'stick' in k or 'dibber' in k:
        a.rod((7,56),(24,24),WOOD,6)
        a.rod((24,25),(48,5),BONE if 'reed' in k else WOOD,3)
        if 'rod' in k:
            a.line(BONE,1,(48,6),(56,28),(46,50))
            a.disk(46,39,4,RUST,7)
            a.rod((42,37),(50,37),BONE,2)
            a.line(GOLD,2,(46,50),(43,56),(38,54),(39,50))
            if 'reed' not in k:
                a.disk(24,37,7,HIDE)
                a.pin(25,36)
            if 'jointed' in k:a.pin(34,16)
            if 'spring' in k:a.rod((26,22),(37,14),GILT,5)
        if 'dibber' in k:a.rod((17,20),(31,29),HIDE,5)
        a.rod((8,55),(14,44),a.trim,7)
    elif 'line' in k:
        for x,y in ((27,36),(31,32),(34,28),(36,24)):
            a.disk(x,y,19,None,13,edge=INK)
            a.disk(x,y,18,None,12,edge=a.m)
            a.disk(x,y,17,None,11,edge=shade(a.m,42))
        a.rod((35,33),(45,50),HIDE,8)
        a.line(a.trim,2,(45,41),(57,40),(59,51),(46,58))
        if 'waxed' in k:a.disk(13,38,6,GILT)
        if 'braided' in k:a.rod((19,15),(28,26),HIDE,5)
        if 'sinew' in k:a.pin(39,40)
    elif 'net' in k or 'screen' in k:
        corners=((6,13),(41,6),(57,43),(19,55),(6,13))
        for i in range(8):
            a.line(BONE,1,(6+i*5,13-i),(19+i*5,55-i*2))
            a.line(shade(a.m,25),1,(6+2*i,13+6*i),(41+2*i,6+5*i))
        a.line(INK,6,*corners)
        a.line(WOOD if 'screen' in k else CLOTH,4,*corners)
        a.line(BONE,1,*corners)
        if 'screen' in k:
            a.rod((28,52),(40,49),HIDE,4)
            if 'ore' in k:
                for x,y in ((25,22),(32,32),(21,33)):a.disk(x,y,4,IRON)
            else:
                for x,y in ((26,19),(39,29),(27,33)):a.disk(x,y,2,GILT,4)
        else:
            for i in (18,28,38,48):a.disk(i,61-i//3,4 if 'weighted' in k else 2,IRON if 'weighted' in k else GILT)
            if 'knotted' in k:a.line(HIDE,4,(9,42),(28,57),(57,22))
    else:
        a.line(INK,7,(42,7),(38,21),(41,45),(34,54),(23,55),(15,49),(15,36))
        a.line(a.m,5,(42,7),(38,21),(41,45),(34,54),(23,55),(15,49),(15,36))
        a.line(LIGHT,1,(39,11),(36,25),(38,47),(28,53),(21,51))
        a.poly(IRON,(12,41),(18,26),(24,42))
        a.disk(41,9,5,GILT)
        a.disk(41,9,2,INK)
        if 'lure' in k or 'float' in k:
            a.disk(36,27,9,RUST if 'float' in k else GEM,14)
            a.rod((27,29),(45,26),GOLD,3)
            if 'spinner' in k:a.disk(23,15,5,IRON,9)


def bench(a):
    c,k=a.m,a.key
    if 'saw' in k:
        a.line(INK,8,(10,45),(9,23),(41,7),(56,21))
        a.line(WOOD if 'timber' in k else IRON,5,(10,45),(9,23),(41,7),(56,21))
        a.rod((8,45),(56,20),IRON,6)
        for i in range(10):
            x,y=9+i*5,45-i*2.6
            a.poly(LIGHT,(x,y),(x+3,y+7),(x+6,y-3))
        a.rod((8,41),(15,56),HIDE,6)
    elif 'shears' in k or 'nutcracker' in k:
        for dx in (0,20):
            x=20+dx
            a.poly(c,(x,4),(x+8,18),(44-dx,43),(38-dx,46),(x,22))
            a.disk(x,48,8,HIDE,10)
            a.disk(x,48,4,(0,0,0,0),5)
        a.pin(31,29)
    elif 'brace' in k:
        path=((15,56),(15,41),(45,38),(45,19),(19,18),(19,8))
        a.line(INK,8,*path)
        a.line(IRON,6,*path)
        a.rod((10,8),(28,8),WOOD,6)
        a.rod((44,22),(44,36),WOOD,9)
        a.rod((14,43),(14,57),IRON,3)
    elif 'thimble' in k or 'brush' in k:
        a.poly(c,(18,43),(22,10),(44,10),(48,43))
        a.disk(33,12,11,LIGHT,4)
        for y in (18,24,30):
            for x in (25,30,35,40):a.disk(x,y,1,INK)
        a.disk(33,43,16,GILT,7)
        if 'brush' in k:
            for x in range(18,50,2):a.line(BONE,1,(x,45),(x-5,58))
        else:a.disk(33,43,12,INK,4)
    elif 'slab' in k or 'plane' in k or 'beam' in k:
        a.poly(c,(6,27),(41,11),(58,25),(58,37),(21,54),(6,43))
        a.poly(shade(c,33),(6,27),(41,11),(58,25),(21,42))
        a.line(shade(c,-51),3,(21,47),(56,30))
        if 'plane' in k:
            a.rod((29,31),(20,11),IRON,9)
            a.rod((37,22),(36,11),HIDE,7)
        elif 'beam' in k:a.rod((8,28),(48,14),HIDE,6)
        else:a.rod((15,27),(42,16),shade(c,-37),4)
    elif 'pestle' in k or 'scoop' in k or 'burnisher' in k or 'sling_stone' in k:
        if 'sling_stone' in k:
            for x,y in ((26,21),(44,36),(21,43)):
                a.disk(x,y,13,c,10)
                a.disk(x-3,y-5,5,shade(c,62),2,edge=None)
            return
        a.rod((10,51),(45,18),c,12)
        a.disk(45,19,12,c,14)
        a.disk(46,19,8,shade(c,-36) if 'scoop' in k else shade(c,46),10,edge=None)
        a.rod((12,34),(26,48),a.trim,4)
        if 'mill' in k:
            for n in range(3):a.line(INK,2,(36+n*6,14),(39+n*6,24))
    else:
        a.rod((9,54),(54,9),c,4)
        if 'needle' in k:
            a.line(a.trim,2,(13,50),(6,36),(12,27),(24,33),(24,51),(50,56))
            a.disk(13,50,6,c,7)
            a.disk(13,50,3,INK,4)
            if 'lens' in k:
                a.disk(37,23,12,GILT)
                a.disk(37,23,9,GEM)
                a.line(LIGHT,2,(30,22),(37,16))
        elif 'wedges' in k:
            for i in (0,14,28):
                a.poly(c,(7+i,18),(21+i,13),(28+i,46),(19+i,51))
        else:
            a.rod((10,54),(28,36),HIDE,11)
            a.rod((19,29),(35,45),GILT,4)
            a.pin(13,50)
            if 'auger' in k:
                for i in (0,6,12,18):a.rod((31+i,25-i),(41+i,30-i),IRON,4)
            elif 'stripper' in k:
                a.rod((26,35),(32,11),IRON,6)
            elif 'lockpick' in k:
                a.rod((50,11),(58,18),c,3)
            elif 'chisel' in k or 'driver' in k:
                a.poly(c,(36,25),(44,5),(59,18),(42,32))
            elif 'articulated' in k:
                a.rod((34,30),(32,12),BONE,5)
                a.pin(34,29)
            else:
                a.poly(c,(32,27),(60,4),(38,32))


def portable(a):
    k=a.key
    if k=='bone_marrow_scoop':bench(a)
    elif any(s in k for s in ('knife','sword','cleaver','scalpel','flake','scraper','ceramic_edge','skinning_set')):
        edge(a)
    elif any(s in k for s in ('bow','spear','trident','staff','mace','club','arrow','dart','sling')) and k!='sling_stone':
        long_weapon(a)
    elif any(s in k for s in ('hammer','axe','pick','sledge','maul','hoe','sickle','spade','mattock','fork','mallet','adze','timber_hook')) and k!='lockpick':
        handle_tool(a)
    elif any(s in k for s in ('rod','hook','lure','float','_line','net','screen','stick','dibber')):
        tackle(a)
    else:bench(a)
