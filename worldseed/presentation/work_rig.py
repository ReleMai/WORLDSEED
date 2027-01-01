"""Eight planted keyframes per gesture, projected onto the clothed skeleton."""
from __future__ import annotations

from math import cos, hypot, radians, sin, sqrt, tau
from . import trade_rig
from .trade_motion import CYCLES as TRADE_CYCLES


class WorkRig:
    """Tool handle first, then wrists, then bend the elbows toward the grip."""
    def __init__(self, pose):
        self.action = pose.action
        self.phase = 4 if pose.phase < 0 else pose.phase % 8
        self.front = not pose.dx
        self.behind = pose.dy < 0 and pose.action in TRADE_CYCLES
        self.direction = -1 if pose.dx < 0 or (self.behind and self.front) else 1
        self.wave = sin(tau*self.phase/8)
        self.reach = cos(tau*self.phase/8)
        # The impact is brief. Leave time for the backswing and recovery.
        self.drive = (.24,.07,0.,.13,.58,1.,.94,.54)[self.phase]
        self.hands = {}
        self.grip, self.angle = self._tool()

    def point(self, forward, y):
        return round(48+self.direction*forward), round(y)

    def offset(self, loc, x, y):
        return round(loc[0]+self.direction*x), round(loc[1]+y)

    def handle(self, along, across=0):
        x, y = cos(self.angle), sin(self.angle)
        return self.offset(self.grip,x*along-y*across,y*along+x*across)

    def _tool(self):
        a, d, w = self.action, self.drive, self.wave
        if a == 'chop':
            return self.point(14+4*d,34+16*d), radians(-97+108*d)
        if a in ('mine','till'):
            return self.point(14+6*d,32+29*d), radians(-101+148*d)
        if a in ('build','craft'):
            low = 0 if a == 'build' else 14
            return self.point(14+6*d,31+low+21*d), radians(-85+95*d)
        if a == 'fish':
            return self.point(14+2*w,42+6*w), radians(-47+16*w)
        if a in ('spear','net'):
            return self.point(14+10*d,43+24*d), radians(25+26*d)
        return self.point(18,54), 0.

    def spine(self):
        """Forward lean, pelvis drop. Keep the thorax rigid through the stroke."""
        a, d, w, r = self.action, self.drive, self.wave, self.reach
        if a in TRADE_CYCLES:
            return trade_rig.spine(self)
        if a == 'chop':return -5+21*d,5+6*d
        if a in ('mine','till'):return -4+23*d,6+13*d
        if a == 'build':return 3+12*d,4+8*d
        if a in ('craft','cut'):return 8+10*d,16+7*d
        if a == 'handcraft':return 11+7*d,15+5*d
        if a == 'salvage':return 13+6*w,18+3*w
        if a == 'fish':return 4+6*w,6+2*w
        if a == 'swim':return 16+2*w,31+2*r
        if a in ('gather','plant','water','handfish','search'):
            return 14+7*d,20+8*d
        if a in ('spear','net'):return 4+15*d,7+13*d
        if a == 'rest':return 10+1.5*w,28+1.5*r
        if a == 'wait':return 2+2*w,2+r
        if a == 'read':return 7+2*w,5+r
        if a == 'talk':return 2+3*w,4+r
        if a in ('eat','drink'):return 5-5*d,5+r
        if a == 'cast':return 3+4*w,6+4*r
        return 9+5*w,12+5*r

    def wrist(self, side, neck, chin):
        a, d, w, r = self.action, self.drive, self.wave, self.reach
        if a in TRADE_CYCLES:
            return trade_rig.wrist(self, side, neck, chin)
        main = side < 0
        # At head-on angles the hands converge on the haft. Turn the near
        # shoulder slightly into each swing to keep both arms within reach.
        if a in ('chop','mine','till','fish','spear','net'):
            return self.handle(4 if main else -6)
        if a in ('build','craft'):
            return self.grip if main else self.point(18,56 if a=='build' else 70)
        if a == 'handcraft':
            # Brace the piece in the off hand. Pull the cord taut, then
            # reach around it for another turn as the body bends forward.
            return self.point(10+7*d-6*r,45+18*d) if main else self.point(20+2*r,61+4*d)
        if a == 'salvage':
            return self.point(11+10*w,62-3*r) if main else self.point(23,70)
        if a == 'cut':
            return self.point(15+6*d,54+16*d) if main else self.point(14,71)
        if a == 'swim':
            if self.front:
                return self.point(side*(22+8*r),73+side*w*9)
            return self.point(7+side*24*r,71+side*w*11)
        if a in ('plant','water','handfish','gather','search'):
            return self.point(12+side*7,68+16*(d if main else .45-.4*w))
        if a == 'cast':
            return self.point(side*(23+5*r),33+15*w)
        if a == 'read':
            return self.point((0 if self.front else 15)+side*9,45+3*w+side*r)
        if a in ('eat','drink'):
            if main:
                return self.offset(chin,10-6*d,20-21*d)
            return self.point(9,47+2*w)
        if a in ('wait','rest'):
            return self.offset(neck,side*(8 if self.front else 5)+5,18+w*3)
        if a == 'cook':
            return self.point(18+7*w,46+4*r) if main else self.point(7,56)
        if a == 'treat':
            return self.offset(neck,8+6*w,14+5*r) if main else self.offset(neck,5,17)
        if a == 'talk':
            return self.offset(neck,17+6*w,12+9*r) if main else self.offset(neck,-6,23+4*w)
        if a == 'carry':
            return self.point((0 if self.front else 14)+side*10,57+8*r)
        return self.point(11+side*6+4*r,54+w*side*10)

    def arm(self, side, shoulder, neck, chin):
        hand = self.wrist(side,neck,chin)
        self.hands[side] = hand
        dx,dy = hand[0]-shoulder[0], hand[1]-shoulder[1]
        length = max(1.,hypot(dx,dy))
        bend = min(13.,sqrt(max(0.,15**2-(length/2)**2)))
        # Fold elbows towards the floor, tracking the moving shoulder.
        sign = self.direction if not self.front else (-1 if dx < 0 else 1)
        if self.action == 'swim' and hand[1]<75:
            sign *= -1
        elbow = (round(shoulder[0]+dx*.5-sign*dy*bend/length),
                 round(shoulder[1]+dy*.5+sign*dx*bend/length))
        return elbow, hand
