"""A short, anonymous bearing for footsteps just beyond sight."""
from math import atan2, pi
from itertools import islice

from worldseed.core.daylight import hearing


def sources(sim, snapshot, radius):
    if snapshot.interior:
        plan, ear = sim.interiors.current_plan(), sim.interiors.player_presence()
        if not plan or not ear:
            return
        seen = {actor.uid for actor in snapshot.interior_scene.actors}
        from worldseed.systems.illumination import segment_clear
        for uid,a in islice(sim.interiors.actors_in_space(plan.uid),64):
            if uid != 'player' and uid in sim.state.npcs and sim.state.npcs[uid].alive:
                muffled = not segment_clear(plan,ear.x,ear.y,a.x,a.y)
                yield uid, (a.x//250,a.y//250), (a.x-ear.x)/1000, (a.y-ear.y)/1000, 'npc:'+uid in seen, muffled
        return
    p = sim.player_pos
    seen = {actor.uid for actor in snapshot.actors if actor.authorized_visible}
    beasts = sim.state.creatures.near_rect(p.x-radius,p.y-radius,p.x+radius,p.y+radius,p.z)
    locals_ = sim.npcs.nearby_npcs(p,radius)
    for kind, group in (('creature:',beasts),('npc:',locals_)):
        for a in islice(group,32):
            if a.hp > 0 and a.uid not in sim.state.interior_actors and a.z == p.z:
                yield kind+a.uid, (a.x,a.y), a.x-p.x, a.y-p.y, kind+a.uid in seen, False


def listen(owner, sim, snapshot):
    now = owner.pg.time.get_ticks()
    identity = id(sim), getattr(snapshot.interior_scene,'space_id',''), sim.player_pos.z
    scope, stamp, positions, hint = getattr(owner,'_movement_sound',(None,0,{},None))
    if scope != identity:
        positions, hint, stamp = {}, None, -1000
    if now-stamp >= 160:
        radius = 9 + min(12,sim.state.player_skills.get('listening',0))
        fresh, moving = {}, []
        for key, pos, dx, dy, visible, muffled in sources(sim,snapshot,radius):
            fresh[key] = pos
            if visible or positions.get(key,pos)==pos:
                continue
            moving.append((round(dx*dx+dy*dy), radius*2//3 if muffled else radius, dx,dy))
        audible = hearing([(d,r) for d,r,_,_ in moving])
        closest = min((row for row,ok in zip(moving,audible) if ok),default=None)
        if closest and (hint is None or now >= hint[1]):
            d,_,dx,dy = closest
            bearing = round(atan2(dy,dx)*4/pi)%8
            direct = ('E','SE','S','SW','W','NW','N','NE')[bearing]
            hint = direct, now+1250
            if getattr(owner,'_local_sound',None):
                owner._local_sound.play('wood1' if snapshot.interior else 'earth2',.42/(1+d*.009),
                                        dx=max(-3,min(3,dx)),interval=.8)
        owner._movement_sound = identity, now, fresh, hint
    if hint and now < hint[1]:
        return 'Footsteps  ·  '+hint[0]
