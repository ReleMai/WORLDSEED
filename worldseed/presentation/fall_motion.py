"""One-shot human motion, sampled in presentation time only."""
from dataclasses import replace

SECONDS = {'die': .64, 'collapse': .48, 'rise': .80, 'lie_down': 1.4, 'wake': 1.1}


class FallRig:
    """Let the legs give way before the shoulders strike the ground."""

    def __init__(self, pose):
        i = max(0, min(7, pose.phase))
        self.roll = 0
        start = 'idle'
        if pose.action == 'die':
            self.kneel = (0, .08, .32, .72, .96, .66, .24, 0)[i]
            self.bend = (0, -4, 2, 10, 17, 13, 5, 0)[i]
            self.brace = (0, .28, .56, .87, 1, .74, .35, 0)[i]
            self.roll = (0, 0, 0, 8, 26, 51, 78, 90)[i]
            end = 'dead'
        elif pose.action == 'collapse':
            self.kneel = (0, .04, .14, .42, .78, 1.07, .97, 1)[i]
            self.bend = (0, -2, 2, 6, 14, 19, 17, 16)[i]
            self.brace = (0, .16, .34, .58, .89, 1, .96, 1)[i]
            end = 'downed'
        elif pose.action == 'rise':
            # Brace on the leading leg, push up, then straighten the back.
            self.kneel = (1, .98, .83, .56, .31, .12, .03, 0)[i]
            self.bend = (16, 19, 21, 18, 14, 7, 2, 0)[i]
            self.brace = (1, 1, .83, .61, .39, .18, .06, 0)[i]
            start, end = 'downed', 'idle'
        else:
            # Sit back first, then lean on the forearm to lower the torso.
            start, end = 'idle', 'sleep'
            if pose.action == 'wake':
                start, end = end, start
            j = i if pose.action == 'lie_down' else 7-i
            self.kneel = (0, .23, .6, .95, .88, .64, .32, 0)[j]
            self.bend = (0, 8, 14, 17, 13, 9, 5, 0)[j]
            self.brace = (0, .22, .54, .78, .96, .85, .5, 0)[j]
            self.roll = (0, 0, 0, 5, 26, 52, 76, 90)[j]
        self.anchor = start if i == 0 else end if i == 7 else ''
        self.recline = min(1., self.roll / 75)

    def leg(self, side):
        """One planted knee takes the weight before the legs extend again."""
        t = self.recline
        out = (7 + 6*self.kneel) * (1-t) + (10 if side < 0 else 6)*t
        reach = (2*side + self.kneel * (-9 if side < 0 else 13)) * (1-t) - side*10*t
        return out, reach, 7*t if side < 0 else 0

    def arm(self, side):
        t, b = self.recline, self.brace
        # The far arm opens to the side as pressure leaves the bracing hand.
        reach, elbow, height = (-14,-8,20) if side < 0 else (20,17,31)
        return ((2 + 17*b)*(1-t) + reach*t, (-4 + 14*b)*(1-t) + elbow*t,
                (13 - 21*b)*(1-t) + height*t)

    def endpoint(self, figure):
        # Share the exact held pose at each end, including equipment and eyes.
        pose = replace(figure.pose, action=self.anchor, phase=-1)
        return type(figure)(figure.pg, replace(figure.look, pose=pose)).draw()

    def land(self, figure):
        # Project the articulated fall onto the same sole line as the corpse.
        pg = figure.pg
        turned = pg.transform.rotate(figure.image, self.roll if figure.x <= 0 else -self.roll)
        bounds = turned.get_bounding_rect()
        result = pg.Surface((96, 96), pg.SRCALPHA)
        result.blit(turned, (48 - bounds.centerx, 96 - bounds.bottom))
        return result
