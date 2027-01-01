"""Side view of a committed exchange. The scene has no simulation clock."""
from dataclasses import replace
from functools import lru_cache
from math import cos, sin

from .actor_poses import Pose
from .animal_models import animal_look, animal_surface, AnimalLook
from .character_models import model_surface, player_look, npc_look, gear_finishes
from .fall_motion import SECONDS
from .human_actions import attack_motion
from .player_clips import duel_frame
from worldseed.systems.state import CreatureState


@lru_cache(maxsize=3)
def _grove(pg,night):
    from worldseed.ui.road_paintings import RoadPainting
    painting=RoadPainting(pg,2 if night else 0)
    art=pg.transform.scale(painting.paper.subsurface((0,0,560,236)),(320,164))
    draw=pg.draw
    for y in range(118,164):
        k=max(0,27-abs(y-135))
        draw.line(art,(22+k*2,44+k*2,42+k),(0,y),(320,y))
    for i in range(480):
        x=i*167%320
        y=118+(i*i*3+7*i)%43
        edge=(y<129 or y>145)
        ink=((105,127,83),(47,73,58),(31,57,52),(131,132,88))[i%4]
        draw.line(art,ink,(x,y),(x+2,y-1-i%4 if edge else y))
    if night:art.fill((130,153,188),special_flags=pg.BLEND_RGB_MULT)
    return art


def cast(sim,target,weapon_id):
    hero=player_look(sim.state)
    gear=tuple((k,v) for k,v in hero.gear if k!='hand')
    if weapon_id:gear+=(('hand',weapon_id),)
    hero=replace(hero,gear=gear,finishes=gear_finishes(sim.state,gear))
    animal=isinstance(target,CreatureState)
    foe=(animal_look(target) or AnimalLook('ash_hound',0,Pose())) if animal else npc_look(sim,target,target.uid)
    return hero,foe,animal,not 6<=sim.clock.minute//60%24<19


_MELEE = ('swing', 'thrust', 'overhead')
_LEFT, _RIGHT, _GROUND = 87, 231, 140


def _fighters(pg, actors, motion, frame, reply, landed, down, dead):
    hero,foe,animal,_=actors
    f=frame
    attack=motion and motion not in ('step','evade')
    armed = motion in _MELEE and not (animal and reply)
    weapon = dict((foe if reply else hero).gear).get('hand', '') if armed else ''
    stroke = attack_motion(weapon) if armed else 'strike'
    # Eight-pose weapon actions first extend on pose four (scene frame six).
    impact = 7 if motion == 'shot' else 6 if stroke != 'strike' else 5
    reaction='duel_hit' if landed else 'duel_evade'
    active=('duel_'+motion if motion!='step' else 'walk') if motion else 'idle'
    passive=reaction if attack and f >= (impact if landed else 4) else 'idle'
    left,right=(passive,active) if reply else (active,passive)
    if animal and reply and attack:right='pounce'
    if animal and down and f>=7:right='dead'
    if down and not motion:right='dead' if animal or dead else 'downed'
    if motion=='finish':
        left='duel_overhead'
        right='dead' if frame>=6 else 'downed'
    def pose(dx,action):
        if dx > 0 or not animal:
            prior = hero.pose if dx > 0 else foe.pose
            if not motion and action == 'idle' and prior.action == 'beg':
                return Pose(dx, 0, 'beg', prior.phase if prior.phase >= 0 else 4)
            if not motion and action == 'idle' and prior.action in ('downed', 'rise', 'collapse'):
                return replace(prior, dx=dx, dy=0)
            if dx < 0 and down and attack:
                if motion == 'finish' or prior.action == 'downed':
                    if f < 6 or (not dead and motion != 'finish'):
                        return Pose(dx, 0, 'downed')
                    return Pose(dx, 0, 'die', min(7, f-3))
                if f >= 4:
                    return Pose(dx, 0, 'die' if dead else 'collapse', f-4)
            if action in ('downed', 'dead'):
                return Pose(dx, 0, action)
            if dx > 0 and motion == 'finish':
                return Pose(dx, 0, 'finishing_blow', round(f * 7/11))
            if dx > 0 and motion == 'evade' and not reply:
                return Pose(dx, 0, 'dodge', round(f * 7/11))
            if action in ('duel_swing', 'duel_thrust', 'duel_overhead') and stroke != 'strike':
                return Pose(dx, 0, stroke, round(f * 7/11))
        return Pose(dx,0,action,f if action!='idle' else -1)
    player=replace(hero,pose=pose(1,left))
    wide=duel_frame(pg,player)
    a=wide if wide is not None else model_surface(pg,player)
    if wide is not None and motion != 'thrust':
        impact=6
        if landed and f<impact and not down:
            right='idle'
    b=replace(foe,pose=pose(-1,right))
    b=animal_surface(pg,b) if animal else model_surface(pg,b)
    return a, b, wide, impact


@lru_cache(maxsize=32)
def _contact(pg, actors, motion, reply, down, dead, impact):
    """Fit the lunge to the extended weapon and the target on that same row."""
    left, right, _, _ = _fighters(pg, actors, motion, impact, reply, True, down, dead)
    attacker, target = (right, left) if reply else (left, right)
    bounds = attacker.get_bounding_rect(128)
    tip = bounds.left if reply else bounds.right-1
    edge = attacker.subsurface((tip, 0, 1, attacker.get_height())).get_bounding_rect(128)
    y = _GROUND - attacker.get_height() + (edge.top if reply else edge.bottom-1)
    row = y - _GROUND + target.get_height()
    if 0 <= row < target.get_height():
        hit = target.subsurface((0, row, target.get_width(), 1)).get_bounding_rect(128)
        if hit.width:
            offset = (hit.right-1 if reply else hit.left) - target.get_width()//2
            blade = tip - attacker.get_width()//2
            distance = offset-blade if reply else blade-offset
            return _RIGHT - _LEFT - distance + 1, offset, y
    # A prone or very small target may be below the entire attack.
    return 78, 10 if reply else -11, 90


