"""Bake directional WORLDSEED animal plates. Run with pygame-ce from the repo root."""
from __future__ import annotations

from math import cos, sin, pi
from pathlib import Path
import sys

import pygame as pg

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from worldseed.presentation.animal_models import PLATES, BEARINGS, ATLAS
from worldseed.presentation.work_equids import Equid, KICKS
from worldseed.presentation.actor_poses import Pose

STUDIES = ROOT / 'tools' / 'art' / 'wildlife'

# Anatomy, tactics and timing vary within each family.
STRIKES={
    'rime_tusk':'skewer','lantern_widow':'snare',
    'horse':'buck','mule':'heel','donkey':'lash',
    'chicken':'spur','turkey':'fan','grouse':'flush','mallard':'wing','great_blue_heron':'spear',
    'herring_gull':'dive','rabbit':'kick','snowshoe_hare':'leap','cow':'hook','sheep':'butt',
    'pig':'nip','boar':'gore','marsh_boar':'sweep','mountain_goat':'ram','elk':'rack',
    'moose':'stomp','deer':'rear','pronghorn':'jab','brown_bear':'swat','wolf':'maul',
    'red_fox':'spring','lynx':'claw','ash_hound':'flare','badger':'clamp','beaver':'chisel',
    'river_otter':'twist','raccoon':'rake','muskrat':'lunge','harbor_seal':'snap',
    'cave_grazer':'crush','cave_stalker':'rend','cave_crawler':'impale','briar_wight':'thorn',
}


# Reach in source pixels, angle of attack, foreleg lift, spring, sweep, impact.
# The shorter neck on a tusker drives from the shoulder. Cats rake from above.
MOTIONS = {
    'skewer': (11, -14, 15, 4, 3, 6),
    'snare': (13, 8, 28, 9, 5, 5),
    **{STRIKES[species]: params for species, params in KICKS.items()},
    'spur':   (14, -8, 44, 12,  3, 5),
    'fan':    (12, 12, 19,  3, 13, 6),
    'flush':  (20, -7, 25, 15, -5, 5),
    'wing':   (14, -8, 12,  7, 11, 5),
    'spear':  (22, 24,  6,  1,  0, 5),
    'dive':   (17, 20, 22, 12, -4, 7),
    'kick':   (10,-16, 40,  6,  4, 6),
    'leap':   (23,  8, 29, 15,  4, 6),
    'hook':   (17,-16,  6,  0,  9, 7),
    'butt':   (19, 20,  3,  3,  1, 6),
    'nip':    (13,  8, 12,  0,  5, 5),
    'gore':   (20,-13,  8,  1,  6, 6),
    'sweep':  (15,-10,  3,  0, 16, 7),
    'ram':    (21, 19, 14,  4, -4, 5),
    'rack':   (16, 19,  6,  1, 14, 7),
    'stomp':  (12, 12, 33,  0, -4, 7),
    'rear':   (14, -6, 35,  4,  3, 6),
    'jab':    (20, 17, 10,  3, -5, 5),
    'swat':   (12,  8, 47,  0, 11, 6),
    'maul':   (18, 15, 22,  6, -6, 6),
    'spring': (24, 14, 28, 14,  5, 6),
    'claw':   (19, -4, 42, 10, 10, 5),
    'flare':  (18,-10, 23,  4, -3, 7),
    'clamp':  (16,  9,  8,  1, -3, 5),
    'chisel': (11, 13,  9,  1,  3, 6),
    'twist':  (16,-12,  8,  3,-13, 6),
    'rake':   (14, -6, 38,  5,  6, 5),
    'lunge':  (20, 12, 12,  4,  3, 5),
    'snap':   (15,-17,  5,  0, -7, 6),
    'crush':  (18, 18,  8,  0,  8, 7),
    'rend':   (21,  8, 35, 10,-10, 6),
    'impale': (12,  8, 20,  4,  7, 6),
    'thorn':  (15, 22, 17,  3, -8, 7),
}

