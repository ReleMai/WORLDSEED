"""Hand paths for tools, animal care and quiet poses on the eight-phase rig."""

# Lean and hip drop at rest, followed by the size of the working stroke.
_SPINE = {
    'tend_livestock': (8, 10, 8, 5), 'feed_livestock': (6, 10, 10, 6),
    'water_livestock': (8, 11, 11, 8), 'lead_livestock': (3, 4, -7, 3),
    'milk': (10, 24, 4, 3), 'shear': (9, 17, 9, 7),
    'pray': (3, 20, 10, 6), 'kneel': (8, 23, 10, 6), 'sit': (3, 26, 3, 2),
    'mourn': (7, 6, 9, 3), 'warm': (6, 15, 6, 4), 'eat_meal': (6, 9, -4, 2),
    'sew': (5, 8, 5, 4), 'tan': (7, 12, 11, 7), 'grind': (9, 13, 5, 4),
    'smelt': (4, 8, 9, 6), 'brew': (6, 10, 6, 5), 'pump': (2, 5, 16, 12),
    'survey': (7, 13, 11, 6), 'bandage': (4, 6, 6, 3),
    'write': (7, 8, 4, 3), 'trade': (2, 4, 7, 4),
}

# Offsets from the fixed work surface. A return stroke unloads the plane.
SAW_GRIP = (-17,-14,-9,-5,-4,-7,-12,-16)
SAW_SPAN = 20
PLANE_GRIP = (-10,-6,0,7,10,8,1,-7)
PLANE_LIFT = (0,0,0,0,0,3,4,2)
SHUTTLE = (-11,-4,6,11,11,4,-6,-11)
BEATER = (0,0,1,5,0,0,1,5)
# Projected reach and work height in the 96 px actor frame.
_CONTACT = {'plane': (24, 69), 'weave': (24, 72), 'saw': (29, 71)}


def station(rig, x, y):
    """Screen coordinates relative to the top of the clamped board."""
    if rig.at_target:
        # Reach over the near edge of the actual neighbouring fixture.
        # A saw works against the trunk directly, without a trestle.
        edge, height = _CONTACT[rig.action]
        if rig.front:
            edge = 9 if rig.behind else 0
        return rig.point(x + edge, height + 13*rig.dy + y)
    offset = 0 if rig.front else 13
    if rig.behind and rig.front:
        # Offset the work towards the active elbow in a straight rear view.
        offset = -10 if rig.action == 'saw' else 6
    return rig.point(x + offset, 61 + rig.dy*2 + y)


def spine(rig):
    i = rig.phase
    if rig.action == 'saw':
        # Lead the recovery with the hips. Keep the teeth in the kerf.
        return 5 + (SAW_GRIP[i]+17)*.85, 8 + 2*rig.wave - 2*rig.reach
    if rig.action == 'plane':
        return 11 + PLANE_GRIP[i]*.6, 10 + 2*rig.wave - PLANE_LIFT[i]*.5
    if rig.action == 'weave':
        return 6 + BEATER[i] + 2*rig.wave, 6 + BEATER[i]*.65 + 2*rig.reach
    lean, drop, sway, dip = _SPINE[rig.action]
    stroke = (rig.wave+1)/2
    if rig.action in ('tan', 'pump', 'trade', 'feed_livestock', 'water_livestock'):
        stroke = rig.drive
    return lean + sway*stroke, drop + dip*stroke + rig.reach


def wrist(rig, side, neck, chin):
    a, w, r, d = rig.action, rig.wave, rig.reach, rig.drive
    main = side < 0

    def p(x, y):
        # Keep the prop in front of the chest, including in profile.
        return rig.point(x + (0 if rig.front else 14), y)

    if a == 'tend_livestock':
        return p(5+8*w, 51+8*r) if main else p(12, 60+2*w)
    if a == 'feed_livestock':
        return p(-4+17*d, 53+3*w+6*d) if main else p(-3, 59+2*w)
    if a == 'water_livestock':
        return p(5+7*d, 51+3*w) if main else p(-4+8*d, 61-10*d)
    if a == 'lead_livestock':
        return p(8+7*r, 46+4*w) if main else p(-5+3*r, 54+4*w)
    if a == 'milk':
        return p(6*side, 68+6*w*side+2*r)
    if a == 'shear':
        return p(-4+7*r, 59+6*w) if main else p(11+2*r, 66+3*w)
    if a == 'pray':
        return rig.offset(neck, (0 if rig.front else 10)+side*2, 10+4*r)
    if a == 'kneel':
        return p(side*7+4*w, 72+(10*d if main else 6*r))
    if a == 'sit':
        return p(side*10+2*r, 69+3*w*side)
    if a == 'mourn':
        return rig.offset(chin, side*5, 1+3*w) if main else p(4, 45+4*r)
    if a == 'warm':
        return p(side*(9+3*w)+3*r, 59+6*w+2*side)
    if a == 'eat_meal':
        return rig.offset(chin, 4+6*r, 20-19*d) if main else p(6, 54+2*w)
    i = rig.phase
    if a in ('saw','plane','weave'):
        # Mirror which arm has the long reach when looking across the bench.
        hand = -side if rig.direction * rig.dy < 0 else side
        if a == 'saw':
            if rig.at_target:
                return station(rig, SAW_GRIP[i] + (0 if hand < 0 else SAW_SPAN-3),
                               -7 if hand < 0 else -13)
            return station(rig,SAW_GRIP[i],-7) if hand < 0 else station(rig,21,-3)
        if a == 'plane':
            return station(rig,PLANE_GRIP[i]+hand*6,-6-PLANE_LIFT[i])
        if hand * SHUTTLE[i] > 0:
            return station(rig,SHUTTLE[i]+hand*3,-12)
        return station(rig,hand*11,-19+BEATER[i])
    if a == 'sew':
        return p(-6+7*r, 44+11*w) if main else p(6, 54+2*r)
    if a == 'tan':
        return p(-4+10*d, 51+13*d) if main else p(10, 55+2*r)
    if a == 'grind':
        return p(6*w, 58+3*r) if main else p(-8, 66)
    if a == 'smelt':
        return p(-6+7*d, 50-7*d) if main else p(4+6*d, 55+5*d)
    if a == 'brew':
        return p(7*w, 42+5*r) if main else p(8, 61)
    if a == 'pump':
        return p(side*5+7*d, 42+21*d+side*(1-4*d))
    if a == 'survey':
        return p(5+6*r, 51+7*w) if main else p(-5, 61+3*w)
    if a == 'bandage':
        return p(3+5*r, 50+6*w) if main else p(-4, 50+2*r)
    if a == 'write':
        return p(4*w, 48+2*r+rig.phase//3) if main else p(9, 58)
    if a == 'trade':
        return p(-6+19*d, 51-7*d+3*w) if main else p(-5, 56+2*r)
    raise ValueError(f'Unknown trade motion {a!r}')
