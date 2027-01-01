"""Unarmed gestures and independent weapon and shield grips on the same skeleton."""
from math import hypot, sqrt

from .work_rig import WorkRig


class HumanRig(WorkRig):
    def spine(self):
        action, w, r = self.action, self.wave, self.reach
        if action == 'crawl':
            return 26 + .7*w, 31 + 2*r
        if action == 'beg':
            return 10 + 4*r, 26 + 2*w
        if action == 'shiver':
            return 6 + 2*(-1)**self.phase, 6 + 2*w
        if action == 'bleed':
            return 12 + 5*w, 9 + 3*r
        if action == 'cheer':
            return 3*r, 5 + 5*w
        return 2 + 3*w, 4 + 2*r

    def wrist(self, side, neck, chin):
        a, w, r, d = self.action, self.wave, self.reach, self.drive
        right = side < 0
        def at(x, y):
            return self.offset(neck, x, y)
        if a == 'crawl':
            return self.point(17 + side*10*r, 89 - max(0, side*w)*9)
        if a == 'wave' and right:
            return at(-19 + 7*w, -11 + 3*r)
        if a == 'cheer':
            return at(side*(17 + 5*r), -12 + 6*w)
        if a == 'handshake' and right:
            return at(21 + 6*d, 17 + 4*w)
        if a == 'beg':
            return at(side*7 + (0 if self.front else 14), 12 + 5*w)
        if a == 'bleed':
            return at(4 + r*2, 12 + 3*w + (0 if right else 5))
        if a == 'shiver':
            return at(-side*9 + (-1)**self.phase, 10 + 3*w*side)
        return at(side*13, 29 + 2*r)