# Depth of the leg joints in the painted body.
PIVOTS = {
    'hart': .66, 'hound': .68, 'mustelid': .76, 'caprine': .70,
    'cattle': .66, 'swine': .75, 'fleece': .68, 'ursine': .68,
    'hare': .78, 'seal': .79, 'crawler': .66, 'bird': .74,
}


# Pivot, left edge of the crown, lowest tine over the back and extent of
# the jaw. Values here reference the 256 by 192 side study, before scaling.
COLLARS = {
    'chicken':(164,78,142,52,90), 'turkey':(178,90,169,64,94),
    'grouse':(179,83,153,61,94), 'mallard':(169,77,140,62,84),
    'great_blue_heron':(157,79,102,62,79), 'herring_gull':(174,72,150,57,77),
    'rabbit':(176,102,133,81,125), 'snowshoe_hare':(175,102,148,80,125),
    'cow':(181,90,178,64,112), 'sheep':(180,88,165,56,112),
    'pig':(175,110,168,78,146), 'boar':(180,121,180,80,172),
    'marsh_boar':(173,119,170,75,166), 'mountain_goat':(178,96,170,62,149),
    'elk':(172,94,86,72,126), 'moose':(174,93,127,55,135),
    'deer':(171,92,153,69,111), 'pronghorn':(169,99,145,72,114),
    'brown_bear':(176,108,171,69,141), 'wolf':(178,101,182,72,128),
    'red_fox':(177,104,180,79,128), 'lynx':(185,98,186,69,128),
    'ash_hound':(177,104,184,71,135), 'badger':(177,124,180,90,150),
    'beaver':(180,128,180,94,153), 'river_otter':(177,137,181,111,152),
    'raccoon':(182,122,183,88,144), 'muskrat':(183,130,180,102,155),
    'harbor_seal':(177,128,179,99,146), 'cave_grazer':(177,105,163,66,138),
    'cave_stalker':(181,122,175,78,155), 'briar_wight':(175,102,130,73,123),
}


def separate_head(species, row, image):
    body = image.copy()
    head = pg.Surface(image.get_size(), pg.SRCALPHA)
    if row != 2:
        return body, head, (0,0)
    if species == 'cave_crawler':
        # Articulate the sting at the root of the arched tail.
        head.blit(body,(0,0),(0,0,144,85))
        body.fill((0,0,0,0),(0,0,144,82))
        return body, head, (51,82)
    x, y, crown, crest, jaw = COLLARS[species]
    for top in range(jaw):
        # Tines are a rigid part of the head, even when they span the back.
        start = crown if top < crest else x
        pad = 0 if top < crest else 11
        band = pg.Rect(start-pad,top,256-start+pad,1)
        head.blit(body,band.topleft,band)
        body.fill((0,0,0,0),(start+pad,top,256-start-pad,1))
    return body, head, (x,y)


def rotate_at(dest, part, pivot, angle, offset=(0, 0)):
    bounds = part.get_bounding_rect()
    if not bounds:
        return
    stamp = part.subsurface(bounds)
    vec = pg.Vector2(bounds.center) - pivot
    center = pg.Vector2(pivot) + vec.rotate(-angle) + offset
    if abs(angle) > .1:
        stamp = pg.transform.rotate(stamp, angle)
    dest.blit(stamp, stamp.get_rect(center=(round(center.x), round(center.y))))


