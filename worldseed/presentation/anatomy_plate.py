"""Character-specific external examination plate in the chart's 180×360 space."""
from functools import lru_cache
from dataclasses import replace

from .character_attire import mix

SCALE=3
INK=(39,32,33)
LIGHT=(255,235,200)
TEAL=(50,105,103)
GOLD=(211,159,78)


def _round(points,closed):
    """One corner-cutting pass keeps long contours smooth but preserves joints."""
    result=[] if closed else [points[0]]
    for (x,y),(u,v) in zip(points,points[1:]+(points[:1] if closed else ())):
        result.extend(((x*.75+u*.25,y*.75+v*.25),(x*.25+u*.75,y*.25+v*.75)))
    if not closed:
        result.append(points[-1])
    return tuple(result)


class Brush:
    """Local x=0 is the body's midline. Set side=-1 on anatomical right."""
    def __init__(self,pg,canvas=None):
        self.pg=pg
        self.canvas=canvas if canvas is not None else pg.Surface((180*SCALE,360*SCALE),pg.SRCALPHA)
        self.side=1

    def point(self,x,y):
        return round((90+x*self.side)*SCALE),round(y*SCALE)

    def oval(self,col,x,y,rx,ry):
        a,b=self.point(x,y)
        w,h=round(SCALE*rx),round(SCALE*ry)
        self.pg.draw.ellipse(self.canvas,col,(a-w,b-h,2*w,2*h))

    def fill(self,col,*path,rounded=False):
        if rounded:
            path=_round(_round(path,True),True)
        self.pg.draw.polygon(self.canvas,col,[self.point(*p) for p in path])

    def stroke(self,col,size,*path,smooth=False):
        if smooth and len(path)>2:
            path=_round(_round(path,False),False)
        points=[self.point(*p) for p in path]
        width=max(1,round(size*SCALE))
        self.pg.draw.lines(self.canvas,col,False,points,width)
        if width>2:
            for pos in points:
                self.pg.draw.circle(self.canvas,col,pos,width//2)

    def shape(self,col,edge,*path):
        path=_round(_round(path,True),True)
        self.fill(col,*path)
        self.stroke(edge,.9,*path,path[0])


def _face(b,look,shadow,deep,lit):
    skin=look.skin
    hair=look.hair_color
    shaded=mix(hair,INK,.58)
    shine=mix(hair,LIGHT,.26)
    for b.side in (-1,1):
        b.oval(shadow,16.6,29.5,3,6)
        b.oval(deep,17.1,29.5,1.8,3)
        b.stroke(lit,.9,(16,28),(17,26),(18.5,28))
    jaw=9 if look.sex=='female' else 12
    b.shape(shadow,deep,(-16,20),(-12,10),(1,6),(12,10),(17,20),(15,35),
            (jaw,42),(5,47),(0,49),(-5,47),(-jaw,42),(-15,35))
    b.fill(skin,(-15,20),(-11,12),(10,10),(14,19),(12,33),(8,34),(8,39),
           (4,46),(-2,47),(-11,40),(-15,29),rounded=True)
    b.oval(lit,-6,21,5,2)
    for b.side in (-1,1):
        b.stroke(shadow,2.7,(3,28),(7,26),(12,28),smooth=True)
        b.stroke(shaded,1.2,(3,26),(8,24.4),(12,25),smooth=True)
        b.oval((238,220,188),7.5,29,3.1,1.45)
        b.oval(look.eyes,7.4,29,1.7,1.65)
        b.oval(INK,7.4,29,.85,1.1)
        b.oval(LIGHT,7,28.7,.45,.45)
        b.stroke(INK,.85,(4.1,28.9),(7.5,27.3),(11.1,28.3),smooth=True)
        b.stroke(lit,1,(6,31),(11,30.5))
        b.stroke(mix(skin,(180,59,35),.25),1.4,(8,34),(11,32))
    b.stroke(shadow,1.2,(1,29),(2,34),(3,35),(0,36),smooth=True)
    b.stroke(lit,1,(-.5,29),(-1.5,34),(0,34.5))
    b.stroke(deep,.9,(-4,39.1),(0,39.6),(4,39),smooth=True)
    b.stroke(mix(skin,(161,65,58),.38),.85,(-2.7,40.5),(0,40.9),(2.6,40.5))
    b.stroke(lit,1,(-2,43),(2,43))
    if look.scar!='none':
        scar = mix(skin,(120,46,40),.65)
        paths = {
            'brow': ((-6,20,-10,26),(-11,31,-12,34)),
            'cheek': ((-12,31,-6,38),),
            'claw_marks': ((-13,31,-9,37),(-10,31,-6,36),(-7,31,-3,35)),
            'nose_bridge': ((-6,33,5,31),),
            'cross_cut': ((-11,31,-6,38),(-12,37,-6,32)),
        }
        for x,y,u,v in paths[look.scar]:
            b.stroke(lit,1.2,(x,y+1),(u,v+1))
            b.stroke(scar,1.2,(x,y),(u,v))
    beard = look.facial_hair
    if beard!='none':
        for b.side in (-1,1):
            if beard not in ('goatee','sideburns','stubble'):
                b.stroke(shaded,2.8,(0,37.5),(4,37.7),(8,40),smooth=True)
            if beard not in ('goatee','van_dyke','moustache'):
                b.stroke(hair,3.2,(15,29),(14,37),(11,41))
        if beard=='stubble':
            for x in range(-10,11,2):
                b.oval(shaded,x,45-abs(x)*.4+x%3,.75,.9)
        elif beard not in ('moustache','sideburns'):
            width = 5 if beard in ('goatee','van_dyke') else 12
            length = 58 if beard in ('braided_beard','full_beard','forked_beard') else 50
            for x in range(-width,width+1):
                end = length-abs(x)*.95 + x%2
                if beard=='forked_beard':
                    end -= max(0,4-abs(x))*2
                b.stroke(hair if x%3 else shaded,1.6,(x,42-abs(x)*.35),(x*.75,end))
            if beard=='braided_beard':
                b.stroke(GOLD,2,(-3,54),(3,54))
    if look.hair=='bald':
        return
    if look.hair=='receding':
        for b.side in (-1,1):
            b.fill(hair,(11,10),(17,17),(16,29),(12,24),(10,17))
        return
    if look.hair=='crest':
        b.fill(hair,(-8,13),(-4,1),(3,2),(9,14),(0,21))
        b.stroke(shine,1.3,(-5,10),(0,4),(2,7))
        return
    b.fill(shaded,(-17,30),(-19,16),(-12,7),(-2,4),(12,5),(18,13),(15,30),
           (12,18),(6,20),(-9,18),(-13,19))
    b.fill(hair,(-18,23),(-19,13),(-11,5),(2,3),(13,6),(17,14),
           (14,22),(11,16),(2,21),(-10,16),(-15,23),rounded=True)
    if look.hair=='topknot':
        b.oval(hair,0,6,8,5)
        b.stroke(GOLD,1.5,(-6,9),(5,8))
    if look.hair=='spiked':
        b.fill(hair,(-19,14),(-21,6),(-11,11),(-8,1),(0,9),(9,1),(11,12),(20,6),(16,17))
    elif look.hair=='crown_braid':
        for x in range(-18,19,4):
            y = 12+abs(x)*.3
            b.oval(shaded,x,y,3.6,4)
            b.stroke(shine,1.3,(x-2,y+1),(x,y-2),(x+2,y+1))
    elif look.hair in ('waves','coils','high_curls'):
        for j in range(12):
            x=j*3-16
            y=7+abs(x)*.45+(j%2)*2
            b.oval(hair,x,y,5 if look.hair=='high_curls' else 4,5)
            b.stroke(shine,.9,(x-3,y),(x-2,y-3),(x+2,y-3),smooth=True)
    elif look.hair=='crop':
        for x in range(-14,15,3):
            b.stroke(shine,.85,(x,13),(x+1,9+abs(x)*.3))
    else:
        for j in range(5):
            b.stroke(shine,.9,(-17+j,16+j*.4),(-12+j,6+j*1.6),(0,5+j*1.5),
                     (12,10+j*.8),smooth=True)
        b.fill(hair,(-7,14),(9,9),(12,17),(4,21),(-6,23),(1,17))


def _arm(b,skin,shadow,deep,lit,shoulder):
    # Deltoid, bent elbow, two tapering long muscles and a narrow wrist.
    b.shape(shadow,deep,(shoulder-9,64),(shoulder+3,63),(shoulder+10,69),
            (shoulder+11,82),(50,98),(51,109),(56,118),(61,129),(63,145),
            (65,162),(56,164),(53,151),(44,132),(42,118),(35,103),
            (shoulder-9,89))
    b.fill(skin,(shoulder-7,66),(shoulder+4,65),(shoulder+9,72),(shoulder+9,83),
           (shoulder+3,85),(39,106),(45,113),(42,117),(36,107),(30,90),rounded=True)
    b.fill(skin,(45,116),(52,114),(58,123),(60,137),(61,155),(57,159),
           (52,145),(46,136),rounded=True)
    b.stroke(lit,2.1,(shoulder-1,67),(shoulder+6,71),(shoulder+7,79),smooth=True)
    b.stroke(lit,2,(39,89),(41,100),(44,106),smooth=True)
    b.stroke(lit,1.5,(53,119),(57,134),(59,150),smooth=True)
    b.stroke(deep,.8,(42,116),(46,114),(50,114),smooth=True)
    b.stroke(deep,.8,(56,160),(63,158))
    b.shape(skin,deep,(56,160),(64,157),(71,167),(72,178),(58,183),(55,174))
    b.stroke(shadow,2,(66,165),(69,176))
    for i in range(4):
        x=59+i*4
        y=194-abs(i-1)*2
        b.stroke(deep,3.9,(x,176),(x+i*.5,184),(x+i,y))
        b.stroke(skin,2.6,(x,175),(x+i*.5,184),(x+i,y-1))
        b.stroke(shadow,.65,(x+i*.5-1,185),(x+i*.5+1,185))
    b.stroke(deep,5,(57,166),(53,174),(52,179))
    b.stroke(skin,3.6,(58,166),(54,173),(52,179))
    b.stroke(lit,1.1,(59,164),(65,171))


def _leg(b,skin,shadow,deep,lit):
    b.shape(shadow,deep,(2,173),(26,167),(30,188),(31,207),(26,235),
            (28,247),(26,258),(32,269),(33,286),(29,310),(29,326),
            (30,332),(44,342),(45,347),(34,349),(24,346),(17,342),
            (18,324),(16,306),(10,279),(11,265),(9,251),(9,242),(1,209))
    b.fill(skin,(3,180),(26,181),(28,204),(20,231),(24,237),(24,251),
           (14,257),(11,246),(12,238),(5,216),rounded=True)
    b.fill(skin,(13,255),(22,257),(28,269),(28,291),(25,312),(26,330),
           (39,343),(32,345),(19,339),(21,325),(17,303),(12,282),rounded=True)
    b.fill(mix(skin,shadow,.45),(22,263),(32,274),(31,292),(25,312),
           (26,294),(22,285),rounded=True)
    b.stroke(lit,3,(12,191),(13,212),(16,232),smooth=True)
    b.stroke(shadow,1,(23,197),(19,215),(19,225),smooth=True)
    b.stroke(shadow,1.3,(12,244),(16,248),(22,247),smooth=True)
    b.stroke(lit,2,(13,242),(18,239),(21,241),smooth=True)
    b.stroke(lit,1.8,(16,260),(20,291),(23,318),smooth=True)
    b.stroke(deep,.85,(18,330),(22,333),(26,331),smooth=True)
    for i in range(5):
        x=26+i*4
        y=346+i%2
        b.oval(deep,x,y,2.7,3.2)
        b.oval(skin,x,y-.7,2.1,2.6)
        b.stroke(lit,.9,(x-1,y),(x+.5,y))


def external(b,look):
    skin=look.skin
    shadow=mix(skin,(66,30,27),.39)
    deep=mix(skin,(31,21,23),.75)
    lit=mix(skin,LIGHT,.34)
    female=look.sex=='female'
    shoulder=32 if female else 35
    waist=18 if female else 22
    if look.hair in ('bob','long','braid','waves'):
        length={'long':83,'bob':44,'waves':50,'braid':55}[look.hair]
        b.shape(look.hair_color,INK,(-14,11),(10,8),(20,19),(21,length),(0,length-5),
                (-20,length),(-19,17))
    for b.side in (-1,1):
        _leg(b,skin,shadow,deep,lit)
        _arm(b,skin,shadow,deep,lit,shoulder)
    b.fill(shadow,(-8,42),(8,42),(10,54),(shoulder,64),(30,86),(waist,133),
           (27,156),(-27,156),(-waist,133),(-30,86),(-shoulder,64),(-10,54))
    b.fill(skin,(-8,45),(4,50),(9,56),(shoulder-2,65),(24,90),
           (waist-4,129),(22,153),(-22,153),(-waist+1,131),(-26,91),(-shoulder,66),(-8,55))
    for b.side in (-1,1):
        b.stroke(shadow,1.8,(7,51),(6,57),(1,65))
        b.stroke(lit,1.6,(4,68),(16,66),(25,61))
        b.stroke(shadow,1.8,(5,69),(18,67),(27,64))
        b.stroke(shadow,1,(8,117),(10,132),(6,145),smooth=True)
        b.stroke(lit,1.8,(4,117),(6,128),(4,134),smooth=True)
        b.stroke(shadow,1.3,(waist-2,132),(15,141),(10,145))
    b.oval(deep,0,137,1.3,1.6)
    b.stroke(lit,.9,(-1,139),(1,139))
    # Linen underlayers keep each region legible independent of equipped armor.
    cloth=mix(TEAL,look.tunic,.21)
    if female:
        hem=106
        b.shape(cloth,INK,(-24,58),(-17,60),(-12,74),(0,79),(12,74),(17,60),
                (24,58),(27,80),(30,89),(23,hem),(-23,hem),(-30,89),(-27,80))
        for b.side in (-1,1):
            b.stroke(mix(cloth,LIGHT,.54),1.5,(21,61),(15,75),(0,81),smooth=True)
            b.fill(mix(cloth,INK,.44),(24,66),(29,89),(22,hem),(12,hem),(21,99))
            b.stroke(mix(cloth,LIGHT,.28),1.6,(19,77),(24,86),(23,93),smooth=True)
            b.stroke(mix(cloth,INK,.35),1.3,(9,104),(18,101),(23,95))
        b.stroke(mix(cloth,LIGHT,.5),2,(-22,hem-5),(0,hem-3),(22,hem-5))
        b.shape(cloth,INK,(-26,147),(26,147),(29,161),(15,166),(6,180),
                (-6,180),(-15,166),(-29,161))
        for b.side in (-1,1):
            b.stroke(mix(cloth,LIGHT,.44),1.5,(26,159),(15,164),(5,177))
    else:
        for b.side in (-1,1):
            b.stroke(shadow,1.6,(2,94),(19,97),(27,91),smooth=True)
            b.stroke(lit,1.2,(3,97),(17,100),(23,97),smooth=True)
            b.stroke(shadow,1.2,(3,80),(3,89),(1,95))
        b.shape(cloth,INK,(-26,147),(26,147),(32,189),(4,189),(0,179),
                (-4,189),(-32,189))
        for b.side in (-1,1):
            b.fill(mix(cloth,INK,.45),(25,150),(30,187),(21,188),(24,173),(20,159))
            b.stroke(mix(cloth,LIGHT,.4),1.4,(4,185),(29,185))
            b.stroke(mix(cloth,INK,.5),1.3,(3,178),(13,165),(21,161))
            b.stroke(mix(cloth,LIGHT,.28),1.4,(11,167),(19,165))
    b.stroke(mix(cloth,INK,.47),6,(-24,152),(0,154),(24,152))
    b.stroke(mix(cloth,LIGHT,.45),1.2,(-24,150),(0,152),(24,150))
    b.stroke(GOLD,1.1,(-4,159),(-2,153),(3,155),(4,161))
    _face(b,look,shadow,deep,lit)
    for b.side in {'braid':(1,), 'twin_braids':(-1,1)}.get(look.hair,()):
        for i in range(12):
            b.oval(mix(look.hair_color,INK,.33),16+i%2*2,37+i*3,3,4)
            b.stroke(look.hair_color,2,(15,36+i*3),(19,38+i*3))
        b.stroke(GOLD,2,(15,70),(21,70))


@lru_cache(maxsize=8)
def plate(pg,look,internal):
    b=Brush(pg)
    if internal:
        from .skeletal_plate import skeleton
        # The silhouette is the same measurable body, behind its bones.
        base=plate(pg,replace(look,hair='bald',facial_hair='none',scar='none'),False)
        pg.mask.from_surface(base).to_surface(b.canvas,setcolor=(42,75,76),unsetcolor=(0,0,0,0))
        skeleton(b)
    else:
        external(b,look)
    return b.canvas
