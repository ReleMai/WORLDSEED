"""Articulated pixel figures. One unit of art is 1/60 of a world tile.

Build near/far limbs, clothing and gear around the same projected joints.
Feet plant on the baseline. Changes in hip height are absorbed by knees,
never by bouncing the completed sprite or its shadow.
"""
from __future__ import annotations

from functools import lru_cache
from math import sin, cos, tau, hypot, sqrt

from .character_attire import INK, BRASS, HIDE, WOOL, FABRIC, ramp, mix, held_art
from .character_head import head_surface


def _mid(a, b, amount=.5):
    return tuple(round(x+(y-x)*amount) for x, y in zip(a, b))


class Figure:
    def __init__(self, pg, look):
        self.pg = pg
        self.image = pg.Surface((96, 96), pg.SRCALPHA)
        self.d = pg.draw
        self.look = look
        self.pose = pose = look.pose
        self.gear = dict(look.gear)
        self.female = look.sex == 'female'
        magnitude = hypot(pose.dx, pose.dy) or 1.
        self.x, self.y = pose.dx/magnitude, pose.dy/magnitude
        self.moving = pose.phase >= 0
        self.wave = sin(tau*pose.phase/8) if self.moving else 0.
        self.swing = cos(tau*pose.phase/8) if self.moving else 0.
        self.sprint = pose.action == 'sprint'
        self.prone = pose.action in ('sleep','dead')
        if self.prone:
            self.wave = .74 if pose.action=='dead' else .38
        self.foreground_gear = None
        self.low = pose.action in ('stalk', 'crouch', 'downed')
        self.body = self.gear.get('body')
        self.coat = self.body in ('core:sailcloth_travel_coat','core:pasture_winter_coat','core:layered_paper_coat')
        self.cloth = ramp(look.tunic)
        self.jacket = ramp(FABRIC.get(self.body, look.tunic))
        self.skin = ramp(look.skin)
        self.sides = (1, -1) if self.x > 0 else (-1, 1)
        self.hip, self.neck, self.chin = self.spine()

    def point(self, lat, forward, height):
        # Oblique projection with depth compression. Higher y is camera-near.
        return (round(48 + self.y*lat + self.x*forward),
                round(93 - height + .25*(self.y*forward-self.x*lat)))

    def poly(self, color, *points, border=None):
        self.d.polygon(self.image, color, points)
        if border:
            self.d.polygon(self.image, border, points, 1)

    def line(self, color, *points, w=1):
        self.d.lines(self.image, color, False, points, w)

    def dot(self, color, xy, radius=1):
        self.d.circle(self.image, color, xy, radius)

    def bone(self, a, b, u, v, colors):
        """A tapered segment with a recessed far plane and rim light."""
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = max(1., hypot(dx, dy))
        def edge(center, r):
            return (center[0]+round(dy*r/length), center[1]-round(dx*r/length))
        self.poly(colors[2], edge(a,-u), edge(a,u), edge(b,v), edge(b,-v), border=INK)
        self.poly(colors[3], edge(a,1-u), edge(a,u*.4), edge(b,v*.25), edge(b,1-v))
        self.line(colors[4], edge(_mid(a,b,.12),2-u), edge(_mid(a,b,.62),2-v))

    def spine(self):
        action = self.pose.action
        bend, drop = {'crouch':(11,19), 'stalk':(8,10), 'guard':(5,5), 'sprint':(10,4),
                      'work':(10,8), 'aim':(4,3), 'strike':(14,9), 'downed':(16,27)}.get(action, (0, 0))
        if action=='work' and self.moving:
            bend += self.wave*5
            drop += round(self.wave*5)
        elif self.moving:
            drop += round(abs(self.wave)*(4 if self.sprint else 2))
        self.hip_z = 43 - drop
        self.balance = -bend*.42
        hip = self.point(0, self.balance, self.hip_z)
        chest_height = self.hip_z + sqrt(27**2-bend**2)
        neck = self.point(0, self.balance+bend, chest_height)
        chin = self.point(0, self.balance+bend*1.32, chest_height+1)
        return hip, neck, chin

    def leg(self, side):
        action = self.pose.action
        width = 6 if self.female else 7
        pace = 16 if self.sprint else 8 if self.low else 12
        swing = self.swing*side
        lift = max(0, swing)*(12 if self.sprint else 6) if self.moving else 0
        out = 13 if action=='downed' else 9 if action in ('guard', 'crouch', 'strike') else 7
        advance = side*(self.wave*pace if self.moving else (7 if self.low or action in ('guard','strike') else 2))
        if self.prone:
            out = 10 if side < 0 else 6
            lift = 7 if side < 0 else 0
            advance = -side*10
        if action == 'work':
            lift, advance = 0, side*8
        if action == 'downed':
            advance = -11 if side < 0 else 15
            lift = 0
        toe = self.point(side*out, advance, lift)
        ankle = self.point(side*out, advance, lift+6)
        hip = self.point(side*width, self.balance, self.hip_z)
        # Two equal links, knee out in the facing direction.
        dx, dz = advance-self.balance, self.hip_z-lift-6
        reach = max(1, hypot(dx,dz))
        bend = sqrt(max(0,19**2 - (reach/2)**2))
        knee = self.point(side*(out+int(self.low)*2), (self.balance+advance)/2 + dz*bend/reach,
                          (self.hip_z+lift+6)/2+dx*bend/reach)
        if action == 'downed' and side < 0:
            knee = self.point(side*out, 5, 3)
        legwear = self.gear.get('legs')
        p = ramp(FABRIC.get(legwear, (78, 77, 86)))
        b = ramp((106, 57, 38)) if legwear != 'core:reinforced_gaiters' else p
        self.bone(hip, knee, 6, 5, p)
        self.dot(INK, knee, 5)
        self.dot(p[3], knee, 4)
        x,y = knee
        self.line(p[4], (x-3,y), (x,y-2), (x+2,y-2))
        self.line(p[1], (x-2,y+2), (x+2,y+1))
        boot = _mid(knee, ankle, .25)
        self.bone(knee, ankle, 4, 3, p)
        if legwear:
            self.line(p[1], (x-3,y-4), (x+3,y-4), w=2)
            self.dot(BRASS,(x+1,y-4))
        self.bone(boot, ankle, 5, 3, b)
        x,y=boot
        self.line(WOOL if legwear=='core:layered_winter_trousers' else b[4],
                  (x-4,y), (x,y+1), (x+4,y))
        for part in (.25,.55):
            x,y = _mid(boot, ankle, part)
            self.line(b[1], (x-3,y), (x+3,y+1))
            self.dot(BRASS, (x+2,y))
        x,y=ankle
        tip = round(self.x*5)+side*2
        floor = min(95, toe[1])
        self.poly(b[2], (x-3,y-1), (x+3,y-1), (x+4+max(tip,0),floor-3),
                  (x+4+max(tip,0),floor), (x-4+min(tip,0),floor),
                  (x-4+min(tip,0),floor-3), border=INK)
        self.line(b[4], (x-2+tip,floor-3), (x+tip,floor-4), (x+2+tip,floor-3))
        self.line(b[1], (x-3+min(tip,0),floor-1), (x+3+max(tip,0),floor-1))

    def jacket_layer(self):
        p = self.jacket
        w = (11 if self.female else 13) - round(4*abs(self.x))
        waist = (7 if self.female else 10) - round(2*abs(self.x))
        hem = 14 if self.coat else 8 if self.female else 6
        def at(dx, dy):
            x,y = _mid(self.neck, self.hip, min(1, dy/27))
            return x+dx, self.neck[1]+dy
        def panel(color, *points, border=None):
            self.poly(color, *(at(*pt) for pt in points), border=border)
        def seam(color, *points):
            self.line(color, *(at(*pt) for pt in points))
        panel(p[2], (-4,0), (4,0), (w,4), (w,11), (waist,20), (waist+3,27+hem),
              (0,28+hem), (-waist-3,27+hem), (-waist,20), (-w,12), (-w,4), border=INK)
        panel(p[3], (-4,1), (4,1), (w-3,5), (w-4,12), (1,19), (-waist+2,21), (-w+1,10))
        seam(p[4], (-w+1,6), (-5,2), (2,2))
        seam(p[4], (-w+2,8), (-4,13), (w-4,13))
        seam(p[1], (w-1,14), (2,18), (-3,18))
        seam(p[2], (-w+2,12), (-1,17))
        for i in range(-waist+2, waist, 5):
            panel(p[3], (i,24), (i+2,26), (i+3,25+hem), (i,26+hem))
            seam(p[1], (i,26), (i-1,26+hem))
        seam(BRASS if self.coat else p[4],(-waist-2,25+hem),(0,26+hem),(waist+2,25+hem))
        if self.body in ('core:iron_lamellar_vest','core:hardened_leather_cuirass','core:quilted_jerkin'):
            for y in (10,14,18):
                seam(p[1],(-waist,y), (0,y+2), (waist,y))
                seam(p[4],(-waist,y-1), (0,y+1), (waist,y-1))
                for x in range(-waist+2, waist, 5):
                    self.dot(BRASS, at(x,y))
        front = round(self.x*(w-2))
        if self.y >= 0:
            panel(self.skin[2], (front-4,0), (front+4,0), (front,8))
            for side in (-1,1):
                collar = WOOL if self.body == 'core:pasture_winter_coat' else p[4]
                panel(collar, (front+4*side,0), (front+7*side,4),
                      (front+4*side,10), (front,8), border=p[1])
            seam(p[1], (front,8), (front,20))
            for dy in (10,13,16):
                self.dot(BRASS, at(front,dy))
        else:
            panel(p[1], (-5,1), (5,1), (w-1,6), (0,9), (-w+1,6))
            seam(p[4], (-w+1,6), (0,8), (w-1,6))
        # Diagonal strap at the rear and utility pouch on the belt.
        if self.y < 0 or self.coat:
            seam(INK, (-w+3,3), (waist,22))
            seam(HIDE, (-w+2,4), (waist-1,22))
            seam(HIDE, (-w+1,5), (waist-2,22))
            seam(INK, (-w,6), (waist-3,22))
        panel(HIDE, (-waist,21), (waist,20), (waist+1,24), (-waist-1,25), border=INK)
        if self.y >= 0:
            panel(BRASS,(front-2,21),(front+2,21),(front+2,24),(front-2,24))
            seam(INK,(front-1,22),(front+1,22))
        pouch = (waist-2)*(1 if self.y>=0 else -1)
        panel(HIDE,(pouch-3,22),(pouch+3,22),(pouch+3,28),(pouch-2,29),border=INK)
        seam(INK,(pouch-2,24),(pouch+2,24))
        self.dot(BRASS,at(pouch,25))

    def bow(self, hand, held):
        x,y=hand
        if not self.x:
            # Looking along the shaft. The profile must not imply a sideways shot.
            up = 6*self.y
            self.line(INK,(x-6,y-17),(x,y),(x+6,y+17),w=4)
            self.line(HIDE,(x-6,y-17),(x,y),(x+6,y+17),w=2)
            self.line(WOOL,(x-6,y-17),(x-4,y-up),(x+6,y+17))
            self.dot(BRASS,(x,y+up),3)
            self.dot(INK,(x,y+up),2)
            return
        direction = 1 if self.x>0 else -1
        h = 17 if held=='core:short_bow' else 21
        stain = HIDE if held=='core:short_bow' else (178,91,44) if 'reflex' in held else (181,142,77)
        tips = (x-8*direction,y-h), (x-8*direction,y+h)
        curve = (tips[0], (x-2*direction,y-12), (x+2*direction,y-5),
                 (x+2*direction,y+5), (x-2*direction,y+12), tips[1])
        self.line(INK,*curve,w=4)
        self.line(stain,*curve,w=2)
        self.line(BRASS,(x+2*direction,y-5),(x+2*direction,y+5),w=2)
        aiming = self.pose.action in ('aim','strike')
        draw = 22 if aiming else 8
        self.line(WOOL,tips[0],(x-draw*direction,y),tips[1])
        if aiming:
            tip = x+13*direction
            self.line(INK,(x-draw*direction,y-2),(tip,y-2),w=3)
            self.line(BRASS,(x-draw*direction,y-2),(tip,y-2))
            self.poly((186,201,213),(tip,y-2),(tip-5*direction,y-5),(tip-5*direction,y+1))

    def sword(self, hand, held):
        x,y=hand
        side = -1 if self.x<=0 else 1
        swing = self.pose.action=='strike'
        forward = side*(25 if swing else 18 if self.y<0 else 10)
        tip = (min(94,max(1,x+forward)),y-(10 if swing else 26))
        blade = ramp({'core:steel_sword':(166,197,211),'core:iron_sword':(133,148,162)}.get(
            held,(160,153,129)))
        guard = _mid(hand,tip,.21)
        self.bone(guard,tip,3,0,blade)
        self.line(blade[5],guard,tip)
        self.line(INK,(guard[0]-5,guard[1]-side*3),(guard[0]+5,guard[1]+side*3),w=4)
        self.line(BRASS,(guard[0]-5,guard[1]-side*3),(guard[0]+5,guard[1]+side*3),w=2)
        self.line(HIDE,(x-side*2,y+3),guard,w=3)
        self.dot(BRASS,(x-side*2,y+4),2)

    def arm(self, side):
        p = self.cloth
        action = self.pose.action
        width = 12 if self.female else 15
        motion = -side*self.wave*(15 if self.sprint else 10)
        elbow_fwd = motion*.64 - (5 if self.sprint else 4)
        reach = motion*.77 + (7 if self.sprint or self.low else 2)
        height = (24 if self.sprint else 18 if self.low else 13) + motion*.44
        if action in ('guard','aim','strike','work'):
            reach, elbow_fwd = (21 if action != 'guard' else 13), 7
            height = {'guard':24, 'aim':27, 'strike':28, 'work':15}[action]
            if action=='aim':
                reach, elbow_fwd, height = (24,14,33) if side < 0 else (4,-7,34)
            elif action=='work':
                height += (1-self.wave)*8
                reach -= (1-self.wave)*3
                elbow_fwd = 3
        elif action == 'downed':
            reach, elbow_fwd, height = 19, 10, -8
        elif self.prone:
            reach, elbow_fwd, height = (-14,-8,20) if side<0 else (20,17,31)
        sx,sy = self.neck
        shoulder=(sx+round(self.y*side*width), sy+6-round(self.x*side*3))
        elbow=self.point(side*(width+2), elbow_fwd, self.hip_z+(16 if action=='aim' else 9))
        spread = (7 if action=='aim' else 20 if self.prone and side<0 else
                  width+3 if not self.prone else 1)
        hand=self.point(side*spread, reach, max(3, self.hip_z+height-19))
        slot = 'hand' if side < 0 else 'offhand'
        held = self.gear.get(slot)
        gauntlet = self.gear.get('hands')
        self.bone(shoulder, elbow, 5, 4, p)
        self.dot(p[1], shoulder, 5)
        self.dot(p[3], shoulder, 4)
        x,y=shoulder
        self.line(p[4],(x-3,y),(x-1,y-3),(x+2,y-3))
        if self.body in ('core:iron_lamellar_vest','core:hardened_leather_cuirass'):
            self.poly(self.jacket[2], (x-5,y+2),(x-4,y-4),(x+3,y-5),(x+6,y+1),(x,y+4),border=INK)
            self.line(self.jacket[5],(x-4,y),(x-3,y-3),(x+1,y-3))
            self.dot(BRASS,(x,y+2))
        self.bone(elbow,hand,4,3,self.skin)
        x,y=elbow
        self.line(INK,(x-4,y),(x+4,y))
        self.line(p[4],(x-3,y-1),(x+3,y-1))
        glove = ramp(FABRIC.get(gauntlet,HIDE))
        if gauntlet:
            self.bone(_mid(elbow,hand,.15),_mid(elbow,hand,.86),4,3,glove)
            for pos in (.25,.65):
                self.dot(BRASS,_mid(elbow,hand,pos))
        if held:
            bow = held.endswith('_bow')
            sword = held.endswith('_sword')
            image=None if bow or sword else held_art(self.pg,held,slot=='offhand')
            if bow:
                self.foreground_gear = (hand, held)
            elif sword:
                self.sword(hand,held)
            if image is not None:
                if slot=='offhand':
                    box=image.get_rect(center=_mid(elbow,hand,.52))
                else:
                    angle = 42 if action in ('strike','aim') or self.y<0 else 15
                    if self.x:
                        image=self.pg.transform.rotate(image,-angle*self.x)
                    x,y = hand
                    box=image.get_rect(midbottom=(x+round(self.x*angle/5)-2, y+5))
                self.image.blit(image,box)
                if slot=='offhand':
                    return
        hand_colors = (glove if gauntlet and not gauntlet.endswith('bracers') else self.skin)
        self.dot(INK,hand,4)
        self.dot(hand_colors[2],hand,3)
        self.dot(hand_colors[4],(hand[0]-1,hand[1]-1),2)
        self.line(hand_colors[1],(hand[0],hand[1]+1),(hand[0]+2,hand[1]+1))

    def draw(self):
        far, near = self.sides
        self.leg(far)
        self.leg(near)
        if self.x:
            self.arm(far)
        self.bone((self.chin[0],self.chin[1]-5),
                  (self.neck[0],self.neck[1]+4),5,4,self.skin)
        self.jacket_layer()
        if not self.x:
            self.arm(far)
        self.arm(near)
        if self.foreground_gear:
            self.bow(*self.foreground_gear)
        head = head_surface(self.pg, self.look)
        self.image.blit(head, (self.chin[0]-32, self.chin[1]-24))
        if self.prone:
            # The torso rests on the ground and limbs settle along the baseline.
            self.image = self.pg.transform.rotate(self.image, 90 if self.x <= 0 else -90)
        floor = self.image.get_bounding_rect().bottom
        if 0 < floor < 96:
            self.image.scroll(dy=96-floor)
            self.image.fill((0,0,0,0), (0,0,96,96-floor))
        return self.image


@lru_cache(maxsize=192)
def articulated(pg, look):
    return Figure(pg, look).draw()
