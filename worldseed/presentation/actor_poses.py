"""Pose describes the picture, never an input or simulation instruction."""
from __future__ import annotations

from dataclasses import dataclass
from math import hypot

from worldseed.systems.trauma import blackout


@dataclass(frozen=True, slots=True)
class Pose:
    dx: int = 0
    dy: int = 1
    action: str = 'idle'
    phase: int = -1  # planted stance or one of eight stride phases
    implement: str = ''


def heading(dx, dy):
    # Snap measured travel to the nearest of eight compass points.
    if not dx and not dy:
        return 0, 1
    x = 0 if abs(dx) < abs(dy)*.4142 else (1 if dx > 0 else -1)
    y = 0 if abs(dy) < abs(dx)*.4142 else (1 if dy > 0 else -1)
    return x, y


def posture(actor, minute, *, player=False, activity=''):
    prefix = 'player_' if player else ''
    facing = heading(getattr(actor, prefix+'facing_dx', 0), getattr(actor, prefix+'facing_dy', 1))
    if not player and (not getattr(actor, 'alive', True) or getattr(actor, 'hp', 1) <= 0):
        return Pose(*facing, 'dead')
    if blackout(getattr(actor, prefix+'wounds', ()), minute):
        return Pose(*facing, 'downed')
    if activity in ('sleeping', 'resting'):
        return Pose(*facing, 'sleep')
    if player:
        if getattr(actor, 'player_guarding', False):
            return Pose(*facing, 'guard')
        if getattr(actor, 'player_aim_target', ''):
            return Pose(*facing, 'aim')
        stance = getattr(actor, 'player_hunting_stance', 'normal')
        return Pose(*facing, 'guard' if stance == 'aggressive' else
                    stance if stance in ('stalk', 'crouch') else 'idle')
    task = next(iter(getattr(actor, 'tasks', ())), {})
    if activity == 'working' or task.get('kind') == 'activity':
        return Pose(*facing, 'work')
    if getattr(actor, 'goal', '') in ('fight', 'attack', 'defend'):
        return Pose(*facing, 'guard')
    return Pose(*facing)


@dataclass(frozen=True, slots=True)
class Step:
    foot: object
    heading: tuple[int, int]
    distance: float
    at: float
    action: str
    grid_step: bool = False

    def next(self, foot, pose, now, *, sprint=False, player=False):
        """Advance feet by actual travelled distance, never by input duration."""
        dx, dy = foot.x-self.foot.x, foot.y-self.foot.y
        distance = hypot(dx, dy)
        if not .001 < distance <= 1.5 or self.foot.z != foot.z:
            return self if distance <= .001 and self.foot.z == foot.z else None
        measured_run = not player and distance < .65 and distance > 2.7 * max(.04, now-self.at)
        action = pose.action if pose.action in ('crouch', 'stalk', 'guard', 'aim') else (
            'sprint' if sprint or measured_run else 'walk')
        stride = {'sprint': 1.94, 'stalk': 1.05, 'crouch': .9}.get(action, 1.35)
        # Grid-only animals can advance a whole cell per discrete turn.
        progress = (self.distance + distance/stride) % 1.
        return Step(foot, heading(dx, dy), progress, now, action, not player and distance >= .95)


class Gait:
    """Bounded to current, visible actors. Drop tracks on any space change."""
    def __init__(self):
        self.rows = {}
        self.space = None

    def sample(self, space, actors, now, sprint=False):
        previous = self.rows if space == self.space else {}
        tracks = {}
        for uid, foot, pose, player in actors:
            old = previous.get(uid)
            step = old and old.next(foot, pose, now, sprint=player and sprint, player=player)
            tracks[uid] = step or Step(foot, (pose.dx, pose.dy), 0., -1., 'idle')
        self.space, self.rows = space, tracks

    def pose(self, uid, original, now, *, keep_heading=False):
        from .work_motion import active_pose
        step = self.rows.get(uid)
        if not step or original.action in ('sleep', 'dead', 'downed'):
            return original
        if original.action == 'swim':
            if step.action != 'idle' and 0 <= now-step.at < .4:
                original = Pose(*step.heading,'swim')
            return active_pose(uid,original,now)
        # Tile-based animals move discretely. Play one short step as they
        # settle, without interpolating their position into an unseen cell.
        # Eight 50 ms poses match the idle compositor's 20 Hz cadence.
        if step.grid_step and 0 <= now-step.at < .4:
            return Pose(*step.heading,step.action,min(7,int((now-step.at)*20)))
        if 0 <= now-step.at < .14 and step.action != 'idle':
            return Pose(*step.heading, step.action, int(step.distance*8) % 8)
        if keep_heading and step.action != 'idle' and original.action not in (
                'mayor_write', 'mayor_count', 'training_swing'):
            original = Pose(*step.heading, original.action)
        return active_pose(uid,original,now)
