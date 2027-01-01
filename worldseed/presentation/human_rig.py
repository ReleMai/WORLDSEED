"""Unarmed gestures and independent weapon and shield grips on the same skeleton."""
from .work_rig import WorkRig
from .human_actions import ARMED


class HumanRig(WorkRig):
    def spine(self):
        action, w, r, d = self.action, self.wave, self.reach, self.drive
        if action == 'crawl':
            return 26 + .7*w, 31 + 2*r
        if action == 'beg':
            return 10 + 4*r, 26 + 2*w
        if action == 'shiver':
            return 6 + 2*(-1)**self.phase, 6 + 2*w
        if action == 'bleed':
            return 12 + 5*w, 9 + 3*r
        if action in ('dodge', 'stagger'):
            return 3 - 18*d + 4*w, 6 + (15 if action == 'dodge' else 6)*d
        if action == 'cheer':
            return 3*r, 5 + 5*w
        if action in ARMED:
            return 4 + 10*d - 4*w, 4 + 7*d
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
        if a in ('dodge', 'stagger'):
            return at(side*(16 + 9*d), 18 + 10*w*side)
        return at(side*13, 29 + 2*r)

    def weapon_arm(self, figure, side, shoulder):
        """Project the actor's right (-1) and left (+1) without mirroring the art."""
        a, w, d = self.action, self.wave, self.drive
        t = self.phase / 7
        reach, height = 13 + 2*w, 17
        if side > 0:
            if a == 'shield_bash':
                reach, height = 12 + 21*d, 17 + 5*d
            elif a in ('shield_block', 'brace', 'parry'):
                reach, height = 16 + 8*d, 17 + 11*d
        elif a == 'spear_thrust':
            # Leave room ahead of the grip for the long shaft at full reach.
            reach, height = 6 + 12*d - 3*w, 19 + 4*w
        elif a == 'knife_stab':
            reach, height = 11 + 23*d - 4*w, 19 + 4*w
        elif a in ('axe_swing', 'finishing_blow'):
            reach, height = 9 + 16*d, 31 + 7*w - 22*d
        elif a == 'parry':
            reach, height = 11 + 11*d, 21 + 13*d
        elif a in ('draw_weapon', 'sheathe'):
            draw = t if a == 'draw_weapon' else 1-t
            reach, height = 3 + 17*draw, 6 + 16*draw + 7*abs(w)
        elif a == 'brace':
            reach, height = 13 + 7*d, 17 + 5*d
        hand = figure.point(side*11, reach, figure.hip_z + height)
        elbow = (round((hand[0]+shoulder[0])/2 - figure.x*(7-5*d)),
                 round((hand[1]+shoulder[1])/2 + 10-6*d))
        return elbow, hand

    def weapon_angle(self):
        t = self.phase / 7
        if self.action in ('spear_thrust', 'knife_stab'):
            return .48 - .5*self.drive
        if self.action in ('axe_swing', 'finishing_blow'):
            return 1.3 + .48*self.wave - 1.6*self.drive
        if self.action == 'parry':
            return .65 + 1.16*self.drive
        if self.action in ('draw_weapon', 'sheathe'):
            return -.82 + 1.94*(t if self.action == 'draw_weapon' else 1-t)
        return 1.1 + .16*self.wave
