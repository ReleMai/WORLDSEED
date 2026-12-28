"""Small plant silhouettes, flowers, berries and aquatic fronds."""
from .woodland_props import contact
from .civic_art import shade

GREEN=(82,127,48)
LEAF=(48,83,39)
LIGHT=(170,187,81)
FLOWERS={
    'dandelion_patch':(255,194,41),'yarrow_patch':(246,232,194),
    'pickerelweed_patch':(160,125,209),'wild_onion_patch':(213,163,229),
    'wild_carrot_patch':(254,237,197),'water_lily_patch':(255,228,219),
}
FRUIT={'blueberry_bush':(72,103,172),'raspberry_cane':(185,35,60),'strawberry_patch':(208,49,42)}


def _leaf(pg,s,x,y,u,v,width,color):
    dx,dy=u-x,v-y
    n=max(1,abs(dx)+abs(dy))
    a,b=(x+u)//2,(y+v)//2
    px,py=dy*width//n,-dx*width//n
    pg.draw.polygon(s,shade(color,-29),[(x,y),(a+px,b+py),(u,v),(a-px,b-py)])
    pg.draw.polygon(s,color,[(x,y),(a+px,b+py),(u,v)])
    pg.draw.line(s,shade(color,45),(x,y),(u,v),2)


def _blossom(pg,s,x,y,c,r):
    d=pg.draw
    for i,j in ((-1,0),(0,-1),(1,0),(0,1)):
        d.circle(s,(110,78,43),(x+i*r,y+j*r+2),r+1)
    for i,j in ((-1,0),(0,-1),(1,0),(0,1)):
        d.circle(s,c,(x+i*r,y+j*r),r)
    d.circle(s,(233,147,28),(x,y),r)
    d.circle(s,(255,224,125),(x-1,y-2),max(1,r//2))


def _aquatic(pg,s,kind,seed):
    pads=kind=='water_lily_patch'
    for i in range(11 if pads else 32):
        x=24+(seed*13+i*31+i*i*11)%77
        y=42+i*(6 if pads else 2)
        r=19 if pads else 10
        pg.draw.ellipse(s,(20,57,46,160),(x-r,y-r+3,2*r,round(r*1.42)))
        pg.draw.ellipse(s,shade(GREEN,i*13%32),(x-r,y-r,2*r,round(r*1.42)))
        pg.draw.line(s,LIGHT,(x-r//2,y-r+4),(x+r//4,y-r+1),2)
        pg.draw.polygon(s,(19,55,41),[(x,y-5),(x+r,y-2),(x+r-3,y-10)])
    if pads:
        _blossom(pg,s,55+seed*4,61,FLOWERS[kind],8)


def _bush(pg,s,kind,seed):
    pg.draw.line(s,(80,51,30),(60,113),(64,70),8)
    pg.draw.line(s,(147,107,49),(57,110),(63,70),3)
    for i in range(10):
        x=20+(i*13+seed*9)%83
        y=20+abs(x-64)//2+i*5
        pg.draw.line(s,(51,54,25),(62,107),(x,y),5)
        for j in range(4):
            dx=(j*11+seed*3)%35-15
            _leaf(pg,s,x,y+14,x+dx,y-9,10,shade(GREEN,i*17%42-23))
    c=FRUIT[kind]
    for i in range(6):
        x=25+(seed*19+i*13)%76
        y=26+((i+seed)%3)*26+(i**2*7+seed)%12
        for j in range(3):
            a=x+j*6-7
            b=y+j%2*9
            pg.draw.circle(s,(47,32,33),(a,b+1),7)
            pg.draw.circle(s,c,(a,b),6)
            pg.draw.circle(s,shade(c,78),(a-2,b-2),2)


def herb(pg,s,kind,seed):
    if kind in ('water_lily_patch','duckweed_mat'):
        _aquatic(pg,s,kind,seed)
        return
    if kind not in ('kelp_bed','eelgrass_bed'):
        contact(pg,s,63,107,123,37)
    if kind in FRUIT:
        _bush(pg,s,kind,seed)
        return
    d=pg.draw
    wide=kind in ('wild_carrot_patch','nettle_patch','plantain_patch','kelp_bed')
    c=GREEN
    if kind in ('wild_grain_patch','beachgrass_patch'):
        c=(161,143,60)
    elif kind in ('eelgrass_bed','kelp_bed'):
        c=(66,126,93)
    for i in range(19):
        x=30+(i*31+seed)%64
        y=99+i%6*3
        u=11+(i*41+seed*9)%103
        v=23+(i*19+seed*5)%56
        _leaf(pg,s,x,y,u,v,13 if wide else 6,shade(c,i*11%46-20))
    for i in range(5):
        x=22+i*21
        y=16+(seed*7+i*23)%41
        base=38+(i*11+seed)%60
        if kind in ('reed_bed','wild_grain_patch','cattail_bed'):
            d.line(s,LEAF,(base,110),(x,y),5)
            d.line(s,LIGHT,(base,110),(x,y),2)
            if kind=='cattail_bed':
                d.rect(s,(74,40,20),(x-5,y-6,10,26),border_radius=5)
                d.line(s,(185,115,47),(x-2,y-4),(x-2,y+17),2)
            elif kind=='reed_bed':
                _leaf(pg,s,x,y+20,x-8,y-13,6,(154,123,79))
            else:
                for j in range(5):
                    d.line(s,(246,202,95),(x,y+j*4),(x+7*(-1)**j,y+j*4-7),4)
        elif kind in FLOWERS:
            d.line(s,LEAF,(base,103),(x,y),4)
            d.line(s,LIGHT,(base,103),(x,y),2)
            if kind=='yarrow_patch':
                for dx,dy in ((0,0),(-7,3),(7,3)):
                    _blossom(pg,s,x+dx,y+dy,FLOWERS[kind],3)
            elif kind=='pickerelweed_patch':
                for j in range(4):
                    _blossom(pg,s,x,y+j*6,FLOWERS[kind],3)
            else:
                _blossom(pg,s,x,y,FLOWERS[kind],6 if i%2 else 5)
        elif kind=='nettle_patch':
            for j in range(3):
                _leaf(pg,s,x,y+26,x+10*(-1)**j,y+j*4,9,shade(c,22))
        elif kind=='plantain_patch':
            d.line(s,(233,198,96),(x,y+26),(x,y+5),4)
        elif kind=='kelp_bed':
            d.circle(s,(214,157,66),(x,y+14),4)
