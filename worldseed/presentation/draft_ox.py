"""Muscular draft cattle, harnesses and yokes for freight teams."""
from .animal_art import Plate, BONE, BRASS, INK, ramp
from .animal_models import AnimalLook

COATS=((139,77,44),(183,134,78),(98,60,44),(150,113,91),(182,95,43),(102,76,64))
SADDLE=ramp((110,52,28))
IVORY=ramp((225,205,162))
HORN=(93,68,57)


class DraftOx(Plate):
    """Draw in right-facing coordinates, mirroring the finished harness too."""

    def __init__(self,pg,look,dye):
        super().__init__(pg,AnimalLook('ox',look.coat,look.pose),'cattle',COATS[look.coat])
        self.trim=ramp(dye)
        self.hitch=look.front_hitch
        self.end=not look.pose.dx
        self.side=not look.pose.dy
        self.toward=look.pose.dy>0
        self.bob=abs(self.lift)//3

    def strap(self,*points,width=5):
        for c,w in ((INK,width+2),(SADDLE[3],width),(SADDLE[4],1)):
            self.line(c,*points,w=w)

    def stud(self,x,y,r=4):
        for c,s in ((INK,r+1),(BRASS,r),(self.trim[2],r-1)):
            self.oval(c,x,y,s,s)
        self.line(BONE,(x-1,y-2),(x+1,y-2))
        self.oval(BRASS,x,y,1,1)

    def legs(self,x,y,near):
        p=self.p
        for fore in (-1,1):
            sign=fore if near else -fore
            if self.end:
                thigh=x+(12 if near else 17)*fore
                stride=self.stride*sign//4
            else:
                thigh=x+fore*(23 if self.side else 16)
                thigh+=(4 if self.side else 11)*(1 if near else -1)*(-1 if self.toward else 1)
                stride=self.stride*sign
            sole=(93 if near else 88)-max(0,self.lift*sign)
            toe=thigh+stride
            knee=thigh+stride//2-5
            color=p[3] if near else p[2]
            self.limb((thigh,y+6),(knee,y+23),(toe,sole-4),8,color)
            self.line(p[1],(knee-3,y+22),(toe-3,sole-4),w=2)
            self.line(IVORY[3 if near else 2],(toe-2,sole-10),(toe,sole-4),w=5)
            self.shape(p[1],(toe-4,sole-5),(toe+3,sole-6),(toe+7,sole+1),
                       (toe+3,sole+2),(toe-5,sole+2))
            self.line(IVORY[2],(toe-3,sole-4),(toe+2,sole-5))
            self.line(INK,(toe+2,sole-2),(toe+3,sole+1))

    def horn(self,x,y,sign):
        def at(u,v):
            return (x+sign*u,y+v)
        self.shape(IVORY[2],at(8,-6),at(17,-7),at(23,-14),at(24,-22),
                   at(19,-14),at(15,-13),at(8,-14))
        self.line(BONE,at(10,-13),at(16,-11),at(20,-13),at(23,-18),w=2)
        self.line(HORN,at(22,-17),at(24,-22),w=2)
        self.line(BRASS,at(15,-12),at(16,-7),w=2)

    def head(self,x,y):
        p=self.p
        for sign in (-1,1):
            if self.side and sign>0:
                self.horn(x-4,y,sign)
            else:
                self.horn(x,y,sign)
            self.oval(p[2],x+sign*16,y-3,7,4,INK)
            self.oval(SADDLE[4],x+sign*16,y-2,4,2)
        self.volume(p,x,y,15,16)
        if self.end and not self.toward:
            self.tuft(x-7,y-7,p[3],4)
            return
        nose=x+(0 if self.end else 12 if self.side else 7)
        hy=y+(11 if self.side else 15)
        self.shape(p[3],(x-13,y),(x+12,y-3),(nose+9,hy),(nose-10,hy+1),
                   (x-10,y+6),outline=None)
        self.shape(IVORY[3],(x-7,y-10),(x-4,y-14),(x+3,y-12),(x+9,y-14),
                   (x+4,y-6),(nose+1,hy),(nose-4,hy+1),(x-2,y-5),outline=None)
        self.tuft(x-5,y-13,BONE,3)
        eyes=(-1,1) if not self.side else (-1,)
        for side in eyes:
            ex=x+(8*side if self.end else 12*side+3 if not self.side else 1)
            self.eye(ex,y-2)
            self.line(p[1],(ex-4,y-6),(ex+2,y-7),(ex+4,y-6))
        self.strap((x-12,y-6),(x-10,y+4),(nose-6,hy),(nose+6,hy),width=3)
        self.stud(x-10,y+4,2)
        self.oval(IVORY[3],nose,hy+2,10,7,INK)
        self.oval((76,47,43),nose+1,hy,9,5)
        for u in (-4,5):
            self.oval(INK,nose+u,hy,2,2)
            self.line(IVORY[2],(nose+u-2,hy-2),(nose+u+1,hy-3))
        self.d.circle(self.art,BRASS,(nose+1,hy+5),3,1)

    def back(self,x,y,w):
        p=self.p
        self.volume(p,x,y,w,22)
        for side in (-1,1):
            u=x+side*(w-14)
            self.oval(p[2],u,y+4,13,17)
            self.oval(p[3],u-2,y+2,10,14)
            self.line(p[4],(u-6,y-7),(u-9,y+1),(u-8,y+5),w=2)
        self.shape(p[2],(x-w+8,y+7),(x-4,y+15),(x+w-6,y+6),(x+11,y+19),
                   (x-8,y+19),outline=None)
        self.tuft(x-10,y-5,p[4],4)
        self.tuft(x-1,y+7,p[2],3)
        self.line(p[5],(x-w+13,y-16),(x-3,y-19),(x+7,y-18))
        if self.side:
            self.strap((x-15,y-20),(x-11,y-6),(x-15,y+10),(x-20,y+17),width=4)
            self.strap((x-w,y+1),(x-13,y+4),(x+13,y+5),(x+18,y+2),width=4)
            self.stud(x-13,y+4,3)
        elif not self.toward:
            self.strap((x-w+4,y+4),(x,y+8),(x+w-6,y+5),width=4)
            self.stud(x,y+8,3)

    def harness(self,x,y):
        if self.end:
            pts=((x-33,y-2),(x-25,y+2),(x-14,y+5),(x+14,y+5),(x+25,y+2),(x+33,y-2))
        else:
            pts=((x-8,y-22),(x-11,y-13),(x-8,y+2),(x-1,y+15),(x+6,y+17))
        # A padded collar carries the timber bows, with a hanging brass bell.
        for c,w in ((INK,11),(IVORY[2],9),(SADDLE[1],7),(SADDLE[3],5),(BRASS,1)):
            self.line(c,*pts,w=w)
        for i in (1,-2):
            self.stud(*pts[i],4 if i==1 else 3)
        u,v=pts[-2]
        self.line(INK,(u,v+2),(u,v+8),w=3)
        self.shape(BRASS,(u-2,v+6),(u+2,v+6),(u+4,v+13),(u-4,v+13))
        self.line(BONE,(u-1,v+7),(u-2,v+10))

    def paint(self):
        x=64 if self.end else 55 if self.side else 58
        y=48-self.bob
        w=24 if self.end else 35 if self.side else 30
        hx=64+self.stride//4 if self.end else 96 if self.side else 89
        hy=y-(8 if self.side else 5 if self.toward else 15)
        tx=x if self.end else x-w+3
        def tail():
            end=tx+(-12 if not self.end else 3)+self.stride//3
            self.line(INK,(tx,y-6),(end,y+5),(end-2,y+23),w=5)
            self.line(self.p[3],(tx,y-6),(end,y+5),(end-2,y+23),w=3)
            self.oval(self.p[1],end-2,y+23,4,6,INK)
        self.legs(x,y,False)
        if self.side or self.toward:
            tail()
        else:
            self.head(hx,hy)
        self.legs(x,y,True)
        self.back(x,y,w)
        if self.side or self.toward:
            self.oval(self.p[3],hx-12,hy+6,15,15)
            self.head(hx,hy)
        else:
            tail()
        self.harness(64 if self.end else 81 if self.side else 76,
                     y+(11 if self.toward else -21 if self.end else -4))
        if self.hitch:
            # Extra height for the shafts keeps the team on its hoof line.
            rig=self.pg.Surface((128,120),self.pg.SRCALPHA)
            if self.end and self.toward:
                for side in (-1,1):
                    a,b=(64+16*side,17),(64+28*side,42)
                    cpl=(64+25*side,y+37)
                    for c,width in ((INK,7),(SADDLE[3],5),(BRASS,1)):
                        self.d.lines(rig,c,False,(a,b,cpl),width)
            rig.blit(self.art,(0,24))
            self.art=rig
        return self.pg.transform.flip(self.art,True,False) if self.pose.dx<0 else self.art
