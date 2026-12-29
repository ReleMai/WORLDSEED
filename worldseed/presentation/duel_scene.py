"""Side view of a committed exchange. The scene has no simulation clock."""
from dataclasses import replace
from functools import lru_cache
from math import cos, sin

from .actor_poses import Pose
from .animal_models import animal_look, animal_surface, AnimalLook
from .character_models import model_surface, player_look, npc_look
from worldseed.systems.state import CreatureState


@lru_cache(maxsize=3)
def _grove(pg,night):
    art=pg.Surface((320,164))
    draw=pg.draw
    for y in range(120):
        ink=(23+y//5,38+y//3,60+y//3) if night else (91+y,135+y//2,137+y//4)
        draw.line(art,ink,(0,y),(320,y))
    draw.circle(art,(250,230,169) if not night else (192,218,229),(172,37),19)
    if night:draw.circle(art,(30,49,71),(180,32),16)
    for layer,ink in enumerate(((73,105,106),(50,82,84),(32,60,64),(21,45,49))):
        for x in range(-15,341,5+layer*4):
            y=int(60+layer*17+19*sin(x*.023+layer)+8*cos(x*.051))
            height=(x*131%29)+8+layer*5
            draw.rect(art,ink,(x,y,24,138-y))
            for k in range(3):
                top=y-height+height*k//4
                r=4+layer*2+k*2
                draw.polygon(art,ink,((x,top),(x-r,top+height//2+4),(x+r,top+height//2+4)))
    for x in (0,18,305,317):
        draw.polygon(art,(16,38,41),((x-4,0),(x+7,0),(x+5,92),(x+11,135),(x-9,135),(x-3,100)))
        for i in range(11):
            sign=1 if x<160 else -1
            y=i*6-10
            end=x+sign*(78-i*6+x%12)
            draw.line(art,(16,38,41),(x,y),(end,y-18),4)
            for j in range(x,end,sign*4):
                draw.circle(art,(16,38,41),(j,y-abs(x-j)//4-8),5+j%6)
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
    hero=replace(hero,gear=gear)
    animal=isinstance(target,CreatureState)
    foe=(animal_look(target) or AnimalLook('ash_hound',0,Pose())) if animal else npc_look(sim,target,target.uid)
    return hero,foe,animal,not 6<=sim.clock.minute//60%24<19


def paint(t,box,actors,motion='',frame=0,reply=False,landed=False,down=False,dead=False):
    pg=t.pg
    hero,foe,animal,night=actors
    layer=_grove(pg,night).copy()
    f=frame
    force=(0,-.04,-.06,.08,.54,1,1,.91,.72,.46,.18,0)[f]
    attack=motion and motion not in ('step','evade')
    swing=attack and motion!='shot'
    reaction='duel_hit' if landed else 'duel_evade'
    active=('duel_'+motion if motion!='step' else 'walk') if motion else 'idle'
    passive=reaction if attack and f>=4 else 'idle'
    left,right=(passive,active) if reply else (active,passive)
    if animal and reply and attack:right='pounce'
    if animal and down and f>=7:right='dead'
    if down and not motion:right='dead' if animal or dead else 'downed'
    if motion=='finish':
        left='duel_overhead'
        right='dead' if frame>=6 else 'downed'
    shift=int(force*(78 if swing else 14 if motion=='step' else 0))
    if motion=="finish":shift=round(102*min(1,frame/4,(12-frame)/3))
    recoil=round(max(0,force)*(9 if landed else 19)) if f>=5 and attack else 0
    x1=87-recoil if reply else 87+shift
    x2=231-shift if reply else 231+recoil
    def pose(dx,action):
        return Pose(dx,0,action,f if action!='idle' else -1)
    a=model_surface(pg,replace(hero,pose=pose(1,left)))
    b=replace(foe,pose=pose(-1,right))
    b=animal_surface(pg,b) if animal else model_surface(pg,b)
    # The striking hand passes in front of the target at contact.
    layers=((x1,a),(x2,b))
    for x,img in (layers if reply else reversed(layers)):
        rad=37 if animal and img is b else 21
        pg.draw.ellipse(layer,(33,52,42),(x-rad,135,rad*2,7))
        layer.blit(img,img.get_rect(midbottom=(x,140)))
    if motion=='shot' and 3<=f<=6:
        x=103+(f-3)*36
        pg.draw.line(layer,(247,217,160),(x-20,90),(x,90),2)
        pg.draw.polygon(layer,(241,244,216),((x,86),(x+8,90),(x,94)))
    if swing and 4<=f<=6 and motion in ('overhead','swing','pounce','finish'):
        direction=-1 if reply else 1
        anchor=x2 if reply else x1
        for j in range(3):
            points=[(anchor+direction*round((56-j*3)*cos(i/10)),90+round(57*sin(i/10))) for i in range(-18+6*(f-4),-4+6*(f-4))]
            pg.draw.lines(layer,(255-32*j,234-48*j,176-36*j),False,points,2)
    if attack and landed and 5<=f<=9:
        x,y=(x1+10,90) if reply else (x2-(24 if animal else 11),101 if animal else 90)
        for j in range(9):
            r=(f-4)*(3+j%4)
            u,v=cos(j*2.4),sin(j*2.4)
            pg.draw.line(layer,(255,229-j*10,124),(x+int(u*r),y+int(v*r)),(x+int(u*(r+8)),y+int(v*(r+8))),2)
    scale=min(box.w/320,box.h/164)
    scene=pg.transform.scale(layer,(max(1,round(scale*320)),max(1,round(scale*164))))
    t.screen.blit(scene,scene.get_rect(center=box.center))


def animate(t,box,actors,motion,reply=False,landed=False,down=False):
    if getattr(t,'reduced_motion',False):return
    for frame in range(12):
        paint(t,box,actors,motion,frame,reply,landed,down)
        t.pg.event.pump()
        t.pg.display.flip()
        t.clock.tick(21 if motion=='finish' else 32 if motion in ('overhead','pounce') else 40)
