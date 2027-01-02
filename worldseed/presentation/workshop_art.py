"""Workshop and utility cutouts built with the same timber and metal finishes."""
from .furniture_art import INK,LINEN,GOLD,COPPER,NUT,OAK,IRON,PINE,BLUE,RED


def firebox(a):
    oven=a.kind=='bakery_oven'
    stove=a.kind=='brick_cookstove'
    forge='forge' in a.kind
    hood=a.kind=='hooded_forge'
    brick=(156,75,49) if oven or stove else (123,114,104)
    a.plank(13,121,118,15,IRON)
    a.plank(55,9,34,63,IRON if forge else brick)
    a.plank(51,7,42,10)
    a.box(INK,19,56,106,66)
    if oven:
        a.oval(brick,72,69,53,47,INK)
        a.oval(LINEN,72,75,44,35,INK)
    else:
        for j in range(6):
            for i in range(5):
                x=20+i*22-11*(j%2)
                a.plank(max(19,x),50+j*12,min(126,x+22)-max(19,x),12,brick)
        if hood or stove:
            a.poly((69,70,78),(25,54),(56,25),(88,25),(118,54))
            for x in (45,71,97):
                a.line((162,160,145),(62+(x-71)//2,29),(x,53),w=2)
        a.plank(14,50,116,11,IRON if forge else OAK)
    a.oval(INK,72,91,32,25)
    a.box(INK,40,90,65,32)
    a.oval((122,45,26),72,103,29,15)
    for x in (52,65,80,91,72):
        h=12+(x*13)%22
        for k,c in ((0,RED),(3,(252,126,32)),(5,(255,222,108))):
            a.poly(c,(x-8+k,112),(x-7+k,108-h//2+k),(x+4,107-h+k*2),
                   (x+9-k,103-h//3+k),(x+8-k,112),edge=None)
    a.plank(35,114,74,10,IRON)
    if stove:
        for x in range(43,107,10):
            a.plank(x,86,5,30,IRON)
        a.plank(36,84,72,7,IRON)
    if forge:
        a.plank(16,107,114,12,IRON)
        a.line(GOLD,(37,94),(59,106),(87,107),w=4)
        a.line(IRON,(26,105),(54,96),w=5)
    if a.kind=='house_hearth':
        a.line(INK,(53,59),(72,75),(93,59),w=3)
        a.oval((53,50,55),72,82,18,14,INK)
        a.oval(IRON,72,73,18,5,INK)


def utility(a):
    k=a.kind
    vat='vat' in k
    basket=k=='wicker_hamper'
    pump=k=='brewery_vat'
    top=52 if vat else 66 if basket else 47
    p=GOLD if basket else OAK
    if pump:
        a.line(INK,(76,61),(76,18),(42,18),(42,32),w=12)
        a.line(COPPER,(76,61),(76,18),(42,18),(42,32),w=8)
        a.line(GOLD,(73,45),(73,15),(42,15))
    a.box(NUT,24,top,97,119-top,INK)
    a.oval(NUT,72,118,48,16,INK)
    for i in range(11):
        x=28+i*8
        a.plank(x,top,8,131-top-(5-i)**2//3,p)
    for y in (top+10,(top+119)//2,108):
        for i in range(11):
            x=27+i*8
            a.plank(x,y+7-(5-i)**2//3,10,8 if vat else 6,IRON if not basket else OAK)
    a.oval(GOLD,72,top,49,18,INK)
    a.oval(NUT,72,top,44,14,INK)
    if k=='washbasin':
        a.oval((81,142,151),72,top+2,40,11,INK)
        a.line(LINEN,(43,49),(55,44),(68,44),w=2)
        a.padded(92,52,22,43,LINEN)
    if basket:
        for y in range(85,122,7):
            for x in range(31,111,14):
                a.line(NUT,(x,y+4),(x+6,y),(x+12,y+4),w=2)
        a.padded(39,50,43,19,LINEN)
        a.padded(67,57,36,22,BLUE)
    if vat:
        a.oval(COPPER,72,top+3,38,10)
        if not pump:
            a.line(INK,(85,56),(104,17),w=9)
            a.line(OAK,(85,56),(104,17),w=5)
        a.oval(GOLD,73,98,9,8,INK)
        a.plank(69,95,9,18,COPPER)


def pottery(a):
    """Dried wares and glazed storage jars share the workshop's clay profile."""
    def jar(x, base, r, neck, glaze):
        y = base - r
        lip = y - r - neck
        a.oval(NUT,x,base-2,r*2//3,3,INK)
        a.oval(glaze,x,y,r,r,INK)
        a.box(glaze,x-r//2,lip,r+1,neck+r//3)
        for edge in (x-r//2,x-r//2+r):
            a.line(INK,(edge,lip),(edge,y-r*4//5))
        a.oval(glaze,x,lip,r*2//3,4,INK)
        a.oval(INK,x,lip,r//2,2)
        a.line(GOLD,(x-r+1,y-3),(x,y),(x+r-1,y-3),w=2)
        a.line(NUT,(x-r+2,y+1),(x,y+4),(x+r-2,y+1),w=2)
        a.oval(LINEN,x-r//2,y-r//2,max(1,r//10),r//5)

    if a.kind=='potter_shelf':
        for x in (11,123):
            a.plank(x,16,10,120,NUT)
        for base in (57,119):
            a.plank(6,base-4,132,13)
        jar(37,53,14,8,COPPER)
        jar(72,53,16,12,PINE)
        jar(107,53,14,8,COPPER)
        jar(43,115,20,3,RED)
        jar(82,115,16,7,COPPER)
        jar(111,115,11,4,BLUE)
    else:
        jar(70,110,36,20,COPPER)
        jar(34,126,27,8,RED)
        jar(105,130,30,12,PINE)


def loom(a):
    vertical=a.kind=='vertical_loom'
    a.plank(20,37,104,10,NUT)
    for x in (24,120):
        a.post(x,11,136)
    for x in range(35,112,5):
        a.line(LINEN,(x,25),(x,116),w=2)
    for y in (20,108):
        a.plank(12,y,120,13)
        for x in (25,120):
            a.oval(GOLD,x,y+6,4,4,INK)
    a.padded(33,57,78,57,RED if vertical else BLUE)
    for y in range(66,107,9):
        a.line(GOLD,(36,y),(108,y),w=2)
    for x in (47,72,97):
        a.rose(x,84,11,LINEN)
    if vertical:
        a.plank(24,43,96,7,NUT)
    else:
        a.line(INK,(14,90),(127,40),w=10)
        a.line(OAK,(14,90),(127,40),w=6)
        a.oval(LINEN,44,77,13,6,INK)


def market(a):
    for x in (17,127):
        a.post(x,32,139)
    a.plank(5,91,134,41,NUT)
    for i in range(12):
        a.plank(7+i*11,97,11,34)
    for i in range(7):
        x=24+i*14
        a.oval((RED,PINE,GOLD)[i%3],x,90-i%2*7,10,10,INK)
        a.oval(LINEN,x-3,86-i%2*7,2,2)
    a.plank(4,96,136,9)
    a.plank(19,28,106,10,NUT)
    for i in range(8):
        x=4+i*17
        c=RED if i%2 else LINEN
        a.poly(c,(19+i*13,35),(19+(i+1)*13,35),(x+17,60),(x,60))
        a.oval(c,x+8,60,8,10,INK)
        a.line(GOLD,(x+3,63),(x+8,66),(x+13,63),w=2)


def mill(a):
    a.plank(30,78,84,55,NUT)
    a.plank(25,125,94,11)
    a.oval((74,70,68),72,92,56,29,INK)
    a.box((74,70,68),16,70,113,23)
    for x in range(24,123,12):
        a.line(INK,(x,86),(x,110-(x-72)**2//145),w=2)
    a.oval((153,147,134),72,68,56,29,INK)
    for x in (22,42,64,86,106,121):
        a.line((202,192,162),(72,68),(x,43+(x-72)**2//163),w=2)
        a.line((105,97,83),(72,68),(x,93-(x-72)**2//163),w=2)
    a.oval(IRON,72,68,12,8,INK)
    a.line(INK,(72,68),(107,52),(107,25),w=11)
    a.line(OAK,(72,68),(107,52),(107,25),w=7)
    a.oval(GOLD,107,23,6,5,INK)


WORKSHOPS={name:paint for paint,names in (
    (firebox,'bakery_oven brick_cookstove forge hooded_forge house_hearth'),
    (utility,'brewer_vat brewery_vat washbasin wicker_hamper'),
    (pottery,'potter_shelf clay_jars'),
    (loom,'loom vertical_loom'), (market,'market_stall'), (mill,'millstone')
) for name in names.split()}
