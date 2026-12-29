"""Bake directional WORLDSEED animal plates. Run with pygame-ce from the repo root."""
from __future__ import annotations

from math import cos, sin, pi, hypot
from pathlib import Path
import sys

import pygame as pg

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from worldseed.presentation.animal_models import PLATES, BEARINGS, ATLAS

INK=(28,22,24)
HORN=(223,198,149)
BONE=(240,228,196)
GOLD=(255,168,55)
HOT=(242,69,24)
S=3


def tone(c, light):
    return tuple(min(255,max(10,int((v+12)*light)-9)) for v in c)


# Shoulder height, backbone half length, rib depth, head reach and elevation.
BUILD={
    'hart':(37,20,13,16,18),'hound':(29,20,11,15,4),'caprine':(33,19,14,14,12),
    'cattle':(34,22,17,13,7),'ursine':(32,21,19,13,3),'swine':(25,21,16,12,-3),
    'fleece':(28,19,16,15,10),'mustelid':(16,20,10,13,2),'hare':(21,13,14,11,10),
    'seal':(12,23,12,12,10),'bird':(22,14,12,12,13),'crawler':(20,17,12,10,-1),
}
# Anatomy, tactics and timing vary within each family.
STRIKES={
    'chicken':'spur','turkey':'fan','grouse':'flush','mallard':'wing','great_blue_heron':'spear',
    'herring_gull':'dive','rabbit':'kick','snowshoe_hare':'leap','cow':'hook','sheep':'butt',
    'pig':'nip','boar':'gore','marsh_boar':'sweep','mountain_goat':'ram','elk':'rack',
    'moose':'stomp','deer':'rear','pronghorn':'jab','brown_bear':'swat','wolf':'maul',
    'red_fox':'spring','lynx':'claw','ash_hound':'flare','badger':'clamp','beaver':'chisel',
    'river_otter':'twist','raccoon':'rake','muskrat':'lunge','harbor_seal':'snap',
    'cave_grazer':'crush','cave_stalker':'rend','cave_crawler':'impale','briar_wight':'thorn',
}


