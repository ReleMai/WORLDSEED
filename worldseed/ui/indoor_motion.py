"""Draw the last authorized indoor step between ticks. Never predict a future step."""
from dataclasses import dataclass, replace
from math import hypot

from worldseed.config import REALTIME_SECONDS_PER_GAME_MINUTE
from worldseed.systems.illumination import indoor_actor_visible, indoor_sources, interior_ambient
from worldseed.systems.interiors import segment_clear, floor_voids, _expanded_obstacles, _visible
from worldseed.systems.interior_state import ACTOR_RADIUS, UNIT


@dataclass
class Stride:
    end: tuple
    minute: int
    corners: tuple
    start: float = 0.
    path: tuple = ()
    length: float = 0.
    travel: float = 0.
    phase: int = 0
    heading: tuple = (0,1)

    def follow(self, previous, now, plan):
        # Consume the same corner(s) the fixed tick just passed. A straight
        # chord between the endpoints could slice through a table.
        if self.minute != previous.minute + 1:
            return
        points = [previous.end]
        for point in previous.corners:
            if point == self.end or (self.corners and point == self.corners[0]):
                break
            points.append(point)
        points.append(self.end)
        edges = list(zip(points, points[1:]))
        length = sum(hypot(b[0]-a[0], b[1]-a[1]) for a, b in edges)
        if not 0 < length <= UNIT + 8:
            return
        voids = _expanded_obstacles(floor_voids(plan), ACTOR_RADIUS)
        if all(segment_clear(plan, a, b) and _visible(a, b, voids) for a, b in edges):
            self.path, self.length, self.start = tuple(edges), length, now
            self.travel = (previous.travel+length) % (1.35*UNIT)

    def point(self, now):
        distance = max(0., now-self.start) * UNIT / REALTIME_SECONDS_PER_GAME_MINUTE
        if distance < self.length:
            from worldseed.presentation.actor_poses import heading
            self.phase = int(((self.travel-self.length+distance)/(1.35*UNIT) % 1)*8)
            for a, b in self.path:
                dx, dy = b[0]-a[0], b[1]-a[1]
                step = hypot(dx, dy)
                if distance < step:
                    self.heading = heading(dx,dy)
                    return round(a[0]+dx*distance/step), round(a[1]+dy*distance/step)
                distance -= step
        self.path = ()
        self.length = 0.
        return self.end


def sample(term, sim, plan, player, admitted, now, *, skip=()):
    """Retain only visible NPCs on this floor. Never move the player or a corpse."""
    key = id(sim.state), plan.uid
    prior = getattr(term, "_indoor_strides", {}) if getattr(term, "_stride_key", None) == key else {}
    minute = getattr(sim.clock, 'minute', 720)
    active = getattr(sim.state, 'interior_actors', {})
    current, drawn = {}, {}
    ambient = None
    if not getattr(term, "_reduced_motion", False):
        for uid in admitted:
            actor = active.get(uid)
            if uid == "player" or not actor or actor.space_id != plan.uid or uid in skip:
                continue
            end = actor.x, actor.y
            old = prior.get(uid)
            if old and old.end == end:
                stride = old
                stride.minute = minute
                stride.corners = tuple(map(tuple, actor.waypoints[:4]))
            else:
                stride = Stride(end, minute, tuple(map(tuple, actor.waypoints[:4])))
                if old:
                    stride.follow(old, now, plan)
            current[uid] = stride
            if not stride.path:
                continue
            position = stride.point(now)
            if position == stride.end:
                continue
            if ambient is None:
                ambient = interior_ambient(getattr(sim, 'environment', None), minute, plan)
                sources = indoor_sources(plan,sim)
            if indoor_actor_visible(plan, player.x, player.y, *position, minute, ambient_light=ambient,sources=sources):
                drawn[uid] = position
            else:
                stride.path = ()
    term._stride_key, term._indoor_strides = key, current
    return drawn


def software_actors(term, sim, plan, player, actors, now):
    drawn = sample(term, sim, plan, player, (k for k, _ in actors), now)
    term._indoor_redraw = bool(drawn)
    return [(k, replace(a, x=drawn[k][0], y=drawn[k][1]) if k in drawn else a) for k, a in actors]


def gpu_steps(term, ctx, commands, now):
    """Translate admitted upright sprites. Keep cursor masks on their drawn feet."""
    from .room_targets import regions
    from .speech_bubbles import active
    scene, sim = ctx["scene"], ctx["sim"]
    plan, camera = ctx["plan"], ctx["camera"]
    player = sim.interiors.player_presence()
    if not player or player.space_id != scene.space_id:
        return commands
    voices = {r.uid for r in active(sim, scene.space_id)}
    drawn = sample(term, sim, plan, player,
                   (a.uid[4:] for a in scene.actors if a.uid.startswith("npc:")), now, skip=voices)
    offsets = {}
    for uid, (x, y) in drawn.items():
        if not any(a <= x < c and b <= y < d for a, b, c, d in (tile.bounds for tile in scene.tiles)):
            continue
        actor = sim.state.interior_actors[uid]
        offsets["npc:"+uid] = ((x-actor.x)*camera.scale, (y-actor.y)*(camera.y_scale or camera.scale))
    if not offsets and not ctx.get("moving"):
        return commands
    if offsets:
        rows = list(commands)
        for i, cmd in enumerate(rows):
            kind, _, uid = cmd.visual_id.partition(":")
            if uid not in offsets or cmd.remembered:
                continue
            if kind == "interior-actor-contact":
                # A floor shadow is sight-clipped. Hide it during the stride
                # instead of projecting the old clip over another floor cell.
                rows[i] = replace(cmd, opacity=0.)
            elif kind == "interior-actor" and cmd.clip_rects == (cmd.bounds,):
                dx, dy = offsets[uid]
                a, b, c, d = cmd.bounds
                body = (a+dx, b+dy, c+dx, d+dy)
                rows[i] = replace(cmd, bounds=body, clip_rects=(body,))
                # The gait sampler sees only the next tick endpoint. Keep
                # animating for the entire projected stride, including turns.
                motion = term._local_motion
                look = getattr(motion,"looks",{}).get(cmd.visual_id)
                if look and motion.materials and look.pose.action not in ("dead","downed","sleep"):
                    from worldseed.presentation.actor_poses import Pose
                    stride = term._indoor_strides[uid[4:]]
                    pose = Pose(*stride.heading,"walk",stride.phase)
                    key,rev,pixels,w,h = motion.materials.character(replace(look,pose=pose))
                    rows[i] = replace(rows[i],texture_id=key,revision=rev,rgba=pixels,image_w=w,image_h=h)
        commands = tuple(rows)
        term._local_motion.settle = True
    ctx["moving"] = bool(offsets)
    ctx["object_regions"] = regions(term.pg, scene, commands, ctx["used"], camera)
    return commands