def paint(t,box,actors,motion='',frame=0,reply=False,landed=False,down=False,dead=False):
    pg=t.pg
    _,_,animal,night=actors
    layer=_grove(pg,night).copy()
    f=frame
    attack=motion and motion not in ('step','evade')
    swing=attack and motion!='shot'
    a,b,wide,impact=_fighters(pg, actors, motion, f, reply, landed, down, dead)
    force=(0,-.04,-.06,.08,.54,1,1,.91,.72,.46,.18,0)[f]
    reach=78 if swing else 14 if motion=='step' else 0
    if wide is not None and motion=='thrust':
        reach=57
    contact = landed and motion in _MELEE and not animal
    if contact:
        reach, hit_x, hit_y = _contact(pg, tuple(actors), motion, reply, down, dead, impact)
        force=(0,-.03,.03,.31,.71,1,1,.88,.67,.42,.15,0)[f]
    if impact==6:
        force=(0,-.03,-.04,.13,.46,.79,1,.91,.69,.44,.16,0)[f]
    shift=int(force*reach)
    if motion=="finish":shift=round(102*min(1,frame/4,(12-frame)/3))
    # The sword stays extended through the thrust. Let the defender recoil
    # only once the tip starts withdrawing.
    recoil_at = impact + int(contact or motion=='shot') + int(contact and motion=='thrust')
    recoil=round(max(0,force)*(9 if landed else 19)) if f>=recoil_at and attack else 0
    x1=_LEFT-recoil if reply else _LEFT+shift
    x2=_RIGHT-shift if reply else _RIGHT+recoil
    direction=-1 if reply else 1
    anchor=x2 if reply else x1
    if wide is None and swing and abs(f-impact)<=1 and motion in ('overhead','swing','pounce','finish'):
        # Keep the trailing arc behind the weapon and inside its reach.
        for j in range(3):
            start=-12+6*(f-impact)
            points=[(anchor+direction*round((40-j*3)*cos(i/10)),90+round(44*sin(i/10))) for i in range(start,start+14)]
            pg.draw.lines(layer,(255-32*j,234-48*j,176-36*j),False,points,2)
    # The striking hand passes in front of the target at contact.
    layers=((x1,a),(x2,b))
    for x,img in (layers if reply else reversed(layers)):
        rad=37 if animal and img is b else 21
        pg.draw.ellipse(layer,(33,52,42),(x-rad,135,rad*2,7))
        layer.blit(img,img.get_rect(midbottom=(x,_GROUND)))
    # The bow rig still holds its nocked arrow through frame four.
    if motion=='shot' and 5<=f<=8 and (not landed or f<=impact):
        x=anchor+direction*(24+(f-5)*51)
        y=78+(f-5)*6
        pg.draw.line(layer,(247,217,160),(x-20*direction,y),(x,y),2)
        pg.draw.polygon(layer,(241,244,216),((x,y-4),(x+8*direction,y),(x,y+4)))
    if attack and landed and impact<=f<impact+5:
        x,y=(x1+10,90) if reply else (x2-(24 if animal else 11),101 if animal else 90)
        if contact:
            x,y=(_LEFT if reply else _RIGHT)+hit_x,hit_y
        for j in range(9):
            r=(f-impact+1)*(3+j%4)
            u,v=cos(j*2.4),sin(j*2.4)
            pg.draw.line(layer,(255,229-j*10,124),(x+int(u*r),y+int(v*r)),(x+int(u*(r+8)),y+int(v*(r+8))),2)
    scale=min(box.w/320,box.h/164)
    scene=pg.transform.scale(layer,(max(1,round(scale*320)),max(1,round(scale*164))))
    t.screen.blit(scene,scene.get_rect(center=box.center))


def animate(t,box,actors,motion,reply=False,landed=False,down=False,dead=False):
    if getattr(t,'_reduced_motion',False) or getattr(t,'reduced_motion',False):return
    rate = 21 if motion=='finish' else 32 if motion in ('overhead','pounce') else 40
    fall = 'die' if dead or motion == 'finish' else 'collapse'
    for frame in range(12):
        paint(t,box,actors,motion,frame,reply,landed,down,dead)
        t.pg.event.pump()
        t.pg.display.flip()
        t.clock.tick(round(8 / SECONDS[fall]) if down and not actors[2] and frame >= 4 else rate)


def recovery(t, box, actors, action='rise', *, player=False):
    """Play the actual change in posture while the encounter is open."""
    if (not actors or not box or (not player and actors[2]) or
            getattr(t, '_reduced_motion', False) or getattr(t, 'reduced_motion', False)):
        return
    cast = list(actors)
    index = 0 if player else 1
    for phase in range(8):
        cast[index] = replace(actors[index], pose=Pose(1 if player else -1, 0, action, phase))
        paint(t, box, cast)
        t.pg.event.pump()
        t.pg.display.flip()
        t.clock.tick(20 if action == 'beg' else round(8 / SECONDS[action]))
