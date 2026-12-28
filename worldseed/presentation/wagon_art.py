"""Eight-direction covered carts on a common wheel line, authored in model space."""
from math import cos, hypot, pi, sin, tau

from .character_attire import BRASS, INK, WOOL, ramp

SIZE = (188, 156)
WOOD = ramp((147, 81, 42))
STEEL = ramp((108, 119, 120))
CLOTH = ramp((226, 202, 150))
ROPE = (122, 80, 47)


class Wagon:
    """The chassis, wheels and canvas use one projection and hinge points."""

    def __init__(self, pg, pose, dye, loaded):
        self.pg = pg
        self.d = pg.draw
        self.surface = pg.Surface(SIZE, pg.SRCALPHA)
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

    def wheel(self, f, s):
        x,y = self.point(f, s*35, 18)
        r = 18
        w = round(4+14*abs(self.dx))
        tilt = self.dy*.29*self.dx
        def rim(theta,radius):
            return (round(x + w*radius*cos(theta)),
                    round(y + r*radius*(sin(theta)+tilt*cos(theta))))
        for pad,color in ((1,INK),(0,STEEL[2]),(-2,WOOD[4]),(-3,WOOD[2])):
            self.d.ellipse(self.surface,color,(x-w-pad,y-r-pad,2*(w+pad)+1,2*(r+pad)+1))
        if w>=7:
            for i in range(10):
                theta=i*tau/10 + self.phase*.5
                self.d.line(self.surface,WOOD[1],(x,y),rim(theta,.78),4)
                self.d.line(self.surface,WOOD[4],(x,y),rim(theta,.77),2)
        for radius,color in ((5,INK),(4,STEEL[3]),(2,BRASS)):
            self.d.circle(self.surface,color,(x,y),radius)
        self.d.circle(self.surface,STEEL[5],(x-1,y-1),1)

    def rail(self, a, b, low):
        def at(pt,h):
            return (*pt,h+low)
        for j in range(4):
            h = 7*j
            self.poly(WOOD[3 if j%2 else 2],at(a,h),at(b,h),at(b,h+7),at(a,h+7))
            self.line(WOOD[4],at(a,h+6),at(b,h+6))
        for u in (.07,.32,.68,.93):
            p=tuple(a[i]+(b[i]-a[i])*u for i in (0,1))
            self.line(INK,at(p,-3),at(p,29),width=6)
            self.line(WOOD[3],at(p,-2),at(p,29),width=4)
            for h in (3,24):
                self.dot(BRASS,at(p,h),1)

    def canvas(self, h):
        end=52*self.end
        side=33*self.flank
        # A bowed roof on three timber hoops. Compute both ends before
        # painting to keep the ribs aligned on diagonal turns.
        arch=[(-33,0),(-33,24),(-29,35),(-21,43),(-10,47),(0,48),
              (10,47),(21,43),(29,35),(33,24),(33,0)]
        def hoop(f,pt):
            return (f,pt[0],h+pt[1])
        for i,(a,b) in enumerate(zip(arch,arch[1:])):
            if self.dx and a[0]*side<0 and b[0]*side<0:
                continue
            band=min(i,9-i)
            tone=CLOTH[min(5,2+band)]
            self.poly(tone,hoop(-52,a),hoop(-52,b),hoop(52,b),hoop(52,a),edge=None)
            for f in (-50,-22,22,50):
                self.line(ROPE,hoop(f,a),hoop(f,b),width=3)
                self.line(WOOL,hoop(f+1,a),hoop(f+1,b))
        if self.dx:
            self.line(INK,(-52,0,h+48),(52,0,h+48))
            for z,width,color in ((0,8,INK),(1,6,self.accent[3]),(4,1,BRASS)):
                self.line(color,(-52,side,h+z),(52,side,h+z),width=width)
            # Embroidered company pennant, sewn onto the visible side.
            for radius,color in ((17,INK),(15,self.accent[3]),(8,BRASS),(4,self.accent[2])):
                self.poly(color,(-radius,side,h+12),(0,side,h+12+radius),
                          (radius,side,h+12),(0,side,h+12-radius),edge=None)
        if not self.dy:
            return
        # Roll-up canvas at the front. At the tail a shorter flap exposes
        # crates only when this particular train still carries a bill of goods.
        self.poly(CLOTH[3],*(hoop(end,p) for p in arch))
        mouth=((-25,0),(-25,22),(-19,31),(-8,36),(8,36),(19,31),(25,22),(25,0))
        self.poly(WOOD[1],*(hoop(end,p) for p in mouth))
        self.line(WOOD[4],*(hoop(end,p) for p in mouth),width=2)
        if self.loaded:
            for x,z in ((-22,18),(1,15)):
                self.poly(WOOD[3],(end,x,h),(end,x+19,h),(end,x+19,h+z),(end,x,h+z))
                self.line(WOOD[5],(end,x,h+z-1),(end,x+19,h+z-1))
                self.line(WOOD[1],(end,x+2,h+2),(end,x+17,h+z-2),width=3)
                self.line(BRASS,(end,x+2,h+2),(end,x+17,h+z-2))
        curtain=27 if self.end>0 else 21
        for z,width,color in ((0,9,INK),(0,7,self.accent[3]),(3,1,BRASS)):
            self.line(color,(end,-24,h+curtain+z),(end,24,h+curtain+z),width=width)
        for x in (-16,16):
            self.line(ROPE,(end,x,h+curtain-4),(end,x,h+curtain+5),width=3)

    def paint(self):
        s=self.flank
        h=24+self.bounce
        for f in (-32,32):
            self.wheel(f,-s)
            self.line(INK,(f,-35,18),(f,35,18),width=6)
        for a in (-11,11):
            self.line(INK,(42,a,h),(83,a,h+5),width=6)
            self.line(WOOD[4],(42,a,h),(83,a,h+5),width=3)
        self.poly(WOOD[1],(-50,-32,h),(-50,32,h),(50,32,h),(50,-32,h))
        self.canvas(h+26)
        if self.dx:
            self.rail((-51,32*s),(51,32*s),h)
        if self.dy:
            self.rail((51*self.end,-32),(51*self.end,32),h)
        for f in (-32,32):
            self.wheel(f,s)
        # Mounted lamp and brass step on the tailgate.
        anchor=(-49,32*s,h+45)
        self.line(STEEL[1],anchor,(-49,s*40,h+45),(-49,s*40,h+37),width=3)
        for r,color in ((6,INK),(4,(193,108,41)),(3,(255,217,111))):
            self.dot(color,(-49,s*40,h+36),r)
        self.dot((255,244,209),(-49,s*40,h+37),1)
        return self.surface
