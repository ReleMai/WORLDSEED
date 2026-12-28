"""Hoop-and-canvas freight wagons projected over the same articulated axles."""
from functools import lru_cache
from math import cos, hypot, sin, tau

from .character_attire import BRASS, INK, WOOL, mix, ramp

SIZE = (188, 156)
WOOD = ramp((144, 73, 36))
STEEL = ramp((104, 120, 119))
ROPE = ramp((173, 119, 65))
LINEN = ((90,55,42),(136,87,50),(174,128,77),(209,168,111),
         (231,198,148),(248,223,175),(255,241,201))
LEATHER = ramp((115,53,26))
LAMPGOLD = (255,189,65)
GOLD_LIGHT = (255,243,171)


class Wagon:
    """Near wheels roll independently of the more expensive painted body."""

    def __init__(self, pg, pose, dye, loaded):
        self.pg = pg
        self.d = pg.draw
        self.accent = ramp(dye)
        self.loaded = loaded
        scale = hypot(pose.dx, pose.dy) or 1
        self.dx, self.dy = pose.dx/scale, pose.dy/scale
        self.phase = tau * max(0, pose.phase) / 8
        self.bounce = round(sin(self.phase*2)) if pose.phase >= 0 else 0
        self.flank = -1 if self.dx>0 else 1
        self.end = 1 if self.dy>=0 else -1
        self.axle_y = 136 - round(.42 * (abs(self.dy)*32 + abs(self.dx)*35))

    def point(self, fore, across, height):
        x = self.dx*fore + self.dy*across
        depth = self.dy*fore - self.dx*across
        return round(94+x), self.axle_y+round(.42*depth-height+18)

    def poly(self, color, *pts, edge=INK):
        points = [self.point(*p) for p in pts]
        self.d.polygon(self.surface,color,points)
        if edge:
            self.d.polygon(self.surface,edge,points,1)

    def line(self, color, *pts, width=1):
        self.d.lines(self.surface,color,False,[self.point(*p) for p in pts],width)

    def dot(self, color, pt, r=1):
        self.d.circle(self.surface,color,self.point(*pt),r)

    def wheel(self, f, s, moving=True):
        x,y = self.point(f, s*35, 18)
        w = round(3+14*abs(self.dx))
        tilt = self.dy*.25*self.dx
        def rim(theta,radius):
            return (round(x + w*radius*cos(theta)),
                    round(y + 17*radius*(sin(theta)+tilt*cos(theta))))
        def ring(color,r,width=1,start=0,count=48):
            pts=[rim(i*tau/48,r) for i in range(start,start+count+1)]
            self.d.lines(self.surface,color,False,pts,width)
        # Cool iron tire catches a glint on the lit quadrant. Light passes
        # between the spokes onto the lower chassis.
        ring(INK,.88,6)
        ring(STEEL[2],.98,3)
        ring(STEEL[4],.99,2,25,14)
        ring(STEEL[5],1,1,29,7)
        ring(WOOD[3],.83,3)
        ring(WOOD[4],.86,1,3,18)
        for i in range(10):
            t = i*tau/10 + (self.phase*.45 if moving else 0)
            if w>=6:
                for c,width in ((INK,4),(WOOD[3],2)):
                    self.d.line(self.surface,c,rim(t,.22),rim(t,.8),width)
                self.d.line(self.surface,WOOD[4],rim(t,.35),rim(t,.63))
            self.d.circle(self.surface,STEEL[1],rim(t,.9),1)
            self.d.circle(self.surface,BRASS,rim(t,.82),1)
        for radius,color in ((6,INK),(5,WOOD[3]),(4,STEEL[2]),(3,BRASS),(2,WOOD[1])):
            self.d.circle(self.surface,color,(x,y),radius)
        self.d.circle(self.surface,STEEL[5],(x-1,y-1),1)

    def rail(self, a, b, low):
        def at(u,h):
            return (a[0]+(b[0]-a[0])*u,a[1]+(b[1]-a[1])*u,h+low)
        for j in range(4):
            z = 6*j
            self.poly(WOOD[3 if j%2 else 2],at(0,z),at(1,z),at(1,z+6),at(0,z+6))
            self.line(WOOD[4],at(0,z+5),at(1,z+5))
            for i in range(9):
                u = (i*89+j*33)%88/100
                self.line(WOOD[2 if i%3 else 4],at(u,z+2+i%3),at(u+.07,z+2+i%2))
        for u in (.04,.3,.7,.96):
            self.line(INK,at(u,-4),at(u,27),width=7)
            self.line(WOOD[3],at(u,-3),at(u,26),width=5)
            self.line(WOOD[4],at(u-.015,0),at(u-.015,25))
            for z in (2,22):
                self.line(STEEL[1],at(u-.04,z),at(u+.04,z),width=6)
                self.line(STEEL[3],at(u-.035,z+1),at(u+.035,z+1),width=2)
                self.dot(BRASS,at(u,z))
        self.line(INK,at(0,26),at(1,26),width=5)
        self.line(ROPE[3],at(0,26),at(1,26),width=3)
        self.line(ROPE[5],at(.02,27),at(.98,27))

    def cargo(self,origin,side,h,end=False):
        def at(u,z):
            return (origin+u,side,h+z) if not end else (origin,side+u,h+z)
        # Bound casks and stacked shipping crates in the open loading bay.
        self.poly((44,24,26),at(-24,0),at(24,0),at(24,29),at(-24,29),edge=None)
        if not self.loaded:
            return
        self.poly(WOOD[3],at(-23,0),at(1,0),at(1,16),at(-23,16))
        for z in (4,9,14):
            self.line(WOOD[2],at(-23,z),at(1,z))
        for a,b in (((-21,2),(-1,14)),((-21,14),(-1,2)),((-23,16),(1,16))):
            self.line(WOOD[1],at(*a),at(*b),width=4)
            self.line(ROPE[4],at(*a),at(*b),width=2)
        self.poly(WOOD[3],at(4,0),at(2,10),at(4,22),at(19,22),at(22,10),at(20,0))
        for x in (6,10,14,18):
            self.line(WOOD[4],at(x,2),at(x,21))
        for z in (4,16,21):
            self.line(STEEL[1],at(3,z),at(21,z),width=4)
            self.line(STEEL[4],at(5,z+1),at(18,z+1))
        self.poly(LINEN[2],at(-22,18),at(-17,23),at(-16,27),at(-5,27),at(-3,18))
        self.line(LINEN[4],at(-19,19),at(-15,24),at(-8,23))

    def hood(self,h):
        s=33*self.flank
        # Sections follow the hoops around the roof. A shallow dip between
        # ribs gives the cloth weight. Irregular seams follow the same curve.
        profile=((-33,0),(-33,22),(-32,29),(-29,35),(-24,41),(-17,45),(-9,48),
                 (0,49),(9,48),(17,45),(24,41),(29,35),(32,29),(33,22),(33,0))
        def cloth(f,p):
            z=p[1]
            sag=min(abs(f-u) for u in (-52,-23,23,52))*.16
            return (f,p[0],h+z-sag)
        spans=(-52,-44,-34,-23,-13,0,13,23,34,44,52)
        if self.dx:
            self.cargo(22,s,h)
        for i,(a,b) in enumerate(zip(profile,profile[1:])):
            if self.dx and (a[0]+b[0])*s<0:
                continue
            tone=min(i,13-i)
            base=LINEN[min(6,1+tone)]
            for j,(u,v) in enumerate(zip(spans,spans[1:])):
                if self.dx and not tone and 0<=u<44:
                    continue
                c=mix(base,LINEN[0],(.02,.08,.04,.01)[j%4])
                self.poly(c,cloth(u,a),cloth(v,a),cloth(v,b),cloth(u,b),edge=None)
                if tone<=1:
                    self.line(LINEN[3],cloth(u,a),cloth(v,a))
                if tone>=2:
                    self.line(mix(c,LINEN[6],.25),cloth(u+1,a),cloth(u+5,a))
                if not tone:
                    for k in range(2):
                        f=u+3+k*3
                        self.line(LINEN[2],cloth(f,a),cloth(f-2,(a[0],12+k*7)),width=2)
                        self.line(LINEN[1],cloth(f+1,a),cloth(f-1,(a[0],9)))
            for f in (-52,-23,23,52):
                if not tone and f==23:
                    continue
                self.line(LEATHER[1],cloth(f,a),cloth(f,b),width=4)
                self.line(LEATHER[3],cloth(f,a),cloth(f,b),width=2)
                self.line(ROPE[4],cloth(f-1,a),cloth(f-1,b))
        if self.dx:
            # Scalloped valance and the company's woven pennon.
            for f in range(-50,49,10):
                z=h+23
                self.poly(self.accent[3],(f,s,z+5),(f+10,s,z+5),(f+10,s,z),
                          (f+5,s,z-3),(f,s,z),edge=self.accent[1])
                self.line(BRASS,(f,s,z),(f+5,s,z-3),(f+10,s,z))
            self.pennon(s,h)
        if self.dy:
            end=52*self.end
            self.poly(LINEN[1],*((end,a,h+b) for a,b in profile))
            for z,c,width in ((0,LEATHER[1],6),(-1,LINEN[4],3),(-4,LINEN[2],2)):
                self.line(c,*((end,a,h+b+z) for a,b in profile),width=width)
            self.cargo(end,0,h,True)
            for x in (-1,1):
                self.poly(LINEN[3],(end,x*30,h),(end,x*22,h+9),(end,x*16,h+38),
                          (end,x*27,h+32),(end,x*31,h+21),edge=LINEN[0])
                self.line(LINEN[5],(end,27*x,h+5),(end,22*x,h+32),width=2)
                self.line(BRASS,(end,x*21,h+13),(end,x*30,h+16),width=3)
            for z,c,w in ((31,INK,11),(32,self.accent[2],9),(34,self.accent[4],3),(29,BRASS,1)):
                self.line(c,(end,-26,h+z),(end,0,h+z-2),(end,26,h+z),width=w)
            for x in (-16,16):
                self.line(LEATHER[1],(end,x,h+25),(end,x,h+37),width=4)
                self.dot(BRASS,(end,x,h+28),2)

    def pennon(self,s,h):
        x=-21
        def at(u,v):
            return (x+u,s,h+v)
        for r,c in ((17,INK),(16,BRASS),(15,self.accent[2]),(13,self.accent[3])):
            self.poly(c,at(-r,26),at(r,26),at(r,0),at(0,-r*.7),at(-r,0),edge=None)
        self.line(self.accent[4],at(-12,24),at(-3,20),at(0,-5),width=2)
        # Gold sun over a sheaf of wheat.
        for v in range(3,17,4):
            for sign in (-1,1):
                self.line(BRASS,at(0,v),at(6*sign,v+3),width=2)
        self.line(LINEN[5],at(0,-3),at(0,14))
        self.dot(GOLD_LIGHT,at(0,20),3)
        for u in (-13,13):
            self.dot(BRASS,at(u,23))

    def hardware(self,s,h):
        # Rope roll on the rear rail and a hooded driving lamp at the fore.
        x,y=self.point(-4,s*37,h+11)
        for r,c in ((10,INK),(9,ROPE[4]),(8,ROPE[2]),(7,ROPE[3]),(6,ROPE[4]),(5,ROPE[1]),(4,ROPE[4]),(3,WOOD[1])):
            self.d.circle(self.surface,c,(x,y),r)
        self.d.line(self.surface,ROPE[4],(x+1,y+8),(x-4,y+22),2)
        x,y=self.point(45,s*34,h+41)
        for c,w in ((INK,4),(BRASS,2)):
            self.d.lines(self.surface,c,False,((x,y),(x,y-8),(x+4,y-13),(x+8,y-8),(x+8,y)),w)
        self.d.polygon(self.surface,INK,((x-4,y),(x+4,y-6),(x+12,y),(x+9,y+12),(x-2,y+12)))
        self.d.rect(self.surface,(224,100,33),(x,y+1,8,9))
        self.d.rect(self.surface,LAMPGOLD,(x+1,y+2,6,6))
        self.d.rect(self.surface,GOLD_LIGHT,(x+2,y+2,3,4))
        self.d.line(self.surface,STEEL[2],(x+4,y),(x+4,y+9))
        self.d.line(self.surface,BRASS,(x,y+10),(x+8,y+10))

    def body(self):
        self.surface=self.pg.Surface(SIZE,self.pg.SRCALPHA)
        s=self.flank
        h=24+self.bounce
        for f in (-32,32):
            self.wheel(f,-s,False)
            self.line(INK,(f,-35,18),(f,35,18),width=7)
        for a in (-11,11):
            self.line(INK,(42,a,h),(83,a,h+4),width=6)
            self.line(WOOD[4],(42,a,h),(83,a,h+4),width=3)
        for a in (-29,29):
            self.line(INK,(-51,a,17),(50,a,17),width=9)
            self.line(WOOD[3],(-51,a,18),(50,a,18),width=4)
        self.poly(WOOD[1],(-50,-32,h),(-50,32,h),(50,32,h),(50,-32,h))
        self.hood(h+26)
        if self.dx:
            self.rail((-51,32*s),(51,32*s),h)
        if self.dy:
            self.rail((51*self.end,-32),(51*self.end,32),h)
        self.hardware(s,h)
        return self.surface

    def paint(self):
        self.surface=_painted_body(self.pg,self.dx,self.dy,self.accent[3],self.loaded,self.bounce).copy()
        for f in (-32,32):
            self.wheel(f,self.flank)
        return self.surface


@lru_cache(maxsize=72)
def _painted_body(pg,dx,dy,dye,loaded,bounce):
    from .actor_poses import Pose
    cart=Wagon(pg,Pose(dx,dy),dye,loaded)
    cart.bounce=bounce
    return cart.body()