def legs(image, ratio):
    """Use the negative spaces under the belly to find the separate limbs.

    A small overlap at each pivot keeps the rotating joints inside the coat.
    Long tails may form a fifth limb which follows the pelvis.
    """
    bounds = image.get_bounding_rect()
    best = []
    for split in (ratio-.03, ratio, ratio+.05, ratio+.10):
        y = bounds.top + int(bounds.h * split)
        mask = pg.mask.from_surface(image.subsurface((0, y, 256, 192-y)), 0)
        sections = []
        for piece in mask.connected_components(20):
            rect = piece.get_bounding_rects()[0]
            if rect.h > 8 and rect.w > 3 and rect.top == 0:
                sections.append((rect.move(0, y), piece))
        if len(sections) > len(best):
            best = sections
        if len(best) >= 4:
            break
    trunk = image.copy()
    joints = []
    for rect, piece in sorted(best, key=lambda pair: pair[0].centerx):
        # Trace each foot separately. A rectangle here can accidentally cut
        # through a second leg when two paws cross in the painted pose.
        part = pg.Surface(image.get_size(), pg.SRCALPHA)
        overlap = min(7, rect.h//4)
        for x in range(rect.left,rect.right):
            for y in range(rect.top,rect.bottom):
                if piece.get_at((x,y-rect.top)):
                    part.set_at((x,y),image.get_at((x,y)))
                    if y >= rect.top+overlap:
                        trunk.set_at((x,y),(0,0,0,0))
        joints.append((part, (rect.centerx,rect.top + overlap//2)))
    return trunk, joints


def bell(t, origin, peak, end):
    distance = (peak-t)/(peak-origin) if t < peak else (t-peak)/(end-peak)
    return (1+cos(pi*min(1, distance)))*.5


class Puppet:
    def __init__(self, species, row, image):
        self.species = species
        self.kind = PLATES[species][0]
        self.move = STRIKES[species]
        self.row = row
        self.profile = (0, .73, 1, .68, 0)[row]
        self.depth = (1, .71, 0, -.71, -1)[row]
        anchor = PIVOTS[self.kind]
        if species == 'great_blue_heron':
            anchor = .66
        if species == 'turkey':
            anchor = .77
        if self.profile < 1:
            anchor = max(.72, anchor)
        torso, self.head, self.neck = separate_head(species, row, image)
        self.trunk, self.feet = legs(torso, anchor)
        self.box = image.get_bounding_rect()

    def pose(self, walk=None, attack=None, browse=False):
        reach, dip, swipe, spring, sweep, impact = MOTIONS[self.move]
        side, depth = self.profile, self.depth
        phase = (walk or 0)*pi/4
        wind = hit = air = strike = 0
        if attack is not None:
            wind = bell(attack, 0, 2.6, impact)
            hit = bell(attack, 2, impact, 11)
            air = bell(attack, 3, impact-1, 9)
            strike = bell(attack, 2, impact-.8, 9)
        step = sin(phase) if walk is not None else 0
        cock = (wind*(1 if dip >= 0 else -1)*14 - dip*hit)
        lean = (-5*wind + 3*hit)*(1 if dip < 0 else -1)
        if self.move in ('stomp', 'swat', 'rear', 'kick'):
            lean = 12*wind - hit*6
            strike = max(strike, wind)
        if browse:
            cock = -21 if self.kind != 'hart' else -26
            lean = -6
        if not self.head.get_bounding_rect():
            lean += cock*.38
        body = pg.Surface((320,256),pg.SRCALPHA)
        for i,(part,pivot) in enumerate(self.feet):
            near = (i % 2 == 1)
            front = i >= len(self.feet)//2 if side else True
            beat = phase + (pi if near else 0) + (.72*pi if not front else 0)
            lift = stride = 0
            if walk is not None:
                stride = (23*side + 6*depth)*cos(beat) + 6*depth*sin(beat)
                lift = min(6,part.get_bounding_rect().h*.20)*max(0,sin(beat))
            if front:
                drive = swipe*strike*(1 if near else .48)
                stride += side*(drive-wind*12) + depth*strike*(16 if near else -10)
                lift += drive*.11
            else:
                stride -= side*(strike*10 + wind*5)
            if self.kind == 'crawler':
                # Short leg roots share the bases of the claws.
                stride *= .65
                lift *= .45
            rotate_at(body, part, pivot, stride, (32, 32-lift))
        body.blit(self.trunk,(32,32))
        rotate_at(body, self.head, self.neck, cock + step*2, (32,32))
        posed = pg.Surface((352, 288),pg.SRCALPHA)
        sway = depth*(sweep*hit + step*2.5 - 5*wind)
        thrust = side*(reach*hit - 8*wind)
        roll = depth*(step*1.6 + hit*sweep*.42 - wind*3)
        if walk is not None:
            roll += depth*.8*cos(phase)
        if browse:
            roll += depth*4
        rotate_at(posed,body,self.box.move(32,32).center,side*(lean+step*1.5)+roll,(16,16))
        bounds = posed.get_bounding_rect()
        leap = air*spring
        if self.kind == 'hare' and walk is not None:
            leap = 9*max(0, sin(phase))
        if walk is not None:
            leap += 2*abs(step)
        return stamp(posed, bounds, 176, thrust+sway, leap)


def stamp(surface, box, center, shift=0., leap=0.):
    """Keep the same scale across a cycle, with the foot plane on row 95."""
    frame = pg.Surface((128,96),pg.SRCALPHA)
    size = min(.5,124/box.w,(94-leap/2)/box.h)
    dims = round(box.w*size),round(box.h*size)
    tile = pg.transform.smoothscale(surface.subsurface(box), dims)
    x = 64 + round((box.centerx-center+shift)*size) - dims[0]//2
    x = max(1,min(127-dims[0],x))
    if leap:
        # Retain ground contact as the physical body leaves the sole line.
        pg.draw.ellipse(frame,(23,15,14,65), (x+dims[0]//4,92,dims[0]//2,4))
    frame.blit(tile,(x,96-dims[1]-round(leap*.5)))
    return frame


def bake_equid(species):
    """Draw from the same articulated rig used by the harnessed cart actor."""
    sheet = pg.Surface((24*128,5*96),pg.SRCALPHA)
    studies = pg.Surface((6*256,192),pg.SRCALPHA)
    for row,(dx,dy) in enumerate(BEARINGS):
        frames = [Pose(dx,dy,act) for act in ("idle","graze","sleep","dead")]
        frames.extend(Pose(dx,dy,"walk",i) for i in range(8))
        frames.extend(Pose(dx,dy,"pounce",i) for i in range(12))
        for col,pose in enumerate(frames):
            art = Equid(pg,species,pose).paint()
            sheet.blit(art,(col*128,row*96))
            if col == 0 or (col == 2 and row == 2):
                studies.blit(pg.transform.scale2x(art),((row if col == 0 else 5)*256,0))
    pg.image.save(studies,str(STUDIES/(species+'.png')))
    pg.image.save(sheet,str(ATLAS/(species+'.png')))
    domestic = ROOT / 'worldseed/assets/sprites/species/domestic'
    for i,pose in enumerate((Pose(1,0),Pose(1,1,"walk",3))):
        card = pg.Surface((320,256),pg.SRCALPHA)
        card.blit(pg.transform.scale(Equid(pg,species,pose,i).paint(),(320,240)),(0,6))
        pg.image.save(card,str(domestic/f'{species}_{i}.png'))


def bake(species):
    if species in ('lantern_widow','rime_tusk'):
        from tools.night_art import bake_hunter
        return bake_hunter(species, STUDIES, ATLAS, MOTIONS[STRIKES[species]])
    if species in KICKS:
        return bake_equid(species)
    studies = pg.image.load(str(STUDIES / (species+'.png')))
    sheet = pg.Surface((128*24,96*5),pg.SRCALPHA)
    resting = studies.subsurface((5*256,0,256,192))
    sleep = stamp(resting,resting.get_bounding_rect(),128)
    fallen = sleep.copy()
    fallen.fill((188,164,156,255),special_flags=pg.BLEND_RGBA_MULT)
    for row in range(len(BEARINGS)):
        figure = Puppet(species,row,studies.subsurface((row*256,0,256,192)))
        frames = [figure.pose(),figure.pose(browse=True),sleep,fallen]
        frames.extend(figure.pose(walk=i) for i in range(8))
        frames.extend(figure.pose(attack=i) for i in range(12))
        for col, frame in enumerate(frames):
            sheet.blit(frame,(col*128,row*96))
    pg.image.save(sheet,str(ATLAS/(species+'.png')))


if __name__ == '__main__':
    ATLAS.mkdir(parents=True,exist_ok=True)
    for species in sys.argv[1:] or PLATES:
        bake(species)