class CombatRig:
    """Planted feet, a weight transfer and a separate follow-through at the wrist."""

    def __init__(self, pose):
        self.action = pose.action.removeprefix('duel_')
        if pose.action.startswith('duel_'):
            self.phase = i = pose.phase % 12
            # Meet the duel scene at frame five. Keep turning after contact.
            self.load = (0, .4, .89, 1, .43, 0, 0, 0, 0, 0, 0, 0)[i]
            self.drive = (0, 0, 0, .04, .47, .96, 1, .85, .57, .3, .1, 0)[i]
            self.follow = (0, 0, 0, 0, 0, .1, .65, 1, .86, .51, .18, 0)[i]
        else:
            self.phase = i = pose.phase % 8 if pose.phase >= 0 else 4
            self.load = (0, .63, 1, .36, 0, 0, 0, 0)[i]
            self.drive = (0, 0, .05, .54, 1, .89, .42, .05)[i]
            self.follow = (0, 0, 0, 0, .16, 1, .74, .16)[i]
        self.dodge = self.action in ('dodge', 'evade')
        self.hit = self.action in ('stagger', 'hit')
        self.high = self.action in ('overhead', 'axe_swing', 'finishing_blow')
        self.cut = self.action in ('strike', 'swing')
        self.stab = self.action in ('thrust', 'spear_thrust', 'knife_stab', 'jab')
        # An incoming attack needs an immediate response, without a wind-up.
        if self.action in ('shield_block', 'brace', 'stagger', 'dodge'):
            self.drive = (0, .24, .65, .94, 1, .78, .35, .05)[i]
        elif self.action in ('evade', 'hit'):
            self.drive = (0, .03, .1, .23, .55, .92, 1, .78, .51, .28, .08, 0)[i]

    def spine(self):
        """Lean, knee flex and forward displacement from the planted stance."""
        a, b, d, r = self.action, self.load, self.drive, self.follow
        if self.dodge:
            return 4 - 17*d + 4*b, 5 + 11*d + 3*b, 2*b - 9*d
        if self.hit:
            return 4 - 18*d + 6*r, 5 + 3*d + 5*r, -6*d
        if a == 'kick':
            return 3 - 13*d, 5 + 3*b, -6*d
        if a in ('brace', 'shield_block', 'parry'):
            return 4 + 4*d - 3*r, 5 + (7 if a=='brace' else 3)*d, 2*d - 5*r
        if a in ('draw_weapon', 'sheathe'):
            return 4 + 4*b, 5 + 2*b, -2*b
        return 3 - 8*b + 4*d + (4 if self.high else 1)*r, 5 + 2*b + 3*d + 2*r, -6*b + d

    def weapon_arm(self, figure, side, shoulder):
        """Keep the shield outboard and move it aside for the weapon stroke."""
        a, b, d, r = self.action, self.load, self.drive, self.follow
        reach, height, spread = 14, 14, 15
        if side > 0:
            reach, height, spread = 20 + 2*b - 6*d, 7 + 2*b - 7*d, 18 + 4*d
            if self.cut or self.high or self.stab:
                # Keep a low guard below the stroke. A far shield tucked
                # against the hip disappears entirely behind the tunic.
                reach = 22 + 4*b + (6 if figure.x > 0 else -7)*d
                height -= 4*r
            elif a == 'shield_bash':
                reach, height, spread = 20 - 3*b + 14*d, 5 - 4*b + 8*d, 18 - 4*d
            elif a in ('shield_block', 'brace'):
                reach = 18 + (15 if a == 'shield_block' else 10)*d - 4*r
                height = 5 + (14 if a == 'shield_block' else 9)*d
                spread = 20 + (10 if a == 'shield_block' else 6)*d
            elif a == 'kick':
                reach, height = 22 - 2*d, 5 - 4*d
            elif a == 'parry':
                reach, height = 21 + 5*d, 5 - 6*d
            elif a in ('draw_weapon', 'sheathe'):
                reach, height = 20 + 5*d, 5 + 2*b
            elif self.dodge or self.hit:
                reach, height = 19 - 12*d, 7 + 5*d
            elif a == 'shot':
                reach, height = 10 - 14*b + 6*d, 26
            if not figure.gear.get('offhand') and a != 'shot':
                reach, height = 12 + 6*b - 7*d, 15 - 6*d
            elif figure.x * figure.y < 0:
                # In these views, a straight projection would centre the
                # shield on the belly. Turn the forearm outside the elbow.
                reach = .30*reach
                spread += 7
        elif self.stab:
            reach = 10 - 15*b + (7 if a == 'spear_thrust' else 18 if a in ('jab', 'knife_stab') else 13)*d
            height, spread = 14 - 2*b + 6*d - 3*r, 16 + 6*b - 5*d
        elif self.high or self.cut:
            reach = 13 + 3*b + 10*d - 5*r
            height = 14 + (15 if self.high else 6)*b + 4*d - (17 if self.high else 13)*r
            spread = 16 + 6*b - 6*d - 3*r
        elif a == 'parry':
            reach, height, spread = 12 + 13*d, 13 + 9*d - 4*r, 16 + 7*d
        elif a in ('shield_bash', 'shield_block', 'brace'):
            reach, height, spread = 12 - 15*d, 14 - 9*d, 16 + 7*d
        elif self.dodge or self.hit:
            reach, height, spread = 14 - 26*d, 14 - 13*d + 5*r, 16 + 7*d
        elif a in ('draw_weapon', 'sheathe'):
            draw = self.phase/7 if a == 'draw_weapon' else 1-self.phase/7
            reach, height = 1 + 15*draw, 4 + 13*draw + 6*d
        elif a == 'shot':
            reach, height = 21 + 3*d, 26
        hand = figure.point(figure.sway + side*spread, reach, figure.hip_z + height)
        if side < 0:
            from .character_weapons import blade_hand
            hand = blade_hand(figure, hand)
        else:
            from .character_shields import shield_hand
            hand = shield_hand(figure, hand)
        # A nearly straight arm has no room for a bent elbow. Tuck the
        # elbow toward the ribs at shorter projected distances.
        span = hypot(hand[0]-shoulder[0], hand[1]-shoulder[1])
        bend = sqrt(max(0, 15**2 - (span/2)**2))
        elbow = (round((hand[0]+shoulder[0])/2 + bend*(-.53*figure.x + .36*figure.y*side)),
                 round((hand[1]+shoulder[1])/2 + .69*bend))
        return elbow, hand

    def weapon_angle(self):
        a, b, d, r = self.action, self.load, self.drive, self.follow
        if self.stab:
            return .65 - .54*b - .65*d - .17*r
        if self.high:
            return .89 + 1.02*b - .86*d - 1.23*r
        if self.cut:
            return .92 + .78*b - .86*d - .66*r
        if a == 'parry':
            return .8 - .5*b + .84*d - .81*r
        if a in ('draw_weapon', 'sheathe'):
            t = self.phase / 7
            return -.82 + 1.94*(t if a == 'draw_weapon' else 1-t)
        if self.hit or self.dodge or a in ('shield_bash', 'shield_block', 'brace'):
            return 1.05 + 1.51*d + .22*r
        return 1.05 + .25*b - .4*d
