"""Small movements of admitted GPU sprites. Never expand a sight clip."""
from dataclasses import replace
from math import hypot, sin
from .actor_poses import Gait, Pose


def _smoke_texture():
    rgba = bytearray()
    for y in range(12):
        for x in range(12):
            distance = hypot(x-5.5, y-5.5)
            rgba.extend((181, 173, 156, int(100 * max(0., 1-distance/6)**2)))
    return bytes(rgba)


SMOKE = _smoke_texture()
STRIKE_SECONDS = .18


class LocalMotion:
    def __init__(self):
        self.travel = {}
        self.road_scale = 1.
        from .portal_art import DoorSwings
        self.doors = DoorSwings()
        self.gait = Gait()
        self.looks = {}
        self.materials = None
        self.settle = False
        self._world = None
        self._legacy_count = 0
        self._fallen = {}
        self.hp = None
        self.hit_until = -1
        self.attack_until = -1
        self.last_combat = None
        self.indices = ()
        self.stations = {}
        self.vents = ()
        self.dummies = {}
        self._animated = {}
        self._seen = None
        self._arrivals = {}

    def with_fallen(self, previous, snapshot, state):
        """Death is resolved before a frame can be presented. Keep only a
        last visible pose, briefly, while its original cell stays in sight.
        This is a draw-only copy, never an actor, target or loot authority.
        """
        from .worldspace_adapter import MAX_PREPARED_ACTORS, PreparedActor
        count = len(state.legacy)
        old_count, self._legacy_count = self._legacy_count, count
        world, self._world = self._world, id(state)
        if previous is None or world != self._world:
            self.gait = Gait()
            self.hp = self.last_combat = None
            self.hit_until = self.attack_until = -1
        if (previous is None or previous.interior or snapshot.interior or world != self._world
                or not 0 <= snapshot.minute-previous.minute <= 10):
            self._fallen.clear()
            return snapshot
        visible = snapshot.current_cells
        bodies = {a.uid.removeprefix('body:') for a in snapshot.actors if a.uid.startswith('body:')}
        self._fallen = {k:(until,row) for k,(until,row) in self._fallen.items()
                        if snapshot.minute < until and row.foot.cell in visible
                        and k.removeprefix('npc:') not in bodies}

        def remember(uid, foot, look):
            if look and foot.cell in visible:
                fallen = replace(look, pose=replace(look.pose,action='dead',phase=-1))
                row = PreparedActor('fallen:'+uid,'core:npc',foot,True,look=fallen)
                self._fallen[uid] = (snapshot.minute+10,row)

        if count > old_count:
            death = state.legacy[-1]
            if (death.x,death.y,death.z)==previous.viewer.cell:
                remember('player:'+str(count),previous.viewer,previous.viewer_look)
        for row in previous.actors:
            if not row.uid.startswith('npc:') or row.foot.cell not in visible:
                continue
            uid = row.uid.removeprefix('npc:')
            if uid in bodies:
                continue  # The real body already owns this cell and its death pose.
            npc = state.npcs.get(uid)
            if (npc and (not npc.alive or npc.hp <= 0) and uid not in state.interior_actors
                    and (npc.x,npc.y,npc.z)==row.foot.cell):
                remember(row.uid,row.foot,row.look)
        while len(self._fallen)>32:
            del self._fallen[next(iter(self._fallen))]
        limit = max(0,MAX_PREPARED_ACTORS-1-len(snapshot.actors))
        extras = tuple(row for _,row in self._fallen.values())[:limit]
        return replace(snapshot,actors=snapshot.actors+extras) if extras else snapshot

    def capture(self, snapshot, commands, hp, combat, now, *, materials=None, sprint=False,
                state=None, wall=None):
        self._animated.clear()
        inside = getattr(snapshot, 'interior_scene', None)
        if inside:
            current = {'interior-actor:'+a.uid:(a.foot,a.look) for a in inside.actors}
            self.viewer_id = 'interior-actor:player'
        else:
            current = {'actor:'+a.uid:(a.foot,a.look) for a in snapshot.actors
                       if a.authorized_visible and a.foot.cell in snapshot.current_cells}
            self.viewer_id = 'actor:gpu-viewer'
        if state is not None:
            from .human_actions import mourners
            prefix = 'interior-actor:' if inside else 'actor:'
            mourners(current, state, snapshot.minute, prefix, indoor=bool(inside))
        current[self.viewer_id] = snapshot.viewer, getattr(snapshot,'viewer_look',None)
        self.materials = materials
        self.doors.observe(commands,now)
        self.looks = {uid:look for uid,(_,look) in current.items()}
        from . import road_motion
        self.travel = {} if inside else road_motion.sample(
            self.travel, self.gait.rows, current, snapshot, now)
        if self.travel:
            self.road_scale = snapshot.camera.scale
            self.settle = True
        self.gait.sample(inside.space_id if inside else snapshot.viewer.z,
            ((uid, foot, look.pose, uid == self.viewer_id)
             for uid,(foot,look) in current.items() if look), now, sprint)
        if self.gait.transitions:
            self.settle = True
        # A hostile encounter pauses the weather/gait clock between turns.
        clock = now if wall is None else wall
        if self.hp is not None and hp < self.hp:
            self.hit_until = clock+.24
            self.settle = True
        if (self.hp is not None and combat and combat is not self.last_combat
                and combat.get('direction') == 'dealt' and combat.get('source') == 'Player'):
            self.attack_until = clock+STRIKE_SECONDS
            self.settle = True
        self.hp, self.last_combat = hp, combat
        self.dummies = {}
        if not inside:
            for prop in getattr(snapshot, 'objects', ()):
                if prop.content_id != 'core:training_dummy' or prop.foot.cell not in snapshot.current_cells:
                    continue
                x,y,z = prop.foot.cell
                for uid,(foot,look) in current.items():
                    if uid != self.viewer_id and (not look or look.pose.action != 'training_swing'):
                        continue
                    a,b,c = foot.cell
                    if z == c and abs(x-a)+abs(y-b) == 1:
                        self.dummies.setdefault('object:'+prop.uid, []).append((uid, x-a, y-b))
        from .station_motion import capture_stations
        self.stations = capture_stations(snapshot,current,self.viewer_id,state,commands)
        from .workshop_smoke import vents
        self.vents = vents(snapshot,commands)
        self.settle |= bool(self.vents)
        # Only fade in currently admitted sprites. The instant a sight gate closes,
        # discard the visual ID. Never retain an actor texture beyond visibility.
        admitted = {c.visual_id for c in commands if not c.remembered and
                    c.visual_id.startswith(("interior:", "interior-actor:npc:", "actor:npc:", "actor:creature:"))}
        self._arrivals = {k:t for k,t in self._arrivals.items() if k in admitted and 0 <= clock-t <= .18}
        if self._seen is not None:
            self._arrivals.update((k,clock) for k in admitted-self._seen)
        self._seen = admitted
        self.settle |= bool(self._arrivals)
        self.indices = tuple(i for i,c in enumerate(commands) if not c.remembered and
                             (c.visual_id.removeprefix('sun-shadow:cast:') in current
                              or c.visual_id in self._arrivals or i in self.stations or c.visual_id in self.dummies
                              or c.visual_id.startswith(("fire:","building-door:","interior-glow:"))))

    def _pose(self, uid, original, now, timed_pose, *, reduced=False, wall=None):
        if reduced:
            return timed_pose if uid == self.viewer_id and timed_pose is not None else original
        if uid in self.gait.transitions:
            return self.gait.pose(uid, original, now)
        if original.action in ('dead','downed'):
            return original
        trip = self.travel.get(uid)
        if trip and trip.start <= now < trip.start+trip.duration:
            if getattr(self.looks.get(uid),'ferry',False):
                return original
            fraction = (now-trip.start)/trip.duration
            return Pose(original.dx,original.dy,'walk',int(fraction*(1+len(trip.bends))*8)%8)
        if uid == self.viewer_id:
            if timed_pose is not None:
                return timed_pose
            if original.action == 'sleep':
                return original
            clock = now if wall is None else wall
            if clock < self.hit_until and clock >= self.attack_until:
                phase = max(0, min(7, int(8 * (1 - (self.hit_until-clock)/.24))))
                return Pose(original.dx, original.dy, 'stagger', phase)
            if clock < self.attack_until:
                from .human_actions import attack_motion
                fraction = 1 - (self.attack_until-clock)/STRIKE_SECONDS
                look = self.looks.get(uid)
                hand = dict(look.gear).get('hand', '') if look else ''
                return Pose(original.dx, original.dy, attack_motion(hand), max(0, min(7, int(fraction*8))))
        return self.gait.pose(uid,original,now,keep_heading=uid.startswith('interior-actor:'))

    def animate(self, commands, now, timed_pose: Pose | None = None, *, reduced=False,
                instant=None, wall=None, station=''):
        if not self.indices and not self.vents:
            return commands
        rows = list(commands)
        self.settle = False
        # An actor, its projected shadow and a practice target share one pose.
        # Keep only the last redraw, invalidated by every fresh scene capture.
        poses, materials = {}, {}
        previous, self._animated = self._animated, {}
        for i in self.indices:
            if i >= len(rows):
                continue
            c = rows[i]
            x,y,r,b = c.bounds
            if c.remembered:
                continue
            if reduced and c.visual_id.removeprefix('sun-shadow:cast:') != self.viewer_id:
                continue
            if i in self.stations and self.materials:
                from .station_motion import animated
                rows[i] = animated(self.materials,c,self.stations[i],now,station)
                # Streets already repaint on the weather cadence. Only an active
                # interior station needs to keep the indoor idle loop alive.
                self.settle |= rows[i] is not c and c.visual_id.startswith('interior:')
            elif c.visual_id in self.dummies:
                for uid,dx,dy in self.dummies[c.visual_id]:
                    if (look := self.looks.get(uid)) and self.materials:
                        pose = poses.get(uid)
                        if pose is None:
                            pose = poses[uid] = self._pose(uid, look.pose, now, timed_pose, reduced=reduced, wall=wall)
                        if pose.action == 'training_swing' and (pose.dx,pose.dy) == (dx,dy):
                            from .civic_art import dummy_material
                            key,rgba = dummy_material(self.materials.pg,(pose.phase-4)%8)
                            rows[i] = replace(c,texture_id=key,rgba=rgba)
                            self.settle = True
                            break
            elif c.visual_id.startswith("building-door:"):
                rows[i] = self.doors.animated(c,now,self.materials)
                self.settle |= rows[i] is not c
            elif c.visual_id.startswith("interior-glow:"):
                phase = now * 5.9 + i
                rows[i] = replace(c, opacity=c.opacity*(1. + .048*sin(phase) + .027*sin(phase*2.4)))
                self.settle = True
            elif c.visual_id.startswith("fire:"):
                from worldseed.presentation.gl_worldspace import MAX_COMMANDS, SpriteCommand
                phase = now*1.3 + i*.27
                flicker = .93 + .045*sin(phase*13) + .025*sin(phase*7)
                rows[i] = replace(c, opacity=c.opacity*flicker)
                if len(rows) >= MAX_COMMANDS or len(rows)-len(commands) >= 12:
                    continue
                age = phase % 1
                width = (r-x)*(.18+.28*age)
                left = (x+r-width)/2 + sin(phase*4)*width*.24
                top = b-(b-y)*(.45+.55*age)
                rows.append(SpriteCommand("smoke:"+c.visual_id,"local-smoke",1,SMOKE,12,12,
                                          (left,top,left+width,top+width),c.clip_rects,
                                          opacity=.65*sin(age*3.14159),sight_mask=c.sight_mask))
            else:
                # Pose and travel share the same admitted actor identity.
                uid = c.visual_id.removeprefix('sun-shadow:cast:')
                look = self.looks.get(uid)
                if look and self.materials is not None:
                    pose = poses.get(uid)
                    if pose is None:
                        if (instant and uid in instant and not reduced and timed_pose is None
                                and look.pose.action not in ('dead','downed','sleep','swim')):
                            pose = poses[uid] = instant[uid]
                        else:
                            pose = poses[uid] = self._pose(uid, look.pose, now, timed_pose, reduced=reduced, wall=wall)
                    if pose != look.pose:
                        cached = previous.get(i)
                        if cached and cached[0] is c and cached[1] == pose:
                            rows[i] = cached[2]
                        else:
                            if uid not in materials:
                                materials[uid] = self.materials.character(replace(look, pose=pose))
                            key, revision, rgba, width, height = materials[uid]
                            rows[i] = replace(c, texture_id=key, revision=revision, rgba=rgba,
                                              image_w=width, image_h=height)
                        self._animated[i] = c, pose, rows[i]
                        self.settle |= pose.phase >= 0 or pose.action=='strike'
                if not reduced and uid in self.travel:
                    dx,dy = self.travel[uid].offset(now)
                    if dx or dy:
                        from .gl_worldspace import translate_commands
                        rows[i] = translate_commands((rows[i],),dx*self.road_scale,
                                                     dy*self.road_scale,fixed_viewport=True)[0]
                        self.settle = True
                if not reduced and c.visual_id == self.viewer_id and (now if wall is None else wall) < self.hit_until:
                    rows[i] = replace(rows[i], opacity=c.opacity*.70)
                    self.settle = True
            if c.visual_id in self._arrivals and not reduced:
                elapsed = (now if wall is None else wall)-self._arrivals[c.visual_id]
                if 0 <= elapsed < .18:
                    t = elapsed/.18
                    rows[i] = replace(rows[i],opacity=rows[i].opacity*(.28+.72*t*t*(3-2*t)))
                    self.settle = True
        if self.vents and not reduced:
            from .workshop_smoke import append_smoke
            append_smoke(rows,self.vents,now)
            self.settle = True
        return tuple(rows)
