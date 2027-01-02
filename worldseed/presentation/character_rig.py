"""Articulated pixel figures. One unit of art is 1/60 of a world tile.

Build near/far limbs, clothing and gear around the same projected joints.
Feet plant on the baseline. Changes in hip height are absorbed by knees,
never by bouncing the completed sprite or its shadow.
"""
from __future__ import annotations

from functools import lru_cache
from math import sin, cos, tau, hypot, sqrt

from .character_attire import INK, BRASS, HIDE, WOOL, FABRIC, MAIL, ramp
from .character_weapons import grip, wrist, wield, TWO_HAND_GRIPS, BOWS, SLINGS
from .character_shields import wear_shield, shield_hand
from .character_tailoring import LINEN, BINDING, CREAM, mid, leg_layer, undershirt, sleeve, fingers, tunic_color
from .player_sprites import starter_style
from .character_head import head_surface
from .work_motion import CYCLES
from .work_rig import WorkRig
from .human_actions import ARMED, CYCLES as HUMAN_CYCLES
from .human_rig import CombatRig, HumanRig
from .work_art import finish_work
from .field_gear import swatch
from .material_finishes import color
from .garment_patterns import CHESTS, breast
from .fall_motion import FallRig, SECONDS as FALLS


class Figure:
    def __init__(self, pg, look):
        self.pg = pg
        self.image = pg.Surface((96, 96), pg.SRCALPHA)
        self.d = pg.draw
        self.look = look
        self.pose = pose = look.pose
        self.gear = dict(look.gear)
        if pose.action == 'sheathe':
            if pose.phase == 7:
                self.gear.pop('hand', None)
            elif pose.implement:
                self.gear.setdefault('hand', pose.implement)
        self.duel = pose.action.startswith("duel_")
        weapon = self.gear.get('hand', '').removeprefix('core:')
        melee = pose.action == 'strike' and weapon not in BOWS and weapon not in SLINGS
        self.armed = CombatRig(pose) if self.duel or melee or pose.action in ARMED else None
        self.work = (None if self.armed else HumanRig(pose) if pose.action in HUMAN_CYCLES else
                     WorkRig(pose) if pose.action in CYCLES else None)
        if self.work is not None:
            # Set weapons aside on this presentation copy only.
            self.gear.pop('hand', None)
            self.gear.pop('offhand', None)
        self.female = look.sex == 'female'
        magnitude = hypot(pose.dx, pose.dy) or 1.
        self.x, self.y = pose.dx/magnitude, pose.dy/magnitude
        # The near shield conceals the sword hand during an exchange.
        self.shield_front = self.armed and self.y - .6*self.x > .5 and self.gear.get('offhand')
        self.fall = FallRig(pose) if pose.action in FALLS else None
        self.moving = pose.phase >= 0 and not self.armed and not self.fall
        self.wave = sin(tau*pose.phase/8) if self.moving else 0.
        self.swing = cos(tau*pose.phase/8) if self.moving else 0.
        self.sprint = pose.action == 'sprint'
        self.prone = pose.action in ('sleep','dead') or bool(self.fall and self.fall.roll >= 75)
        if self.prone:
            self.wave = .74 if pose.action in ('dead', 'die') else .38
        self.grips = {}
        self.elbows = {}
        self.shins = {}
        self.low = pose.action in ('stalk', 'crouch', 'downed') or bool(self.fall and self.fall.kneel > .5)
        self.body = self.gear.get('body')
        self.shirt = self.gear.get('shirt')
        self.style = starter_style(look)
        self.binding = (BINDING.get(self.style) if self.shirt == 'core:linen_shirt'
                        and not self.body and not look.uniform else None)
        self.coat = self.body in ('core:sailcloth_travel_coat','core:pasture_winter_coat','core:layered_paper_coat',
                                  'core:gaoler_coat','core:trail_mantle','core:alder_robe')
        dye = tunic_color(self)
        self.cloth = ramp(dye if self.shirt else LINEN)
        if look.uniform:
            self.cloth = ramp(look.uniform.facing)
        self.sleeve = CREAM if self.binding and self.style == 'hearth' else self.cloth
        material = look.material('body')
        base = FABRIC[self.body] if self.body in CHESTS else swatch(pg,self.body,FABRIC.get(self.body, dye))
        self.service = look.uniform and look.uniform.cut in ("tapster","doctor","nurse")
        self.jacket = ramp(look.uniform.body if self.service else color(material, base))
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
        self.line(colors[4], edge(mid(a,b,.12),2-u), edge(mid(a,b,.62),2-v))

    def spine(self):
        action = self.pose.action
        bend, drop = {'crouch':(11,19), 'stalk':(8,10), 'guard':(5,5), 'sprint':(10,4),
                      'aim':(4,3), 'strike':(14,9), 'downed':(16,27)}.get(action, (0, 0))
        self.sway = 0
        if self.fall:
            bend, drop = self.fall.bend, 27 * self.fall.kneel
        elif self.armed:
            bend, drop, self.balance = self.armed.spine()
            if self.armed.dodge:
                self.sway = -10*self.armed.drive
        elif self.work:
            bend, drop = self.work.spine()
        elif action == 'limp':
            bend, drop = 8 + 3*self.wave, 5 + 7*max(0, self.swing)
        elif self.moving:
            drop += round(abs(self.wave)*(4 if self.sprint else 2))
        if self.pose.seated or action=="sit":
            drop,bend = 18, min(6,bend)
        self.hip_z = 43 - drop
        if not self.armed:
            self.balance = -bend*.42
        hip = self.point(self.sway, self.balance, self.hip_z)
        chest_height = self.hip_z + sqrt(27**2-bend**2)
        neck = self.point(self.sway, self.balance+bend, chest_height)
        chin = self.point(self.sway, self.balance+bend*1.32, chest_height+1)
        return hip, neck, chin

    def leg(self, side):
        action = self.pose.action
        width = 6 if self.female else 7
        pace = 16 if self.sprint else 8 if self.low else 12
        swing = self.swing*side
        lift = max(0, swing)*(12 if self.sprint else 6) if self.moving else 0
        out = 13 if action=='downed' else 9 if action in ('guard', 'crouch', 'strike') else 7
        advance = side*(self.wave*pace if self.moving else (7 if self.low or action in ('guard','strike') else 2))
        if action == 'limp':
            advance *= .65
            if side < 0:
                lift *= .3
        if self.prone:
            out = 10 if side < 0 else 6
            lift = 7 if side < 0 else 0
            advance = -side*10
        if self.armed:
            out, advance = 9, side*11
            if side > 0 and action == 'duel_kick':
                advance += round(self.armed.drive*24)
                lift = round(self.armed.load*16 + self.armed.drive*29)
        if self.work:
            lift, advance = 0, side*8
            if action == 'crawl':
                advance = -16 - side*7*self.work.reach
        if self.fall:
            out, advance, lift = self.fall.leg(side)
        if action == 'downed':
            advance = -11 if side < 0 else 15
            lift = 0
        if self.pose.seated or action=="sit":
            advance, lift, out = 15 + side*2, 0, 8
        toe = self.point(side*out, advance, lift)
        ankle = self.point(side*out, advance, lift+6)
        hip = self.point(self.sway + side*width, self.balance, self.hip_z)
        # Two equal links, knee out in the facing direction.
        dx, dz = advance-self.balance, self.hip_z-lift-6
        reach = max(1, hypot(dx,dz))
        bend = sqrt(max(0,19**2 - (reach/2)**2))
        knee = self.point(side*(out+int(self.low)*2), (self.balance+advance)/2 + dz*bend/reach,
                          (self.hip_z+lift+6)/2+dx*bend/reach)
        if action == 'downed' and side < 0:
            knee = self.point(side*out, 5, 3)
        elif self.fall and side < 0:
            knee = mid(knee, self.point(side*out, 5, 3), min(1., self.fall.kneel**2))
        self.shins[side]=knee,ankle,toe
        leg_layer(self,side,hip,knee,ankle,toe)

    def _sash(self, waist, at):
        self.poly(HIDE, at(-waist,21), at(waist,20), at(waist+1,24), at(-waist-1,25), border=INK)
        pouch = (waist-2)*(1 if self.y>=0 else -1)
        self.poly(HIDE, at(pouch-3,22), at(pouch+3,22), at(pouch+3,28), at(pouch-2,29), border=INK)
        self.line(INK, at(pouch-2,24), at(pouch+2,24))
        self.dot(BRASS, at(pouch,25))

    def jacket_layer(self):
        p = self.jacket
        w = (11 if self.female else 13) - round(4*abs(self.x))
        waist = (7 if self.female else 10) - round(2*abs(self.x))
        hem = (9 if self.low else 15) if self.coat else 8 if self.female else 6
        if self.binding and self.look.clothes in ('field_smock', 'city_doublet'):
            hem = 2
        def at(dx, dy):
            x,y = mid(self.neck, self.hip, min(1, dy/27))
            return x+dx, y+max(0,dy-27)
        if not self.shirt and not self.body and not self.service:
            undershirt(self,waist,w,at)
            if self.gear.get('abdomen'):
                self._sash(waist, at)
            return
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
        seam(self.binding or (BRASS if self.coat else p[4]),(-waist-2,25+hem),(0,26+hem),(waist+2,25+hem))
        if self.body in MAIL and self.body not in CHESTS:
            for y in (10,14,18):
                seam(p[1],(-waist,y), (0,y+2), (waist,y))
                seam(p[4],(-waist,y-1), (0,y+1), (waist,y-1))
                for x in range(-waist+2, waist, 5):
                    seam(p[2],(x,y),(x,y-3))
                    self.dot(BRASS, at(x,y))
        elif self.body in ('core:gaoler_coat','core:alder_robe','core:counting_vest'):
            for side in (-1,1):
                seam(BRASS,(side*(w-2),6),(side*(waist-2),19),(side*waist,24+hem))
            seam(BRASS,(-waist,22+hem),(0,24+hem),(waist,22+hem))
        elif self.body=='core:layered_paper_coat':
            for y in (32,36):
                seam(p[1],(-waist,y),(0,y+2),(waist,y))
                seam(p[5],(-waist,y-1),(0,y+1),(waist,y-1))
        elif self.body=='core:pasture_winter_coat':
            for i in range(-waist,waist+1,3):
                self.dot(WOOL,at(i,hem+26),2)
        front = round(self.x*(waist-1))
        if self.y >= 0:
            opening = 4 if self.y else 2
            panel(self.skin[2], (front-opening,0), (front+opening,0), (front,7))
            for side in (-1,1):
                if not self.y and side*self.x>0:
                    continue
                collar = self.binding or (WOOL if self.body == 'core:pasture_winter_coat' else p[4])
                edge = max(-w,min(w,front+7*side))
                panel(collar, (front+opening*side,0), (edge,4),
                      ((edge+front)//2,10), (front,8), border=p[1])
            seam(p[1], (front,8), (front,20))
            if self.body not in CHESTS:
                for dy in (10,13,16):
                    self.dot(BRASS, at(front,dy))
        else:
            panel(p[1], (-5,1), (5,1), (w-1,6), (0,9), (-w+1,6))
            seam(p[4], (-w+1,6), (0,8), (w-1,6))
        if self.body in CHESTS and not self.look.dune_mail:
            breast(self.pg, self.image, self.body, p, at, waist, self.x, self.y)
        if self.shirt and self.look.clothes and (not self.body or
                (self.look.clothes == "work_apron" and self.body == "core:leather_vest" and not self.look.uniform)
                or (self.look.clothes == "runner_wrap" and self.body == "core:patched_jerkin")):
            from .character_tailoring import starting_clothes
            starting_clothes(self, at, w, waist, hem, front)
        if self.body in ("core:counting_vest", "core:alder_robe") and not self.look.uniform:
            from .exchange_art import jacket
            jacket(self, at, w, hem)
        # The waist sash owns the hardware. A plain shirt gets only a seam.
        if self.gear.get("abdomen") and (self.y < 0 or self.coat):
            seam(INK, (-w+3,3), (waist,22))
            seam(HIDE, (-w+2,4), (waist-1,22))
            seam(HIDE, (-w+1,5), (waist-2,22))
            seam(INK, (-w,6), (waist-3,22))
        if self.gear.get("abdomen"):
            self._sash(waist, at)
        else:
            seam(p[1],(-waist,21),(0,22),(waist,21))
            seam(p[4],(-waist,22),(0,23),(waist,22))
        if self.look.uniform:
            from .uniforms import facing
            facing(self,self.look.uniform,w,front,at)

    def arm(self, side):
        action = self.pose.action
        width = 12 if self.female else 15
        motion = -side*self.wave*(15 if self.sprint else 10)
        elbow_fwd = motion*.64 - (5 if self.sprint else 4)
        reach = motion*.77 + (7 if self.sprint or self.low else 2)
        height = (24 if self.sprint else 18 if self.low else 13) + motion*.44
        if action in ('guard','aim','strike'):
            reach, elbow_fwd = (21 if action != 'guard' else 13), 7
            height = {'guard':24, 'aim':27, 'strike':28}[action]
            if action=='aim':
                reach, elbow_fwd, height = (24,14,33) if side < 0 else (4,-7,34)
            if (self.look.player or self.look.resident) and self.moving:
                # Eight-phase attack, draw and recovery, independent of step length.
                drive = (0., -.3, -.6, -.2, .65, 1., .55, .14)[self.pose.phase % 8]
                if action == 'strike' and side < 0:
                    reach += 15*drive - 5
                    height += 8 - 14*drive
                    elbow_fwd += 7*drive
                elif action == 'aim' and side > 0:
                    reach -= 8*drive
                    elbow_fwd -= 6*drive
                elif action == 'guard':
                    reach += 6*drive
                    height += 3*drive
        elif self.fall:
            reach, elbow_fwd, height = self.fall.arm(side)
        elif action == 'downed':
            reach, elbow_fwd, height = 19, 10, -8
        elif self.prone:
            reach, elbow_fwd, height = (-14,-8,20) if side<0 else (20,17,31)
        sx,sy = self.neck
        shoulder=(sx+round(self.y*side*width), sy+6-round(self.x*side*3))
        elbow=self.point(side*(width+2), elbow_fwd, self.hip_z+(16 if action=='aim' else 9))
        spread = (7 if action=='aim' else 20 if self.prone and side<0 else
                  width+3 if not self.prone else 1)
        reach,height,spread=grip(self,side,reach,height,spread)
        hand=self.point(side*spread, reach, max(3, self.hip_z+height-19))
        if self.armed:
            elbow, hand = self.armed.weapon_arm(self, side, shoulder)
        elif self.work:
            elbow, hand = self.work.arm(side,shoulder,self.neck,self.chin)
        else:
            hand=wrist(self,side,hand)
            if side > 0:
                hand=shield_hand(self,hand)
        braced = self.gear.get("hand", "").removeprefix("core:") in TWO_HAND_GRIPS
        if self.look.cargo and not self.prone:
            from .freight_art import grasp
            hand = grasp(self, side)
            elbow = (round((shoulder[0]+hand[0])/2 - 5*self.x), hand[1]-4)
        elif braced and not self.armed and action != "strike" and not self.gear.get("offhand"):
            hand = self.point(-6,16,self.hip_z+15)
            elbow = (round((shoulder[0]+hand[0])/2 - 7*self.x), hand[1]+3)
        self.grips[side]=hand
        self.elbows[side]=elbow
        if braced and side == 1 and not self.gear.get("offhand"):
            self.bone(shoulder,elbow,5,4,self.sleeve)
            return
        sleeve(self,shoulder,elbow,hand,side)
        shield=self.gear.get('offhand')
        if side>0 and shield and (self.shield_front or not wear_shield(self,hand,shield)):
            return
        fingers(self,hand,side)

    def finish_action(self):
        """Draw action props after finishing the pose."""
        if self.work and self.pose.action not in HUMAN_CYCLES:
            finish_work(self, self.work)
            if self.work.action in ('chop','mine','build','craft','handcraft','till','fish','net','spear','salvage'):
                fingers(self,self.grips[-1],-1)
                fingers(self,self.grips[1],1)

    def head(self):
        return head_surface(self.pg, self.look)

    def _held(self, item):
        wield(self, self.grips[-1], self.grips[1], item)
        fingers(self, self.grips[-1], -1)

    def draw(self):
        if self.fall and self.fall.anchor:
            return self.fall.endpoint(self)
        far, near = self.sides
        # A rear-facing reach goes behind the back. The articulated work
        # poses know when the hands sweep back towards the viewer.
        behind = self.work.behind if self.work else not self.x and self.y < 0
        held = self.gear.get('hand')
        far_layer = None
        if behind:
            self.arm(far)
            self.arm(near)
            if self.work:
                self.finish_action()
            if held:
                self._held(held)
                held = None
        if self.pose.action != 'swim':
            self.leg(far)
            self.leg(near)
        if self.x and not behind:
            self.arm(far)
            # Reserve the far wrist's depth until both grips are known.
            # Bowstrings and braced handles span the two arm layers.
            if far == -1 and held and self.y <= 0:
                name = held.removeprefix('core:')
                if name not in BOWS and name not in SLINGS and name not in TWO_HAND_GRIPS:
                    far_layer = self.image
                    self.image = self.pg.Surface(far_layer.get_size(), self.pg.SRCALPHA)
        self.bone((self.chin[0],self.chin[1]-5),
                  (self.neck[0],self.neck[1]+4),5,4,self.skin)
        if self.look.cargo and self.y < 0 and not self.prone:
            from .freight_art import carry
            carry(self,self.look.cargo)
        self.jacket_layer()
        from .character_fittings import details, torso_details
        torso_details(self)
        if not behind:
            if not self.x:
                self.arm(far)
            self.arm(near)
        if far_layer is not None:
            front, self.image = self.image, far_layer
            self._held(held)
            self.image.blit(front, (0, 0))
        elif held:
            self._held(held)
        head = self.head()
        self.image.blit(head, (self.chin[0]-32, self.chin[1]-24))
        details(self)
        if self.shield_front:
            wear_shield(self, self.grips[1], self.shield_front)
        if not behind or not self.work:
            self.finish_action()
        if self.fall and self.fall.roll:
            return self.fall.land(self)
        if self.prone:
            # The torso rests on the ground and limbs settle along the baseline.
            self.image = self.pg.transform.rotate(self.image, 90 if self.x <= 0 else -90)
        if self.shins and (self.armed or self.work and self.pose.action != 'crawl'):
            # A swinging prop may project below a planted sole. Never move
            # the character up to accommodate the lowest equipment pixel.
            floor = min(96, max(toe[1] for _, _, toe in self.shins.values()) + 1)
        else:
            floor = self.image.get_bounding_rect().bottom
        if 0 < floor < 96:
            self.image.scroll(dy=96-floor)
            self.image.fill((0,0,0,0), (0,0,96,96-floor))
        return self.image


@lru_cache(maxsize=192)
def articulated(pg, look):
    return Figure(pg, look).draw()
