"""Foreshortened wildlife. The side plates and these views share anatomy,
coat palettes and the same planted sole. Positive x is mirrored for left."""
from .animal_art import Plate, BONE, BRASS, BARK, CORAL, INK, ramp


class TurnedPlate(Plate):
    def paint(self):
        self.diagonal = bool(self.pose.dx)
        self.front = self.pose.dy > 0
        self.yaw = 1 if self.diagonal else 0
        self.sway = self.stride//4
        self.bob = abs(self.lift)//3
        if self.style=='bird':
            self.fowl()
        elif self.style=='crawler':
            self.spider()
        else:
            self.four_legs()
        return self.pg.transform.flip(self.art,True,False) if self.pose.dx<0 else self.art

    def plumage(self,x,y):
        p,s = self.p,self.spec
        if s in ('turkey','grouse'):
            for i in range(-4,5):
                tx=x+i*7
                ty=y-33+i*i
                self.limb((x,y+4),(tx,ty),(tx,ty),9,p[2])
                self.oval(p[4],tx,ty,4,4)
                self.oval(BARK,tx,ty+2,3,3)
        elif s=='chicken':
            for i in (-2,2,-1,1,0):
                tx=x+i*5
                ty=y-26+i*i*2
                self.shape((50,65,68),(x-3,y+9),(tx-7,ty+3),(tx-3,ty-4),
                           (tx+1,ty-5),(tx+5,ty),(x+5,y+8))
                self.line((113,152,140),(tx-3,ty),(tx,ty+2),(x,y+3),w=2)
        else:
            self.shape(p[2],(x-12,y),(x-7,y-14),(x,y-9),(x+7,y-14),(x+12,y))
            self.line(p[5],(x-7,y-11),(x,y-3),(x+6,y-11))

    def bird_head(self,x,y):
        s,p=self.spec,self.p
        tall=s=='great_blue_heron'
        face = ramp((30,94,80)) if s=='mallard' else ramp((165,60,48)) if s=='turkey' else p
        neck = (64+9*self.yaw,self.body_y)
        self.limb(neck, (x-7*self.yaw,(y+neck[1])//2),(x,y),10 if tall else 14,face[3])
        self.line(face[4],(neck[0]-3,neck[1]),(x-8*self.yaw,(y+neck[1])//2),(x-3,y),w=2)
        if s=='mallard':
            self.line(BONE,(x-10,y+9),(x,y+13),(x+5,y+10),w=3)
        self.volume(face,x,y,11,10)
        if s in ('turkey','chicken'):
            for i in range(-1,2):
                self.oval(CORAL,x+4*i,y-9,3,6-abs(i)*2,INK)
            if self.front:
                self.oval(CORAL,x-1,y+10,4,5,INK)
        elif tall:
            self.shape(INK,(x+8,y-6),(x-8,y-7),(x-14,y+1),(x-5,y-4))
        if self.front or self.diagonal:
            length = 28 if tall else 16 if s=='mallard' else 9
            reach=length*self.yaw
            tip=x+reach,y+(min(length,13) if self.front and not self.yaw else 4 if self.front else -4)
            base=x+6*self.yaw
            self.shape(BRASS,(base-4,y+3),(base+4,y),tip,(base+4,y+6))
            self.line(BARK,(base,y+4),tip)
            self.eye(x-5+4*self.yaw,y-1)
            if not self.diagonal:
                self.eye(x+5,y-1)
        else:
            self.tuft(x-5,y-3,face[2],2)

    def fowl(self):
        p=self.p
        tall=self.spec=='great_blue_heron'
        x=64+self.sway
        self.body_y=y=76 if self.low else (42 if tall else 62)-self.bob
        hy=(79 if self.feed or self.low else 14+self.bob if tall else
            y-(26 if self.spec in ('chicken','turkey','grouse') else 17))
        hx=x+18*self.yaw+self.sway
        if not self.low:
            for side in (-1,1):
                foot=64+side*8+self.stride*side*self.yaw
                bottom=94-max(0,self.lift*side)-max(0,self.stride*side//2)
                # Keep the support leg planted while the other sweeps forward.
                if self.lift*side<0 or not self.lift and side*self.stride<0:
                    bottom=94
                foot_color=(93,84,57) if tall else (228,158,64)
                self.limb((x+side*8,y),(foot-3*self.yaw,(y+bottom)//2),(foot,bottom-3),3,foot_color)
                for i in (-1,0,1):
                    self.line(foot_color,(foot,bottom-3),(foot+4*i+3*self.yaw,bottom+1),w=2)
        if self.front:
            self.plumage(x-20*self.yaw,y-3)
        else:
            self.bird_head(hx,hy)
        w=19+7*self.yaw
        self.volume(p,x,y,w,17)
        for side in (-1,1):
            wx=x+side*(w-3)
            self.volume(p,wx,y-2,8+self.yaw*5,14)
            for i in range(3):
                self.line(p[2],(wx-5,y-4+i*5),(wx,y-1+i*5),(wx+4,y-5+i*5))
            if self.spec=='mallard':
                self.line((65,88,128),(wx-5,y+6),(wx+5,y+6),w=4)
        self.tuft(x-9,y,p[4],4)
        if self.front:
            self.bird_head(hx,hy)
        else:
            self.plumage(x-14*self.yaw,y+7)

    def ears(self,x,y):
        p,s,kind=self.p,self.spec,self.style
        if kind=='hart' and s!='pronghorn':
            self.antlers(x,y)
        if kind in ('caprine','cattle') or s=='pronghorn':
            for sign in (-1,1):
                self.shape(BONE,(x+sign*6,y-6),(x+sign*15,y-15),(x+sign*17,y-23),
                           (x+sign*20,y-15),(x+sign*10,y-5))
        for side in (-1,1):
            ex=x+10*side
            if kind=='hare':
                tip=x+side*17-11*self.yaw+self.sway
                top=y-(22 if self.low or self.feed else 41)
                self.shape(p[3],(ex-5,y),(tip-4,top+9),(tip,top),(tip+5,top+3),
                           (tip+6,top+11),(ex+4,y))
                self.line((185,119,106) if self.front else p[2],(tip+1,top+7),(ex,y-9),w=4)
                self.oval(p[1],tip,top+4,3,3)
            elif kind in ('ursine','mustelid'):
                self.oval(p[2],ex,y-10,6,6,INK)
                self.oval(p[4],ex,y-10,3,3)
            elif kind!='seal':
                tip=ex+side*(5 if kind=='hound' else 13)
                top=y-(21 if kind=='hound' else 16 if kind=='swine' else 12)
                self.shape(p[2],(ex-side*8,y-5),(tip,top),(ex+side*7,y-2))
                self.line(p[4],(ex,y-7),(tip,top+3),w=2)
                if s=='lynx':
                    self.line(INK,(tip,top),(tip+2*side,top-5),w=2)

    def head(self,x,y,base):
        s,p,kind=self.spec,self.p,self.style
        face=ramp((81,60,53)) if kind=='fleece' else p
        neck_color=BARK if s=='elk' else p[3]
        mid=((base[0]+x)//2,(base[1]+y)//2)
        self.limb(base,mid,(x,y),21,neck_color)
        self.line(p[4],(base[0]-5,base[1]),(x-6,y-1),w=2)
        self.ears(x,y)
        self.volume(face,x,y,16,14)
        if kind in ('caprine','fleece'):
            self.oval(p[4],x,y-10,11,6)
            self.tuft(x-8,y-14,p[3])
        if not self.front and not self.diagonal:
            self.tuft(x-10,y-6,p[2],4)
            self.tuft(x-6,y,p[4],3)
            return
        center=x+self.yaw*(7 if self.front else 12)
        for side in (-1,1):
            if side>0 and self.diagonal and not self.front:
                continue
            eye_x=center+side*(6 if self.diagonal else 8)
            if s in ('raccoon','badger','pronghorn'):
                self.line(BONE,(center+side*2,y-7),(eye_x,y-8),(eye_x+side*4,y-6),w=4)
                self.line(INK,(center+side*2,y-2),(eye_x+side*4,y-3),w=6)
            if s=='cow':
                self.oval((57,40,38),eye_x,y-3,6,7)
            self.eye(eye_x,y-3)
        if kind in ('swine','cattle'):
            self.oval((199,114,103) if s in ('cow','pig') else p[4],center,y+8,11,7,INK)
            for side in (-1,1):
                self.oval(p[1],center+side*5,y+8,2,3)
                if s in ('boar','marsh_boar'):
                    self.shape(BONE,(center+side*7,y+11),(center+side*12,y+1),(center+side*12,y+12))
        else:
            if kind=='caprine':
                self.shape(p[2],(center-5,y+7),(center,y+21),(center+5,y+8))
            self.oval(face[5],center,y+7,9,6,face[1])
            self.oval(INK,center+2*self.yaw,y+4,4,3)
            self.line(face[1],(center+2*self.yaw,y+6),(center,y+9),(center-4,y+9))
            if s in ('red_fox','wolf','ash_hound','lynx','cave_stalker'):
                self.line(p[5],(center-9,y+4),(center-15,y+2),(center-11,y+7),w=3)

    def rump(self,x,y):
        s,p=self.spec,self.p
        if self.style in ('hound','mustelid','seal') and s not in ('lynx','badger'):
            w=4 if s=='muskrat' else 14 if s in ('wolf','red_fox','raccoon') else 9
            tx=x-(19 if self.diagonal else 12)+self.stride//2
            ty=min(y+14,87)
            mid=(x-12*self.yaw+self.stride//3,ty)
            if s=='beaver':
                self.oval((73,48,35),x-12*self.yaw,ty,15,6,INK)
                for i in range(-2,3):
                    self.line(p[2],(x-12*self.yaw+i*4,ty-4),(x-12*self.yaw+i*4-2,ty+4))
                return
            if s=='harbor_seal':
                for side in (-1,1):
                    self.shape(p[2],(x,y),(x-6*self.yaw,y+13),(tx+side*6,ty-9+side*6))
                return
            self.limb((x,y),mid,(tx,ty-5),w,p[3])
            self.oval(BONE if s=='red_fox' else p[3],tx,ty-5,w//2,w//2,INK)
            if s=='raccoon':
                for i in range(1,4):
                    cx=x+(tx-x)*i//4
                    self.line(p[1],(cx-2,ty-10),(cx+2,ty+3),w=3)
        elif s=='cow':
            end=x+self.stride+5,min(85,y+24)
            self.line(p[1],(x,y),end,w=4)
            self.oval(BARK,*end,4,7)
        elif s=='pig':
            self.d.circle(self.art,p[2],(x,y),6,3)
            self.line(p[1],(x-6,y-4),(x+1,y),w=2)
        else:
            self.oval(BONE if self.style=='hare' else p[4],x,y,6,7,INK)

    def four_legs(self):
        kind,p=self.style,self.p
        short=kind in ('mustelid','hare','seal')
        x=64+self.sway
        y=(74 if self.low else 72 if short else 46 if kind=='hart' else
           52 if kind in ('caprine','cattle') else 60)-self.bob
        w=(21 if kind in ('hart','hound','hare') else 25)+(10 if self.diagonal else 0)
        h=17 if short else 21
        if kind=='seal':
            for side in (-1,1):
                flipper=x+side*(w+7)+self.stride
                self.shape(p[2],(x+side*10,y),(flipper,y+15+self.lift*side//2),
                           (flipper-10*side,95),(x+side*9,y+8))
        else:
            for axis in (-1,1):
                for side in (-1,1):
                    base=x+side*(13 if axis>0 else 17)+axis*self.yaw*(17 if self.front else -17)
                    swing=side*axis
                    stride=self.stride*swing
                    toe=base+side*2+stride*self.yaw
                    support=(self.lift*side<=0 if self.lift else self.stride*side<=0)
                    ground=93 if axis>0 and support else 87-max(0,self.lift*swing)-stride//3
                    mid=(base-side*3+stride//2,(ground+y)//2)
                    width=6 if kind=='hart' else 10 if kind=='ursine' else 8
                    self.limb((base,y+4),mid,(toe,ground-3),width,p[3 if axis>0 else 2])
                    self.oval(p[2],toe,ground-1,width//2+2,3,INK)
                    self.line(p[4],(toe-3,ground-2),(toe+1,ground-2))
        hx=x+(27 if self.diagonal else 0)
        hy=78 if self.low or self.feed else (29 if kind=='hart' else
             y-16 if kind in ('cattle','caprine') else y-13 if short else y-5)
        if not self.front:
            hy -= 0 if kind=='hart' else 8 if kind in ('caprine','cattle') else 11
        joint=x+16*self.yaw,y+1
        rump=x-(w-5)*self.yaw,y+(4 if self.front else -2)
        if self.front:
            self.rump(*rump)
        else:
            self.head(hx,hy,joint)
        self.coat(x,y,w,h)
        if self.front:
            self.head(hx,hy,joint)
        else:
            self.rump(*rump)

    def spider(self):
        p=self.p
        y=75 if self.low else 60-self.bob
        for side in (-1,1):
            for i in range(4):
                base=64+side*(20+i*7)
                leg=side*(1 if i%2 else -1)
                self.limb((64,y),(base,y-15+i*4+leg*self.lift),(base+leg*self.stride,95-i*5),5,p[3])
        for k in range(3):
            i=k if self.front else 2-k
            x=64+self.sway+(i-1)*self.yaw*18
            ty=y+(k-1)*11
            self.volume(p,x,ty,23-i*3,18-i)
            self.tuft(x-11,ty-9,p[4],5)
            if i==2:
                for j in range(3):
                    self.eye(x-8+8*j,ty-2)
                for side in (-1,1):
                    self.shape(BONE,(x+6*side,ty+7),(x+9*side,ty+19),(x+12*side,ty+5))
