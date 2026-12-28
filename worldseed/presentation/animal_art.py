"""Field-guide sprites. Draw patterned coats over articulated legs and necks."""
from math import sin, cos, tau

from .character_attire import INK, WOOL, BRASS, ramp, mix

BONE = (247, 232, 193)
BARK = (103, 63, 42)
CORAL = (187, 57, 52)
EMBER = (254, 133, 53)


class Plate:
    def __init__(self, pg, look, style, color):
        self.pg = pg
        self.d = pg.draw
        self.art = pg.Surface((128,96), pg.SRCALPHA)
        self.spec = look.species
        self.style = style
        self.pose = look.pose
        self.variant = look.coat
        if self.spec == 'chicken':
            color = ((228,202,162), (180,84,38), (231,173,98), (238,227,201))[self.variant]
        self.p = ramp(mix(color, BARK, self.variant*.046))
        self.low = self.pose.action in ('dead','sleep')
        self.feed = self.pose.action == 'graze'
        angle = tau*self.pose.phase/8
        self.stride = round(sin(angle)*8) if self.pose.phase >= 0 else 0
        self.lift = round(cos(angle)*6) if self.pose.phase >= 0 else 0

    def line(self, color, *points, w=1):
        self.d.lines(self.art, color, False, points, w)

    def shape(self, color, *points, outline=INK):
        self.d.polygon(self.art, color, points)
        if outline:
            self.d.polygon(self.art, outline, points, 1)

    def oval(self, color, x,y,rx,ry, outline=None):
        rect=(x-rx,y-ry,2*rx+1,2*ry+1)
        self.d.ellipse(self.art,color,rect)
        if outline:
            self.d.ellipse(self.art,outline,rect,1)

    def volume(self, palette, x,y,rx,ry):
        self.oval(palette[2],x,y,rx,ry,INK)
        self.oval(palette[3],x-1,y-ry//6,rx-2,ry*4//5)
        self.oval(palette[4],x-2,y-ry*2//3,rx*2//3,ry//4)

    def eye(self,x,y):
        if self.low:
            self.line(INK,(x-2,y),(x,y+1),(x+2,y),w=2)
            return
        glow = self.spec in ('briar_wight','ash_hound','cave_stalker','cave_crawler')
        self.oval(self.p[4],x-1,y-1,4,3)
        self.oval(INK,x,y,3,3)
        self.oval(EMBER if glow else BRASS,x,y,2,2)
        self.oval(INK,x+1,y,1,2)
        self.art.set_at((x-1,y-1),BONE)

    def tuft(self, x,y,color,count=4):
        for i in range(count):
            xx = x+i*4
            yy = y+(i*7+self.variant*3)%5
            self.line(color, (xx,yy), (xx+2,yy+2), (xx+4,yy), w=2)

    def limb(self, start, mid, end, width, color):
        for k,c in ((width+2,INK),(width,color)):
            self.line(c, start,mid,end,w=k)
            self.oval(c,*mid,k//2,k//2)
        self.line(self.p[4],start,mid)

    def bird(self):
        p,s = self.p,self.spec
        tall = s=='great_blue_heron'
        hen = s=='chicken'
        fowl = s in ('turkey','grouse')
        y = (78 if self.low else 43 if tall else 62)-abs(self.lift)//3
        foot = (228,153,58) if not tall else (96,80,54)
        if not self.low:
            for side in (-1,1):
                x=58+side*(6+self.stride)
                end=94-max(0,self.lift*side)
                self.limb((58+side*6,y+7),(54+side*5,(end+y)//2+4),(x,end-3),3,foot)
                self.line(INK,(x-4,end-2),(x+1,end-1),(x+10,end),w=3)
                self.line(foot,(x-3,end-3),(x+1,end-2),(x+9,end-1),w=2)
                self.line(foot,(x+1,end-2),(x+4,end+1),w=2)
        if fowl:
            for i in range(9):
                a=tau*(.65-i*.054)
                x,ty=39+round(31*sin(a)),y-4+round(33*cos(a))
                self.limb((47,y),(x,ty),(x,ty),9,p[2])
                self.oval(p[4],x,ty,4,4)
                self.oval(BARK,x,ty+2,3,3)
        elif hen:
            for i in range(4):
                x=14+i*5
                self.shape((52,62,63),(46,y+6),(x-2,y-10-i*4),(x+4,y-15-i*5),
                           (x+11,y-12-i*5),(48,y-4))
                self.line((103,136,129),(x+2,y-13-i*5),(x+8,y-10-i*4),(43,y))
        else:
            self.shape(p[2],(52,y-9),(9,y-12),(25,y+4),(49,y+6))
        self.volume(p,58,y,30,16 if hen or fowl else 13)
        x,hy=(96,84) if self.feed or self.low else (86,13 if tall else y-26 if hen or fowl else y-15)
        neck_color = (30,94,80) if s=='mallard' else (175,69,54) if s=='turkey' else p[3]
        neck = ramp(neck_color)
        elbow = (76,hy+8) if not tall else (77,hy+9)
        self.limb((74,y),elbow,(x,hy),10 if tall or s=='turkey' else 17,neck_color)
        self.line(neck[4],(77,y-4),(elbow[0]+1,elbow[1]),(x,hy),w=3)
        if s=='mallard':
            self.line(BONE,(75,hy+6),(84,hy+12),w=3)
        self.volume(neck,x,hy,10,9)
        beak = 28 if tall else 18 if s=='mallard' else 12
        self.shape(BRASS,(x+7,hy-1),(x+beak+5,hy+2),(x+beak,hy+5),(x+7,hy+4))
        self.line(BARK,(x+9,hy+3),(x+beak,hy+3))
        if hen or s=='turkey':
            for i in range(3):
                self.oval(CORAL,x-8+i*5,hy-9,4,4+i%2*2,INK)
            self.oval(CORAL,x+5,hy+8,4,6,INK)
            self.line((250,121,94),(x-7,hy-11),(x+1,hy-12),w=2)
        elif tall:
            self.shape(INK,(x+4,hy-4),(x-9,hy-7),(x-21,hy+2),(x-9,hy-2))
        self.eye(x+2,hy-2)
        self.shape(p[2],(64,y-9),(47,y-11),(20,y-5),(38,y+7),(62,y+9),(70,y+2))
        for i in range(4):
            self.line(p[4] if i<3 else p[1],(25+i*4,y-5+i*3),(44,y-8+i*4),(63,y-6+i*4),w=2)
        self.volume(p,56,y-2,14,8)
        self.tuft(44,y-6,p[2])
        self.tuft(52,y-3,p[4],3)
        if s=='mallard':
            self.line(BONE,(31,y+2),(48,y+6),w=4)
            self.line((68,81,134),(31,y),(48,y+4),w=4)

    def hare(self):
        p=self.p
        y=(74 if self.low else 70)-abs(self.lift)//2
        self.oval(BONE,26,y+2,8,8,INK)
        self.volume(p,57,y,28,20)
        self.volume(p,45,y+5,17,16)
        self.tuft(35,y,p[2])
        self.limb((74,y),(74,y+12),(75+self.stride,92-max(0,self.lift)),7,p[3])
        for x in (49-self.stride,77+self.stride):
            self.oval(p[4],x,92-max(0,self.lift if x>63 else -self.lift),10,3,INK)
        self.oval(p[5],77,y+1,11,10)
        x,hy=(93,81) if self.low or self.feed else (84,50)
        for shift in (0,13):
            tip=x-(45 if self.low or self.feed else 25)+shift*2
            top=hy-(16 if self.low or self.feed else 43)
            self.shape(p[3],(x-8,hy),(tip,top+7),(tip+2,top),(tip+9,top+3),(x+5,hy))
            self.line((172,106,98),(tip+5,top+7),(x-1,hy-4),w=4)
            self.oval(p[1],tip+4,top+3,4,3)
        self.volume(p,x,hy,15,14)
        self.oval(p[5],x+10,hy+7,9,6)
        self.oval(BARK,x+17,hy+4,3,2)
        self.eye(x+6,hy-3)

    def antlers(self,x,y):
        s=self.spec
        color=BARK if s!='briar_wight' else (77,73,42)
        for side in (-1,1):
            a,b=x+side*6, y-8
            if s=='moose':
                self.shape((171,123,76),(a,b),(a+side*15,b+1),(a+side*24,b-9),
                           (a+side*22,b-15),(a+side*15,b-9),(a+side*12,b-17),(a+side*9,b-9),
                           (a+side*4,b-13))
            else:
                end = a+side*13
                self.line(INK,(a,b+3),(end,b-6),(end+side*4,b-15),w=5)
                self.line(color,(a,b+3),(end,b-6),(end+side*4,b-15),w=3)
                for i in (0,6):
                    self.line(BARK,(end-side*i,b-5+i//2),(end-side*(4+i),b-15+i//2),w=3)
                    self.line(WOOL,(end-side*(4+i),b-15+i//2),(end-side*(3+i),b-12+i//2),w=2)
                if s=='briar_wight':
                    self.oval((138,157,75),end,b-12,5,4)

    def tail(self,x,y):
        p,s=self.p,self.spec
        if self.style=='cattle':
            self.line(p[1],(x+6,y-8),(x-3,y-1),(x-8,y+26),w=4)
            self.oval(BARK,x-8,y+26,3,6)
        elif s=='pig':
            self.d.circle(self.art,p[2],(x-3,y-6),6,3)
            self.line(p[2],(x-8,y-9),(x+1,y-3),w=3)
        elif s in ('lynx','badger'):
            self.oval(p[1],x,y-7,6,5,INK)
        elif self.style in ('mustelid','hound'):
            if s=='beaver':
                self.oval((73,48,35),x-13,y+14,18,6,INK)
                for i in range(6):
                    self.line(p[2],(x-22+i*4,y+11),(x-25+i*4,y+16))
                return
            width = 5 if s=='muskrat' else 11 if s=='river_otter' else 16
            end=(x-23,y+11-self.stride//2)
            self.limb((x+13,y-6),(x-11,y+6),end,width,p[3])
            self.oval(p[3],*end,width//2,width//2,INK)
            self.line(p[4],(end[0],end[1]-width//3),(x-12,y+3),(x+4,y-6),w=2)
            if s=='raccoon':
                for i in range(3):
                    self.line(p[1],(x-i*6-6,y-5+i*3),(x-i*6,y+10+i*3),w=5)
            if s=='red_fox':
                self.oval(BONE,*end,8,7,INK)
                self.line(BONE,(x-24,end[1]+1),(x-11,y+6),w=6)
        else:
            self.oval(p[4],x,y-3,5,7,INK)

    def coat(self,x,y,rx,ry):
        p,s=self.p,self.spec
        self.volume(p,x,y,rx,ry)
        if s=='cow':
            for a,b,w,h in ((-21,-5,10,9),(-11,0,7,10),(16,-10,10,7),(10,-4,6,7)):
                self.oval((66,45,40),x+round(a*rx/35)+self.variant,y+b,round(w*rx/35),h)
            if self.pose.dx or self.pose.dy<0:
                udder=x-11 if self.pose.dx else x
                self.oval((211,134,123),udder,y+ry-1,10,5,INK)
                for i in range(3):
                    self.oval((181,101,100),udder-5+i*5,y+ry+2,1,4)
        elif s=='sheep':
            for j in range(3):
                for i in range(5):
                    xx=x-23+i*11+j%2*4
                    yy=y-12+j*11+(i*3+self.variant)%5
                    self.oval(p[3],xx,yy,9,9)
                    self.line(p[2],(xx-6,yy+5),(xx,yy+8),(xx+6,yy+6),w=2)
                    self.line(p[5],(xx-7,yy-1),(xx-3,yy-5),(xx+2,yy-6),w=2)
        elif s in ('lynx','deer','harbor_seal','cave_grazer','briar_wight'):
            for i in range(13):
                xx,yy=x-17+(i*17)%33, y-8+(i*11+self.variant)%14
                self.oval(p[2] if s in ('lynx','harbor_seal') else p[5],xx,yy,2,1)
        elif s in ('marsh_boar','boar','brown_bear','ash_hound','wolf','cave_stalker'):
            for i in range(7):
                yy=y-ry+3+(3-i)**2//2
                xx=x-21+6*i
                self.shape(p[2],(xx,yy+5),(xx-7,yy-5),(xx+7,yy),(xx+10,yy+5),outline=None)
                self.line(p[4],(xx-4,yy-3),(xx+2,yy))
        if s!='sheep':
            self.tuft(x-14,y+4,p[2],5)
            self.tuft(x+7,y-7,p[4],3)

    def mammal(self):
        p,s,kind=self.p,self.spec,self.style
        long_tail = kind in ('hound','mustelid')
        hoof = kind in ('hart','caprine','cattle','fleece','swine')
        ry = {'hart':16,'ursine':22,'cattle':21,'fleece':19,'swine':19,
              'mustelid':13,'hound':14,'caprine':17,'seal':15}[kind]
        rx = 35 if kind in ('cattle','swine','ursine','seal') else 30
        hip = 63 if long_tail else 56
        y = {'hart':46,'cattle':50,'caprine':51,'ursine':56,'hound':59,
             'fleece':58,'swine':62,'mustelid':70,'seal':77}[kind]
        if self.low:
            y=93-ry
        else:
            y-=abs(self.lift)//3
        strike = self.pose.action=='pounce'
        thrust = (0, -3, -5, -3, 3, 8, 8, 6, 4, 2, 1, 0)[self.pose.phase%12] if strike else 0
        if strike:y-=max(0,thrust)
        if kind=='seal':
            self.shape(p[2],(42,y-8),(5,y-15),(12,y-4),(3,y+3),(36,y+8))
        else:
            self.tail(hip-rx,y)
        for side in (-1,1):
            if kind!='seal':
                for sign in (-1,1):
                    dx = (rx-13)*sign
                    x = hip+dx+side*3
                    advance = side*sign*self.stride
                    toe = x+side*4+advance
                    sole = 93-max(0,side*sign*self.lift)
                    if self.low:
                        toe += sign*12
                    if strike and sign>0:
                        toe+=thrust*3
                        sole-=max(0,thrust)*(4 if side==1 else 2)
                    width = 5 if kind=='hart' else 11 if kind=='ursine' else 7
                    base = p[1] if side<0 else p[3]
                    self.limb((x,y+6),(x-sign*3+advance//2,(y+sole)//2+3),
                              (toe,sole-3),width,base)
                    self.oval(p[1] if hoof or side<0 else p[2],toe+2,sole-1,width//2+2,3,INK)
                    self.line(p[4],(toe+2,sole-2),(toe+4,sole-2))
                    self.oval(base,x,y+6,width,ry-2)
            if side<0:
                self.coat(hip,y,rx,ry)
        if kind=='seal':
            self.shape(p[2],(69,y+3),(85+self.stride,92-self.lift//2),(76,95),(60,y+7))
        if kind=='hart':
            x,hy=(96,28)
        elif kind in ('cattle','caprine','fleece'):
            x,hy=(94,y-13)
        elif kind=='swine':
            x,hy=94,y+3
        else:
            x,hy=99,y-11
        if strike:
            x=min(102,x+thrust)
            hy+=thrust
        if self.low or self.feed:
            x,hy=96,78
        neck = (BARK if s=='elk' else p[3])
        self.limb((hip+rx-13,y+1),(x-10,(y+hy)//2),(x,hy),20,neck)
        self.oval(neck,hip+rx-15,y,10,9)
        self.oval(neck,x-10,(y+hy)//2,10,10)
        self.line(p[4],(hip+rx-17,y-10),(x-7,hy-7),w=3)
        if kind=='hart' and s!='pronghorn':
            self.antlers(x,hy)
        if kind in ('caprine','cattle') or s=='pronghorn':
            for i in (-1,1):
                self.shape(BONE,(x+i*5,hy-5),(x+i*15,hy-15),(x+i*16,hy-22),
                           (x+i*19,hy-15),(x+i*11,hy-5))
        face = ramp((81,60,53)) if kind=='fleece' else p
        if kind in ('ursine','mustelid'):
            self.oval(face[2],x-9,hy-10,6,6,INK)
            self.oval(face[4],x-9,hy-10,3,3)
        elif kind!='seal':
            for i in (-1,1):
                xx=x+i*7
                tip=xx+i*(5 if kind=='hound' else 13)
                top=hy-(21 if kind=='hound' else 17 if kind=='swine' else 13)
                self.shape(face[2],(xx-6,hy-6),(tip,top),(xx+6,hy-6))
                self.line(face[4],(xx,hy-7),(tip,top+3),w=2)
                if s=='lynx':
                    self.line(INK,(tip,top),(tip+2*i,top-6),w=2)
        self.volume(face,x,hy,15,13)
        if s in ('badger','raccoon','pronghorn'):
            self.line(BONE,(x-9,hy-9),(x+6,hy-6),(x+13,hy+1),w=5)
            self.line(INK,(x-11,hy+1),(x+8,hy-2),w=6)
        if kind in ('fleece','caprine'):
            self.oval(p[4],x-3,hy-10,10,5)
            self.tuft(x-11,hy-13,p[3])
        if kind=='caprine':
            self.shape(p[2],(x+2,hy+7),(x+9,hy+23),(x+13,hy+8))
        if s=='cow':
            self.oval((62,44,41),x-5,hy-4,8,7)
            self.oval((62,44,41),x+8,hy-4,4,6)
        self.eye(x+5,hy-3)
        # A broad wet nose on livestock, narrow light jaws on predators.
        if kind in ('swine','cattle'):
            self.oval((199,114,103) if s in ('cow','pig') else p[4],x+13,hy+7,10,7,INK)
            for i in (12,19):
                self.oval(p[1],x+i,hy+6,1,3)
            if s in ('boar','marsh_boar'):
                self.shape(BONE,(x+7,hy+10),(x+15,hy+1),(x+12,hy+12))
        else:
            muzzle = 13 if kind in ('hart','hound','ursine') else 9
            self.oval(face[5],x+muzzle,hy+6,9,6,face[1])
            self.oval(INK,x+muzzle+6,hy+3,4,3)
            self.line(face[1],(x+muzzle+6,hy+5),(x+muzzle+3,hy+8),(x+muzzle-3,hy+8))

    def crawler(self):
        p=self.p
        y=77 if self.low else 60
        for side in (-1,1):
            for i in range(4):
                x=64+side*(i*11+17)
                self.limb((66,y),(x,y-8-i*3-self.lift*side),(x+self.stride*side,95-i),5,p[3])
        for i in range(4):
            self.volume(p,36+14*i,y,18-i,20-i*2)
            self.tuft(25+14*i,y-8,p[4])
        for i in range(3):
            self.eye(86+i*6,y-8+i*5)
        self.shape(BONE,(92,y+4),(101,y+18),(102,y+4))
        self.shape(BONE,(86,y+6),(95,y+20),(96,y+5))

    def paint(self):
        if self.style=='bird':
            self.bird()
        elif self.style=='hare':
            self.hare()
        elif self.style=='crawler':
            self.crawler()
        else:
            self.mammal()
        if self.pose.dx < 0:
            return self.pg.transform.flip(self.art,True,False)
        return self.art
