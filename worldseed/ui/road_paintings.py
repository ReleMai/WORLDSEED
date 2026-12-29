"""Ten animated travel plates in three lights, drawn at the loading art's pixel pitch."""
from math import sin,cos,pi
from .arrival_landscape import Painting, blend

SUBJECTS = ("wilderness","village","night","bandit","capital","Carpenter","Fisherman",
            "Blacksmith","Alchemist","Farmer")
LIGHTS = (0,1,2,1,0,0,1,2,2,0)


class RoadPainting(Painting):
    def __init__(self, pg, number):
        self.subject = SUBJECTS[number%10]
        self.smoke = []
        super().__init__(pg,(LIGHTS[number%10]+number//10)%3)

    def house(self,x,y,w,h,tower=False):
        p,d = self.paper,self.pg.draw
        ink = self.palette[-1]
        light = self.palette[3]
        shade = blend(ink,self.palette[5],.24)
        top = y-h
        roof = top-int(w*(1.3 if tower else .58))
        d.rect(p,ink,(x,top,w,h))
        d.rect(p,shade,(x+2,top+1,w//3,h-1))
        d.polygon(p,ink,[(x-4,top),(x+w//2,roof),(x+w+4,top)])
        d.line(p,blend(ink,light,.5),(x-4,top),(x+w//2,roof))
        for u in range(x+4,x+w-3,7):
            for v in range(top+4,y-3,9):
                if self.pick(0,4):
                    d.rect(p,light if self.pick(0,2) else (246,154,68),(u,v,2,4))
        if tower:
            d.line(p,ink,(x+w//2,roof-14),(x+w//2,roof))
            d.polygon(p,(181,65,40),[(x+w//2,roof-14),(x+w//2+13,roof-12),(x+w//2,roof-9)])
        else:
            d.rect(p,ink,(x+w-6,top-w//2,4,w//2))
            self.smoke.append((x+w-5,top-w//2))

    def foreground(self):
        p,d,n = self.paper,self.pg.draw,self.pick
        ink = self.palette[-1]
        rim = self.palette[3]
        near = blend(ink,(4,9,16),.43)
        edge = blend(ink,rim,.25)
        # Lower banks frame the open water without an opaque menu scrim.
        for u in range(560):
            y = int(262-abs(u-329)**2*.00062+6*sin(u/32)+n(-2,2))
            d.line(p,near,(u,y),(u,315))
            d.line(p,edge,(u,y),(u+n(-2,2),y-n(0,5)))
            for _ in range(3):
                v=y+n(3,50)
                d.line(p,ink,(u,v),(u+n(2,9),v))
        for i in range(32):
            u=n(0,190) if i%3 else n(498,560)
            self.pine(u,259,n(66,191),ink,edge)
        for u,height in ((43,275),(93,246),(147,160),(503,168),(546,235)):
            self.pine(u,276,height,near,edge)
        scene=self.subject
        if scene=="capital":
            d.polygon(p,ink,[(138,198),(227,165),(255,150),(350,170),(387,198)])
            for x in range(158,346,17):
                self.house(x,191,20,n(16,34))
            for x,h in ((224,67),(244,83),(276,62),(187,42),(312,36)):
                self.house(x,182,18,h,True)
            for x in range(314,454,20):
                d.rect(p,ink,(x,183,23,3))
                d.rect(p,ink,(x,183,4,13))
        elif scene in ("village","Farmer"):
            d.ellipse(p,ink,(97,184,265,39))
            for x in (143,179,231,250,281):
                self.house(x,200,n(24,36),n(16,30),x==231 and scene=="village")
            if scene=="Farmer":
                d.polygon(p,ink,[(298,207),(306,142),(324,142),(333,207)])
                d.polygon(p,near,[(298,148),(315,126),(333,148)])
                for i in range(245):
                    x,y=n(102,522),n(259,315)
                    d.line(p,blend((179,110,47),rim,n(1,8)/12),(x,y),(x-3,y-n(4,16)))
        elif scene in ("Blacksmith","Carpenter","Alchemist"):
            d.polygon(p,near,[(105,253),(149,220),(261,222),(345,264),(220,278)])
            self.house(145,228,89,61)
            self.house(195,228,63,44,scene=="Alchemist")
            if scene=="Blacksmith":
                d.rect(p,ink,(243,119,15,102))
                self.smoke=[(251,118)]
                for r in range(21,2,-1):
                    d.circle(p,blend((255,147,35),ink,r/22),(209,215),r)
                d.polygon(p,near,[(183,205),(226,205),(216,212),(201,214),(199,222),(209,225),(180,225),(190,217)])
            if scene=="Carpenter":
                for i in range(12,-1,-1):
                    x,y=235+i%5*14+(i//5)*6,248-i//5*12
                    d.rect(p,ink,(x-36,y-6,35,13))
                    d.circle(p,near,(x,y),8)
                    d.circle(p,(174,107,65),(x,y),6)
                    d.circle(p,edge,(x,y),3,1)
            if scene=="Alchemist":
                for x in range(222,454,13):
                    d.line(p,ink,(x,267),(x-5,246),2)
                    d.circle(p,(185,130,221),(x-5,246),4)
        elif scene=="bandit":
            d.polygon(p,near,[(110,244),(172,231),(292,236),(340,259),(392,251),(489,245),(535,278),(172,282)])
            for x,y,w in ((173,235,91),(231,242,61),(394,256,91)):
                d.polygon(p,near,[(x,y),(x+w//2,y-w),(x+w,y)])
                d.polygon(p,(125,52,42),[(x+5,y-2),(x+w//2,y-w),(x+w*2//3,y-2)])
                d.line(p,rim,(x+w//2,y-w),(x+4,y-2))
                d.line(p,ink,(x+w//2,y-w-24),(x+w//2,y-w))
                d.polygon(p,(162,52,32),[(x+w//2,y-w-24),(x+w//2+29,y-w-20),(x+w//2,y-w-13)])
        elif scene=="Fisherman":
            for x in range(124,322,24):
                d.rect(p,ink,(x,210,5,44))
            d.rect(p,near,(104,217,222,8))
            d.polygon(p,ink,[(369,227),(439,227),(427,236),(381,236)])
            d.line(p,ink,(406,173),(406,229),2)
            d.polygon(p,rim,[(403,175),(402,222),(374,219)])
            d.polygon(p,(193,78,42),[(410,185),(411,220),(436,220)])
        elif scene=="night":
            for u in (176,212,254,442,466):
                self.pine(u,274,n(103,217),near,edge)
            for x,y in ((211,213),(245,231),(464,204)):
                d.line(p,(253,144,55),(x,y),(x+2,y))
                d.line(p,(253,144,55),(x+6,y),(x+8,y))
        # A cloaked figure and a staff on the near bank.
        x,y=(295,218) if scene=="Fisherman" else (382,257)
        d.rect(p,near,(x-5,y-14,4,14))
        d.rect(p,near,(x+3,y-13,4,13))
        d.circle(p,near,(x,y-34),7)
        d.arc(p,rim,(x-7,y-41,13,14),1.6,3.1)
        d.polygon(p,near,[(x-5,y-30),(x+7,y-28),(x+11,y-7),(x-19,y-8)])
        d.polygon(p,(172,58,35),[(x-6,y-29),(x+4,y-28),(x-6,y-9),(x-21,y-12)])
        d.line(p,(244,148,54),(x-6,y-29),(x-21,y-12))
        if scene=="Fisherman":
            d.line(p,near,(307,201),(353,161),2)
            d.line(p,edge,(353,161),(359,235))
        else:
            d.line(p,ink,(x+14,y-39),(x+10,y),2)

    def frame(self,t):
        p,d=self.paper.copy(),self.pg.draw
        for i in range(6):
            x = int(261+(t*6+21*i)%168)
            y = 49+int(6*cos(t+i))+i%4*5
            a = round(2*cos(t*5+i))
            d.lines(p,self.palette[-1],False,[(x-3,y+a),(x,y+1),(x+3,y+a)])
        for i in range(14):
            x,y=self.sun[0]+int(17*cos(t+i)),174+i*4
            if self.subject!="Fisherman" or y<221:
                d.line(p,self.palette[3],(x,y),(x+6,y))
        for x,y in self.smoke:
            for i in range(7):
                k=(t*.29+i/7)%1
                u,v=x+int(5*sin(k*7)+k*12),y-int(34*k)
                d.circle(p,blend(self.palette[-1],self.paper.get_at((u,v)),.45+.55*k),(u,v),int(2+k*3))
        if self.subject=="Farmer":
            for i in range(4):
                a=t*.6+i*pi/2
                d.line(p,self.palette[-1],(315,151),(315+49*cos(a),151+49*sin(a)),2)
                d.line(p,self.palette[2],(315+19*cos(a),151+19*sin(a)),(315+46*cos(a),151+46*sin(a)),5)
            d.circle(p,self.palette[9],(315,151),6)
        if self.subject in ("wilderness","bandit","night"):
            for i in range(17):
                k = (t*1.3+i/17)%1
                x=340+int((1-k)*9*sin(i*4)+k*4)
                d.circle(p,blend((255,232,97),(221,56,15),k),(x,257-int(k*25)),max(1,int(6*(1-k))))
        if self.subject=="Alchemist":
            for i in range(18):
                x,y=int(243+i*11+4*cos(t+i)),int(232+13*sin(t*.6+i*8))
                d.circle(p,(174,254,210),(x,y),1+int(sin(t+i)>.6))
        return p
