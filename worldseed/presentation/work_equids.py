"""Articulated equids for the wildlife plates and harnessed cart actors.

The same joint projection draws the five canonical bearings in pasture and in
harness. Hoof tips rest on the common foot plane for each direction.
"""
from math import cos, sin, tau

from .animal_art import Plate, BONE, BRASS, INK, ramp
from .animal_models import AnimalLook

# Hind reach, poll dip, hock lift, spring, tail sweep, impact frame.
KICKS = {"horse": (23, 6, 32, 3, 7, 6), "mule": (21, 5, 34, 2, 8, 5),
         "donkey": (18, 4, 27, 2, 5, 7)}
COLOURS = {"horse": (158, 79, 45), "mule": (132, 90, 64), "donkey": (132, 126, 115)}
HAIR = ramp((49, 33, 33))
LEATHER = ramp((104, 45, 20))
SOCK = ramp((226, 202, 161))


class Equid(Plate):
    def __init__(self, pg, species, pose, coat=0, harness=False):
        super().__init__(pg, AnimalLook(species, coat, pose), "equid", COLOURS[species])
        self.art = pg.Surface((160,144),pg.SRCALPHA)
        self.reach, dip, self.lift_hoof, spring, self.sweep, impact = KICKS[species]
        self.harness = harness
        self.end = not pose.dx
        self.toward = pose.dy >= 0
        self.dx = 0 if self.end else .72 if pose.dy else 1
        self.dy = pose.dy * (.72 if pose.dx else 1)
        self.angle = tau*pose.phase/8 if pose.phase >= 0 else 0
        self.kick = 0
        if pose.action == "pounce":
            self.kick = max(0, cos((pose.phase - impact)*tau/16))
            self.angle = pose.phase * tau/12
        self.bob = round(2*abs(sin(self.angle))) if not self.low else 0
        self.height = (14 if self.low else 40) + self.bob + round(self.kick * spring)
        self.neck = {"horse":22,"mule":18,"donkey":15}[species] - round(self.kick * dip)
        self.ear = {"horse":13,"mule":17,"donkey":20}[species]

    def point(self, fwd, across, height):
        x = 80 + fwd*self.dx + across*self.dy
        y = 104 + .37*(fwd*self.dy - across*self.dx) - height
        return round(x), round(y)

    def leg(self, front, near):
        # Counterphase footfalls on a four-beat walk. Fold the hock back
        # to plant the hoof, or throw both hind feet up for a kick.
        along = 14 if front else -23
        spread = (12 if front else 7) if self.end else 8
        side = -spread if near else spread
        t = self.angle + (0 if front else 1.6) + (0 if near else 3.14)
        moving = self.pose.phase >= 0 and not self.low
        reach = round(sin(t)*9) if moving else 0
        lift = round(max(0, cos(t))*8) if moving else 0
        if not front and self.kick:
            reach -= round(self.reach*self.kick)
            lift += round(self.lift_hoof*self.kick)
        if self.low:
            reach = 12
            lift = 1
        hip = self.point(along, side, self.height)
        knee = self.point(along + (4 if front else -3) + reach*.45, side,
                          self.height*.47 + lift*.4)
        hoof = self.point(along + reach, side, lift)
        sock = (hoof[0], hoof[1]-4)
        color = self.p[3 if near else 2]
        self.limb(hip, knee, sock, 6 if self.spec == "horse" else 5, color)
        self.oval(color, hip[0], hip[1]+4, 7, 11)
        self.line(SOCK[3 if near else 2], (sock[0],sock[1]-3), hoof, w=4)
        self.oval(INK, hoof[0]+1, hoof[1], 4, 2)
        self.line(HAIR[4], hoof, (hoof[0]+2,hoof[1]))

    def tail(self):
        root = self.point(-34, 0, self.height+6)
        tip = self.point(-43-round(4*sin(self.angle)), 3+round(self.sweep*cos(self.angle)),
                         self.height-(8 if self.low else 24))
        middle = (tip[0], root[1]+5)
        width = 7 if self.spec == "horse" else 3
        self.line(INK,root,middle,tip,w=width+2)
        self.line(HAIR[3],root,middle,tip,w=width)
        self.line(HAIR[4],root,middle,(tip[0]-1,tip[1]-4))
        self.oval(HAIR[2], *tip, 4, 6, INK)

    def bridle(self, x, y, nose):
        self.line(INK,(x-6,y-7),(x-7,y+3),nose,w=4)
        self.line(LEATHER[4],(x-6,y-7),(x-7,y+3),nose,w=2)
        self.oval(BRASS,x-7,y+3,2,2,INK)

    def head(self):
        h = self.height
        down = self.feed or self.low
        cheek = self.point(40 if down else 32, 0,
                           16 if self.feed else h+(5 if self.low else self.neck)+round(2*sin(self.angle)))
        x,y = cheek
        # Long upright ears and a lighter muzzle distinguish a donkey.
        for sign in (-1,1):
            tip = (x+sign*9-(0 if self.end else 2), y-self.ear-4)
            self.shape(self.p[3],(x+sign*7,y-3),(tip[0]+3,tip[1]),(tip[0]-2,tip[1]+1),
                       (x+sign*2,y-6))
            self.line(SOCK[2],(x+sign*5,y-6),(tip[0],tip[1]+3),w=2)
        self.volume(self.p,x,y,11,10)
        if not self.toward and self.end:
            self.tuft(x-6,y-7,HAIR[3],3)
            return
        nose = (x+round(13*self.dx), y+12)
        self.shape(self.p[3],(x-7,y+1),(x+10,y-3),(nose[0]+6,nose[1]),
                   (nose[0]-6,nose[1]+2),(x-8,y+6),outline=None)
        if self.spec == "horse":
            self.line(BONE,(x+2,y-7),(x+4,y-2),nose,w=4)
        self.eye(x-2 if self.dx else x-6,y-2)
        if self.end:
            self.eye(x+6,y-2)
        if self.harness:
            self.bridle(x,y,nose)
        shade = HAIR[4] if self.spec == "horse" else SOCK[3]
        self.oval(shade,*nose,8,5,INK)
        self.oval(INK,nose[0]+4,nose[1]-1,2,1)
        if self.end:
            self.oval(INK,nose[0]-4,nose[1]-1,2,1)
        self.line(HAIR[2],(nose[0]-2,nose[1]+3),(nose[0]+4,nose[1]+2))

    def neck_and_mane(self):
        h = self.height
        elevated = (16 if self.feed else h + (5 if self.low else self.neck))
        cheek = self.point(40 if self.feed or self.low else 32,0,elevated)
        shoulder = self.point(13,0,h+2)
        crest = self.point(21,0,(h+elevated)//2+5)
        self.line(INK,shoulder,crest,cheek,w=20)
        self.line(self.p[3],shoulder,crest,cheek,w=18)
        self.line(self.p[4],(shoulder[0]+6,shoulder[1]),(crest[0]+5,crest[1]),cheek,w=2)
        for i in range(8):
            u = round(shoulder[0]*(1-i/8)+cheek[0]*i/8)-5
            v = round((shoulder[1]-9)*(1-i/8)+(cheek[1]-6)*i/8)
            self.line(HAIR[2], (u,v-5),(u-3,v+(7 if self.spec=="horse" else 2)), w=5)
            self.line(HAIR[4], (u-1,v-4),(u-3,v+(3 if self.spec=="horse" else 1)))
        self.head()

    def paint(self):
        x,y = self.point(-5,0,self.height)
        rx = round(16+15*self.dx)
        ry = 15 if self.spec == "horse" else 13
        if not self.toward:
            self.neck_and_mane()
        else:
            self.tail()
        for front in (True,False):
            self.leg(front,False)
        self.volume(self.p,x,y,rx,ry)
        for front in (True,False):
            self.leg(front,True)
            sx,sy = self.point(14 if front else -23,-5,self.height)
            self.oval(self.p[3],sx,sy,11,12)
            self.line(self.p[4],(sx-8,sy),(sx-6,sy-8),(sx+1,sy-10),w=2)
        if self.spec == "donkey":
            self.line(HAIR[3],self.point(9,-3,self.height+12),self.point(9,-7,self.height-4),w=3)
        if self.harness:
            # Belly band, breast collar, traces and a brass buckle.
            for a,b,c in ((self.point(-7,-4,self.height+14),self.point(-6,-13,self.height),
                           self.point(-8,-7,self.height-12)),
                          (self.point(-33,-10,self.height), self.point(-5,-13,self.height-3),
                           self.point(20,-10,self.height))):
                self.line(INK,a,b,c,w=6)
                self.line(LEATHER[3],a,b,c,w=4)
                self.line(LEATHER[5],a,b,c)
                self.oval(BRASS,*b,3,3,INK)
            self.oval(LEATHER[2],x-2,y-ry+1,11,3,INK)
        if self.toward:
            self.neck_and_mane()
        else:
            self.tail()
        if self.pose.action == "dead":
            self.art.fill((167,145,151,255),special_flags=self.pg.BLEND_RGBA_MULT)
        result = self.pg.Surface((128,96),self.pg.SRCALPHA)
        box = self.art.get_bounding_rect()
        # Preserve the spine's horizontal anchor as the legs, head and tail swing.
        size = min(1., 62/max(80-box.left, box.right-80), 94/box.h)
        fitted = self.pg.transform.smoothscale(self.art.subsurface(box),
                                                (round(box.w*size),round(box.h*size)))
        result.blit(fitted, (64+round((box.left-80)*size),96-fitted.get_height()))
        return self.pg.transform.flip(result, True, False) if self.pose.dx < 0 else result


def hitched_surface(pg, species, look):
    art = Equid(pg, species, look.pose, look.coat, harness=True).paint()
    if not look.front_hitch:
        return art
    rig = pg.Surface((128,120), pg.SRCALPHA)
    for side in (-1,1):
        start = (64+side*12-26*look.pose.dx, 17)
        shaft = (64+side*23-17*look.pose.dx, 48)
        trace = (64+side*13-8*look.pose.dx, 82)
        for color, width in ((INK,6), (LEATHER[4],4), (BRASS,1)):
            pg.draw.lines(rig,color,False,(start,shaft,trace),width)
    rig.blit(art,(0,24))
    return rig
