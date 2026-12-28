"""Original bark, branch, fissured stone and soil studies for local terrain."""
from .character_attire import mix,ramp
from .civic_art import shade

INK=(39,30,27)
MOSS=((47,60,28),(74,95,44),(120,143,59),(174,171,82))
BARK=((127,73,41),(148,86,43),(119,84,57),(116,70,41),(106,81,63))
STONE=((117,119,115),(129,117,110),(102,114,125),(144,135,118),(112,106,103))


def contact(pg,s,x,y,w,h,angle=0):
    """Concentric earth penumbra, narrowest directly below the weight."""
    soft=pg.Surface((w,h),pg.SRCALPHA)
    for j in range(13):
        a=round(w*.032*j)
        b=round(h*.032*j)
        pg.draw.ellipse(soft,(21,19,14,round(3+j**1.8*1.7)),(a,b,w-2*a,h-2*b))
    if angle:
        soft=pg.transform.rotate(soft,angle)
    s.blit(soft,soft.get_rect(center=(x,y)))


def _moss(pg,s,x,y,size,variant):
    for i in range(19):
        u=x+(i*71+variant*3)%(size*2)-size
        v=y+(i*41+variant*7)%max(6,size)-size//2
        r=3+(i*11+variant)%5
        pg.draw.ellipse(s,MOSS[0],(u-r,v-r+1,2*r,r+4))
        pg.draw.ellipse(s,MOSS[1+i%2],(u-r,v-r-1,2*r,r+3))
        pg.draw.line(s,MOSS[2+i%2],(u-r//2,v-r),(u+1,v-r-1),2)


def _grass(pg,s,x,y,seed):
    for i in range(6):
        dx=(seed*11+i*7)%22-11
        height=7+(seed+i*3)%15
        u=x+i*2-6
        pg.draw.polygon(s,MOSS[1+i%3],[(u-2,y),(u+dx,y-height),(u+2,y-1)])
        pg.draw.line(s,MOSS[0],(u,y),(u+dx//2,y-height//2))


def _brackets(pg,s,x,y):
    for i,(u,v,r) in enumerate([(x+4,y-8,9),(x-3,y,12),(x+4,y+7,7)]):
        for j,c in enumerate([INK,(245,211,145),(160,80,35),(211,134,58)]):
            pg.draw.ellipse(s,c,(u-r+j,v-j*2,2*r-2*j,10-j*2))


def _hollow(pg,s,x,y,w,h,p,seed):
    d=pg.draw
    for inset,c in [(0,INK),(3,p[4]),(6,p[3]),(9,p[5]),(11,p[4]),(14,p[2])]:
        d.ellipse(s,c,(x-w//2+inset,y-h//2+inset,w-2*inset,h-2*inset))
    for dx,dy in ((-4,-4),(2,-5),(5,0),(-3,5)):
        d.line(s,p[2],(x+dx*w//11,y+dy*h//11),(x+dx*w//18,y+dy*h//18),2)
    d.ellipse(s,(34,23,19),(x-w//2+13,y-h//2+13,w-26,h-24))
    d.ellipse(s,(15,17,16),(x-w//2+16,y-h//2+14,w-32,h-31))
    for i in range(5):
        u=x+(i*71+seed)%18-9
        d.line(s,p[2],(u,y+h//5),(u+3,y+h//5-1),2)


def hollow_log(pg,s,seed):
    p=ramp(BARK[seed])
    d=pg.draw
    contact(pg,s,65,90,125,45,-17)
    left=40+seed*3
    _grass(pg,s,22,left+11,seed)
    # Split-off limb with its own end grain.
    u=59+seed*5
    d.line(s,INK,(u-8,9),(u+4,57),16)
    d.line(s,p[3],(u-8,10),(u+3,54),11)
    d.line(s,p[4],(u-12,11),(u-2,49),3)
    d.ellipse(s,p[5],(u-15,6,13,7))
    d.ellipse(s,p[2],(u-11,8,8,4))
    d.ellipse(s,p[1],(7,left-21,44,64))
    d.polygon(s,p[1],[(16,left-17),(101,42),(100,114),(16,left+39)])
    for i in range(9,-1,-1):
        x=14-((i*7+seed)%8)
        y=left-17+i*6
        shade_id=(3,4,3,3,2,3,2,2,1,1)[i]
        end_y=41+i*7
        points=[(x,y),(31,y+4),(58,(y+end_y)//2),(69,(y+end_y)//2+6),(96,end_y)]
        d.lines(s,INK,False,points,11)
        d.lines(s,shade(p[shade_id],(i*17)%15-7),False,points,8)
        d.lines(s,mix(p[shade_id],p[4],.35),False,[(a,b-3) for a,b in points],2)
        for j in range(2):
            a=19+(seed*17+i*7+j*13)%36
            b=y+round((end_y-y)*(a-x)/(96-x))
            d.line(s,p[max(1,shade_id-1)],(a,b),(a+11,b+3))
    _hollow(pg,s,96,77,58,76,p,seed)
    _moss(pg,s,36,29+seed*2,19,seed)
    if seed!=3:
        _moss(pg,s,75,40,12,seed)
    if seed in (0,2,3):
        _brackets(pg,s,42,66)
    _grass(pg,s,66,108,seed)


def stump(pg,s,seed,cut=False):
    p=ramp(BARK[seed])
    d=pg.draw
    contact(pg,s,64,101,126,47)
    for x in (19,93):
        _grass(pg,s,x,92,seed)
    high=(34 if cut else 20)+seed*3
    d.polygon(s,INK,[(24,high),(99,high),(111,96),(64,117),(15,95)])
    for i in range(8):
        x=23+i*10
        end=7+i*16
        bottom=100+((i*11+seed*7)%19)
        top=high+1+(i*13+seed)%8
        bend=69+(i*17)%22
        shape=[(x,top),(x+10,top-4),(x+14,bend),(end+6,bottom-4),(end,bottom),(x-3,bend+10)]
        d.polygon(s,shade(p[3],-34 if i>=5 else (i*37)%27-15),shape)
        d.lines(s,p[1],False,shape[1:5],4)
        d.lines(s,p[4],False,[(x+1,top+12),(x+5,bend),(end,bottom-2)],2)
        d.line(s,p[2],(x+6,top+22),(x+4,bend-4),2)
    if cut:
        for radius in range(40,0,-5):
            d.ellipse(s,p[1] if radius==40 else ((232,184,109) if radius%2 else (201,139,76)),
                      (62-radius,high+14-radius*3//5,radius*2,round(radius*1.2)))
        d.lines(s,p[2],False,[(24,high+14),(38,high+15),(55,high+12)],3)
        d.line(s,p[2],(82,high+28),(69,high+17),2)
        _grass(pg,s,32,116,seed)
        return
    _hollow(pg,s,62,high+14,81,46,p,seed)
    for i in range(3):
        x=39+(seed*11+i*17)%35
        y=high-7+(i*7)%9
        d.polygon(s,p[2],[(x,y+10),(x+4,y-8),(x+10,y+10)])
        d.line(s,p[5],(x+4,y-8),(x+9,y+9),2)
    _moss(pg,s,32,high+15,12,seed)
    _moss(pg,s,81,high+30,10,seed+1)
    if seed!=1:
        _brackets(pg,s,95,high+49)
    _grass(pg,s,27,113,seed)


def branches(pg,s,seed):
    d=pg.draw
    p=ramp(BARK[seed])
    contact(pg,s,65,97,117,35,6)
    contact(pg,s,74,81,118,26,30)
    def limb(points,thickness):
        d.lines(s,INK,False,points,thickness+4)
        d.lines(s,p[3],False,points,thickness)
        d.lines(s,p[4],False,[(x,y-thickness//4) for x,y in points],max(2,thickness//4))
        for x,y in (points[0],points[-1]):
            d.circle(s,p[5],(x,y),thickness//3)
    limb([(101,95),(64,80),(47,64),(21,59)],10)
    limb([(51,68),(49,44),(41,31)],5)
    limb([(12,103),(36,93),(56,92),(81,83),(112,90)],12)
    limb([(76,87),(91,67),(105,68)],6)
    limb([(43,110),(51,86),(79,57),(103,40+seed*2)],11)
    limb([(75,64),(72,43),(80,29+seed*2)],6)
    if seed%2:
        limb([(15,96),(34,77),(46,76)],6)
    if seed>1:
        _grass(pg,s,25,111,seed)


def _crag(pg,s,x,y,w,h,color,seed):
    d=pg.draw
    def pt(u,v):
        return round(x+w*u/100),round(y+h*v/100)
    def slab(points,n):
        c=shade(color,n)
        d.polygon(s,c,points)
        d.lines(s,shade(c,-18),False,points,1)
    a,b,c=pt(5,58),pt(19,16+seed*3),pt(62-seed*4,4)
    e,f,g=pt(87,18),pt(98,68),pt(79,95)
    i,j,k=pt(31,99),pt(3,87),pt(37+seed*4,43)
    l,m=pt(74,38-seed*3),pt(66,74)
    d.polygon(s,INK,[a,b,c,e,f,g,i,j])
    slab([a,b,k,i,j],-23)
    slab([b,c,e,l,k],46)
    slab([k,l,m,i],9)
    slab([l,e,f,m],-17)
    slab([m,f,g,i],-49)
    d.lines(s,shade(color,78),False,[a,b,c,e],3)
    d.lines(s,shade(color,53),False,[b,k,l],2)
    d.lines(s,shade(color,-49),False,[pt(51,40),pt(46,55),pt(55,63),pt(53,74)],2)
    d.lines(s,INK,False,[e,f,g,i,j,a],3)
    for n in range(17):
        u,v=(seed*7+n*23)%58+23,(seed*13+n*17)%42+34
        d.line(s,shade(color,38 if n%2 else -26),pt(u,v),pt(u+4,v-1),2)


def stones(pg,s,seed,kind):
    c=STONE[seed]
    if kind=='loose_stone':
        contact(pg,s,64,101,128,35)
        _crag(pg,s,5,51,84,52,c,seed)
        _crag(pg,s,65,80,53,30,shade(c,18),seed)
        return
    contact(pg,s,64,99,126,49)
    if kind=='surface_boulder':
        _crag(pg,s,8,12,112,94,c,seed)
        if seed%2:
            _moss(pg,s,43,34,14,seed)
        _crag(pg,s,6,89,38,21,c,seed)
        _grass(pg,s,91,106,seed)
    else:
        _crag(pg,s,9,10,97,92,c,seed)
        pg.draw.polygon(s,(24,24,23),[(64,28),(79,92),(64,112),(24,83)])
        _crag(pg,s,4,57,49,53,shade(c,-8),seed)
        _crag(pg,s,66,32,55,82,shade(c,13),seed)
        _moss(pg,s,36,38,14,seed)
        _grass(pg,s,98,112,seed)