class Rig:
    def __init__(self,spec,heading,action,t):
        self.s=spec
        self.kind,hexcoat,_=PLATES[spec]
        self.coat=tuple(bytes.fromhex(hexcoat))
        self.a,self.b=(v/hypot(*heading) for v in heading)
        self.pic=pg.Surface((192*S,160*S),pg.SRCALPHA)
        self.h,self.l,self.r,self.reach,self.rise=BUILD[self.kind]
        if spec=='great_blue_heron':
            self.h,self.r,self.rise=36,10,25
        if spec=='pronghorn':self.r=11
        if spec=='moose':self.r=16
        if spec=='lynx':self.l=16
        self.step=pi*t/4
        self.walk=action=='walk'
        self.low=action in ('sleep','dead')
        self.dead=action=='dead'
        self.graze=action=='graze'
        self.move=STRIKES[spec]
        self.id=list(STRIKES).index(spec)
        self.hit=0
        self.wind=0
        if action=='strike':
            # Twelve frames, first contact at the duel's impact cue.
            peak=5.2+(self.id%4)*.32
            self.hit=max(0,1-abs(t-peak)/(3.6+self.id%3*.36))
            self.wind=max(0,1-abs(t-2)/2.5)
        self.swing=sin(self.step) if self.walk else 0
        if self.walk:self.h+=1.8*cos(self.step*2)
        if self.low:self.h=self.r*.84
        if self.move in ('spring','leap','flare','flush','dive','claw','rend'):
            self.h+=self.hit*(10+self.id%6)-self.wind*5
        self.z0=self.h
        self.charge=self.hit*(3+self.id%6)-self.wind*4
        self.d=self.pic

    def xy(self,p):
        x,y,z=p
        return (round(S*(96+(x+self.charge)*self.a-y*self.b)),
                round(S*(126+(.32*(x*self.b+y*self.a))-z)))

    def path(self,c,*pts,width=1):
        pg.draw.lines(self.d,c,False,[self.xy(p) for p in pts],max(1,round(width*S)))

    def leaf(self,c,*pts):
        points=[self.xy(p) for p in pts]
        pg.draw.polygon(self.d,c,points)
        pg.draw.lines(self.d,INK,True,points,2)

    def orb(self,c,p,w,h):
        x,y=self.xy(p)
        for f,light in ((1.02,.39),(.95,.64),(.86,.81),(.72,1.),(.51,1.12),(.28,1.23)):
            rect=pg.Rect(0,0,max(2,round(w*f*2*S)),max(2,round(h*f*2*S)))
            rect.center=x-round((1-f)*w*S*.3),y-round((1-f)*h*S*.74)
            pg.draw.ellipse(self.d,tone(c,light),rect)

    def joint(self,c,p,q,r,end):
        x,y=self.xy(p);u,v=self.xy(q)
        mag=max(1,hypot(x-u,v-y))
        dx,dy=(y-v)/mag,(u-x)/mag
        for f,k in ((1.06,.42),(.87,.74),(.64,.98),(.31,1.19)):
            pigment=tone(c,k if r<6 else .62+k*.38)
            a,b=S*f*r,S*f*end
            lift=(1-f)*S*min(r,end)*.65
            pg.draw.polygon(self.d,pigment,[(x+a*dx,y+a*dy-lift),(u+b*dx,v+b*dy-lift),
                                            (u-b*dx,v-b*dy-lift),(x-a*dx,y-a*dy-lift)])
            pg.draw.circle(self.d,pigment,(x,y-lift),max(1,round(a)))
            pg.draw.circle(self.d,pigment,(u,v-lift),max(1,round(b)))

    def limbs(self,side):
        c=tone(self.coat,.62 if side<0 else .94)
        k=self.kind
        for axis in ((1,) if k=='bird' else (-1,1)):
            ang=self.step+(pi if side<0 else 0)+(pi*.78 if axis<0 else 0)
            stride=sin(ang)*9 if self.walk else 0
            lift=max(0,cos(ang))*7 if self.walk else 0
            x=(self.l-3)*axis if k!='bird' else -1
            y=side*self.r*.54
            z=self.h
            r=self.r*(.49 if axis>0 else .62)
            if k=='bird':r=2.4;c=GOLD if self.s!='great_blue_heron' else (94,79,57)
            if k=='seal':
                self.leaf(c,(x,y,z),(x-12-stride,y*3,2),(x-3,y*3,1),(x+8,y,z))
                continue
            if self.low:
                self.joint(c,(x,y,z),(x+axis*12,y*2,3),r,2.5)
                continue
            if axis>0 and self.move in ('stomp','rear','swat','claw','rake','rend','spur','thorn'):
                stride+=self.hit*(17+self.id%10)
                lift+=self.hit*(z*(.62 if side<0 else 1.04))-self.wind*2
            if axis<0 and k=='hare':
                stride-=self.hit*20
                lift+=self.hit*(10+self.id%6)
            if k=='hare' and axis<0:r=10
            # Weight sits on a diagonal pair, the off-side pair braces
            # beneath the shoulder and haunch during bites and horn strikes.
            foot=x+stride+(-axis*8 if side<0 and not self.walk else 0)
            if k=='bird' and side<0:foot=x+stride+7
            if self.move in ('flare','maul','spring','twist','lunge','impale'):
                foot+=axis*self.hit*9
            elif self.move in ('butt','crush','gore','jab','hook','ram','sweep'):
                foot+=axis*self.hit*5
            knee=(x-axis*5+stride*.48,y,z*.59+lift*.55)
            ankle=(foot+axis*3-3,y,z*.28+lift*.72)
            hoof=(foot,y,2+lift)
            self.joint(c,(x,y,z-r*.4),knee,r*.84,r*.48)
            self.joint(c,knee,ankle,r*.51,r*.29)
            self.joint(c,ankle,hoof,r*.3,r*.23)
            if k=='bird':
                for n in (-1,0,1):self.path(c,hoof,(foot+7,y+n*3,lift),width=1.35)
            elif k in ('hart','caprine','swine','fleece','cattle'):
                self.leaf(INK,(foot-2,y,5+lift),(foot+1,y,5+lift),(foot+4,y,lift),(foot-2,y,lift))
            else:
                self.joint(c,hoof,(foot+(7 if k=='hare' else 4),y,lift+2),2.7,2)
                for n in (-1,1):
                    self.path(BONE,(foot+4,y+n*1.3,lift+2),(foot+6,y+n*1.3,lift))

    def body(self):
        k,s,c=self.kind,self.s,self.coat
        x,z,r=self.l,self.h,self.r
        if self.low:z=self.r
        if k=='bird' and s=='turkey':
            for j in range(-7,8):
                self.joint(c,(-11,0,z),(-27,j*2.3,z+23-abs(j)*1.6+self.hit*9),2,3)
                self.path(HORN,(-27,j*2.3,z+22-abs(j)*1.6+self.hit*9),(-27,j*2.3,z+25-abs(j)*1.6+self.hit*9),width=2)
        elif k in ('hound','mustelid','cattle','hart','swine','bird','seal','hare'):
            length={'hound':25,'mustelid':23,'cattle':13,'bird':15,'seal':19}.get(k,7)
            if s=='lynx':length=8
            radius=6 if s in ('red_fox','raccoon','beaver','rabbit','snowshoe_hare','harbor_seal') else 3
            prev=(-x,0,z+4)
            for j in range(1,7):
                ink=c
                if s=='raccoon' and j%2:ink=INK
                if s=='red_fox' and j>=5:ink=BONE
                angle=j/6
                tip=(-x-length*angle,angle*(5+self.swing*6),max(2,z+5+angle*(7 if k=='bird' else -z*.68)+self.hit*j*.9))
                self.joint(ink,prev,tip,radius*(1.1-j*.09),radius*(1.02-j*.09))
                prev=tip
        self.joint(tone(c,.88),(-x,0,z),(x,0,z),r,r*.93)
        self.orb(c,(-x+2,0,z),r*.97,r*1.02)
        self.orb(c,(x-3,0,z),r*1.02,r*1.1)
        self.joint(c,(-x+4,0,z+1),(x-3,0,z),r*.94,r)
        # The outer coat flows across the joints, with a dark saddle,
        # warmer flanks, light belly and a change of grain at the shoulder.
        for j in range(420):
            f=((j*251+17)%421)/421
            v=((j*43+9)%109)/109
            px=-x-r*.56+f*(2*x+r*1.12)
            pz=z+r*(v*1.73-.79)
            y=r*(1-(v-.5)**2*2)*.9
            light=.78+.28*sin(v*pi)-.34*max(0,v*4-3)+(j%7)*.046
            if v<.21 and k in ('hart','hound','mustelid','bird'):light+=.36
            ink=tone(c,light)
            if s=='red_fox' and (v<.25 or px>x-3):ink=BONE
            if s=='raccoon' and v>.6:ink=tone(c,.62)
            if s=='boar':ink=tone(c,light*.77)
            if s=='marsh_boar' and j%7==1:ink=(95,104,56)
            if s=='ash_hound' and j%23==1:ink=HOT
            if s=='cow' and sin(px*.28)+cos(pz*.31)>.69:ink=(56,40,32)
            if s in ('deer','lynx','harbor_seal','cave_stalker') and j%7==0:
                ink=BONE if s=='deer' else INK
            if s=='briar_wight': ink=(48,35,30) if j%3 else (132,147,78)
            if k=='fleece' and j%4==0:
                self.orb(ink,(px,y,pz),2.8,2.35)
            else:
                self.path(ink,(px,y,pz),(px-1-j%4,y,pz-2-j%2),width=1.16+j%3*.46)
        if s in ('ash_hound','briar_wight','cave_stalker','boar','marsh_boar','brown_bear'):
            for j in range(15):
                n=j/15
                px=x-2*x*n
                fire=s=='ash_hound'
                up=z+r*.6
                spike=(px-7,0,up+4+(j*7%5)+((1-n)*10 if fire or s=='briar_wight' else 3))
                self.leaf(tone(c,.59),(px-6,1,up-3),spike,(px+2,1,up-2))
                if fire:self.path(HOT,(px-2,3,up-5),spike,width=1.5)
        if k=='bird':
            wing=14*self.hit+abs(self.swing)*4
            for j in range(10):
                self.joint(tone(c,.52+j*.055),(7,6,z+5),(-x-6+j,10+wing,z+5-j+wing),3,2)
                self.path(HORN,(-x-6+j,10+wing,z+5-j+wing),(-x+j,10+wing,z+5-j+wing))

    def crown(self,x,z,side):
        s,k=self.s,self.kind
        c=tone(self.coat,.7 if side<0 else 1.)
        if k=='hare':
            for i,col in enumerate([c,(161,103,91)]):
                self.joint(col,(x,side*4,z+4),(x-10+self.swing*3,side*8,z+26+self.swing*side*4),4-2*i,2.4-i)
        elif k in ('ursine','mustelid','seal'):
            if k!='seal':
                self.orb(c,(x-4,side*6,z+6),3.6,3.6)
                self.orb(INK,(x-4,side*6.8,z+6),2,2)
        else:
            h=15 if k=='hound' else 9
            end=(x-(4 if k=='hound' else 10),side*12,z+h)
            self.leaf(c,(x+3,side*4,z+5),end,(x-7,side*5,z+3))
            self.path(tone(c,.5),(x-2,side*5,z+5),end,width=2)
            if s=='lynx':self.path(INK,end,(x-6,side*13,z+h+5),width=1.6)
        if k not in ('hart','caprine','cattle') and s!='sheep':return
        high={'cow':8,'pronghorn':13,'sheep':9,'deer':17,'mountain_goat':16,'cave_grazer':20}.get(s,22)
        wide=21 if s in ('moose','briar_wight','cow') else 13
        if self.low:high=6
        shade=(82,65,42) if s=='briar_wight' else (168,135,98)
        p=(x,side*3,z+5)
        for j in range(1,6):
            f=j/5
            sweep=sin(f*pi*.58)
            tip=(x-14*f+7*sin(f*pi),side*(4+wide*sweep),z+4+high*f)
            if s=='sheep':tip=(x-8*sin(f*5),side*(6+f*7),z+2+8*cos(f*5))
            if s=='cow':tip=(x+f*4,side*(4+wide*f),z+4+high*f*f)
            self.joint(shade,p,tip,3-f*2,2.6-2.3*f)
            if k=='hart' and j in (2,3,4) and (s!='pronghorn' or j==3):
                sz=10 if s!='deer' else 6
                self.joint(shade,tip,(tip[0]+sz,tip[1]+side*j,tip[2]+sz-j),3.8 if s=='moose' else 1.6,.35)
            p=tip

    def head(self):
        s,k,c,t=self.s,self.kind,self.coat,self.hit
        x,z=self.l+self.reach,self.h+self.rise
        if self.walk:z+=self.swing*1.5
        if self.move in ('twist','sweep','hook','maul','rack'):
            x+=t*3
            z+=t*(5 if self.move=='hook' else -4)
        if self.move in ('clamp','chisel','nip'):z-=t*5
        if self.move in ('stomp','rear','swat'):z+=t*14
        if self.move=='spear':z-=t*12
        if self.move=='dive':x+=t*6
        if self.graze or self.low:z=10
        if self.low:x-=5
        if k=='bird':
            if s=='mallard':shade=(32,85,65)
            elif s=='turkey':shade=(149,49,45)
            else:shade=tone(c,1.1)
            z+=self.wind*8-t*(9+self.id%5)
            x+=t*6-self.wind*6
            bend=(self.l+2,0,(z+self.h)/2-1)
            self.joint(c,(self.l-5,0,self.h),bend,8,4)
            self.joint(shade,bend,(x,0,z),4,5)
            self.orb(shade,(x,0,z),7,7)
            bill=18 if s=='great_blue_heron' else 9
            self.joint(GOLD,(x+5,0,z),(x+bill,0,z-2),3,1.6 if s=='mallard' else .45)
            self.path(INK,(x+6,0,z-1),(x+bill,0,z-2))
            if s=='chicken':
                for j in range(4):self.orb((194,44,35),(x-3+j*2,0,z+6+j%2),2,3)
                self.orb((177,42,35),(x+4,0,z-6),2,4)
            for sign in (-1,1):
                self.orb(INK,(x+3,sign*5,z+2),1.65,1.6)
                self.path(BONE,(x+3,sign*5,z+2),(x+3,sign*5,z+2.7))
            return
        bite=k in ('hound','mustelid','ursine','seal')
        if k in ('caprine','cattle','fleece','hart'):
            z+=self.wind*5-t*(16+self.id%7)
            x+=t*6
        elif k=='swine':
            z+=10*t-self.wind*6
        else:
            x+=t*5-self.wind*4
            z+=t*(self.id%8-1)
        self.joint(tone(c,.94),(self.l-5,0,self.h),(x-3,0,z),self.r*.86,7)
        w=11 if k in ('cattle','ursine','swine') else 8
        dark=s in ('ash_hound','briar_wight','cave_stalker')
        face=(196,185,143) if s=='briar_wight' else c
        self.crown(x,z,-1)
        self.orb(face,(x,0,z),w,w)
        if s in ('badger','raccoon'):
            self.joint(BONE,(x-6,0,z+6),(x+8,0,z-3),3,3)
        length=6 if k=='hare' or s in ('lynx','raccoon') else 14 if k=='hart' else 12
        down=7 if k in ('hart','caprine','cattle') else 4
        jaw=(x+length-1,0,z-down-3-(t*7 if bite else 0))
        self.joint(tone(c,.65),(x,0,z-4),jaw,4,2.5)
        if t and bite:
            self.joint((112,41,36),(x+4,0,z-5),jaw,2,1.4)
            self.leaf(BONE,(x+8,4,z-3),(x+11,4,z-4),(x+10,4,z-9))
        snout=(x+length,0,z-down)
        self.joint(tone(face,1.11),(x+2,0,z),snout,6,4)
        self.orb((168,98,81) if s in ('pig','cow') else INK,snout,4,3)
        self.crown(x,z,1)
        if s=='briar_wight':
            for j in range(7):
                base=(x-10,6,z-2)
                end=(x-17+j*1.6,7,z-11-j*1.35)
                self.joint((70+j*5,76+j*8,36),base,end,2,.3)
        if s in ('lynx','cave_stalker'):
            for side in (-1,1):
                self.leaf(tone(c,1.32),(x-6,side*7,z+1),(x-8,side*12,z-10),(x+3,side*6,z-5))
        for side in (-1,1):
            if side<0 and self.a>.8:continue
            y=side*w*.79
            if s in ('badger','raccoon','wolf','red_fox','cave_stalker','briar_wight','pronghorn'):
                self.joint(tone(c,.42),(x-3,y,z+2),(x+5,y*.8,z),2.6,1.6)
            self.path(tone(face,1.35),(x-2,y,z+4),(x+6,y*.88,z+2),width=1.8)
            self.path(INK,(x,y,z+1),(x+5,y*.9,z),width=2.4)
            if not self.low:
                self.path(GOLD if not dark else (255,64,15),(x+2,y,z+1),(x+4,y*.92,z+1),width=1.55 if dark else 1.12)
                self.path(BONE,(x+3,y,z+1),(x+3,y,z+1.6),width=.9)
            if k=='swine' and s!='pig':
                self.joint(BONE,(x+7,side*4,z-6),(x+14,side*8,z+3),2.2,.4)
        if s=='briar_wight':
            for j in range(5):
                self.path(INK,(x+5+j,4,z-7),(x+4+j,5,z-11-j%2))
        if self.dead:self.path((123,37,26),jaw,(x+length,0,1),width=1.7)

    def spider(self):
        c=self.coat
        for i in range(4):
            for side in (-1,1):
                a=(i-1.5)*7
                q=self.swing*(-1)**i*side
                bend=cos(self.step)*(-1)**i*side if self.walk else 0
                limb=((i-1.5)*24,side*(21+4*bend),34+q*7+3*bend)
                tip=((i-1.5)*25+q*9,side*34,1+max(0,bend)*6)
                if self.low:limb=(a*2,side*13,11);tip=(a*2,side*19,4)
                if i==3:tip=(tip[0]+self.hit*12,tip[1],tip[2]+self.hit*17)
                self.joint(c,(a,0,self.h),limb,4,3)
                self.joint(c,limb,tip,3,.5)
        for i in range(3):self.orb(c,(-18+18*i,0,self.h),16-i*3,14-i*2)
        for side in (-1,1):
            self.joint(HORN,(23,side*6,self.h),(29+self.hit*10,side*3,self.h-10),3,.5)
            for i in range(3):self.orb(HOT,(27-i,side*(2+i*2),self.h+i),1.5,1.5)

    def render(self):
        if self.kind=='crawler':self.spider()
        else:
            self.limbs(-1)
            if self.b<0:self.head()
            self.body()
            self.limbs(1)
            if self.kind not in ('bird','seal'):
                for j in range(138):
                    sign=-1 if j%2 else 1
                    x=sign*(self.l-2)+(j%15-7)
                    y=self.r*.85
                    z=self.h+(j*17%15)-5
                    self.path(tone(self.coat,.72+(j%6)*.09),(x,y,z),(x-2,y,z-4),width=1.35)
            if self.b>=0:self.head()
        rect=self.pic.get_bounding_rect()
        scale=min(1,122*S/rect.width,92*S/rect.height)
        size=(round(rect.w*scale/S),round(rect.h*scale/S))
        result=pg.Surface((128,96),pg.SRCALPHA)
        offset=round((rect.centerx/S-96)*scale)
        left=max(2,min(126-size[0],64-size[0]//2+offset))
        result.blit(pg.transform.smoothscale(self.pic.subsurface(rect),size),(left,96-size[1]))
        return result


def bake(species):
    sheet=pg.Surface((128*24,96*5),pg.SRCALPHA)
    frames=[(key,0) for key in ('idle','graze','sleep','dead')]
    frames.extend(('walk',i) for i in range(8))
    frames.extend(('strike',i) for i in range(12))
    for row,direction in enumerate(BEARINGS):
        for col,(mode,phase) in enumerate(frames):
            sheet.blit(Rig(species,direction,mode,phase).render(),(128*col,96*row))
    pg.image.save(sheet,str(ATLAS/(species+'.png')))


if __name__=='__main__':
    ATLAS.mkdir(parents=True,exist_ok=True)
    for species in sys.argv[1:] or PLATES:
        bake(species)
