"""Pose describes the picture, never an input or simulation instruction."""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import hypot

from worldseed.systems.trauma import blackout, impairment
from .fall_motion import SECONDS as FALL_SECONDS


@dataclass(frozen=True, slots=True)
class Pose:
    dx: int = 0
    dy: int = 1
    action: str = 'idle'
    phase: int = -1  # planted stance or one of eight stride phases
    implement: str = ''
    at_target: bool = False  # Work directly on a world fixture or tree, without a second stand.
    material: str = ''
    seated: bool = False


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
    wounds = getattr(actor, prefix+'wounds', ())
    if blackout(wounds, minute):
        return Pose(*facing, 'downed')
    if activity in ('sleeping', 'resting'):
        return Pose(*facing, 'sleep')
    loss = impairment(wounds, 'legs') if wounds else 0
    default = 'crawl' if loss >= 50 else 'limp' if loss >= 25 else 'idle'
    if player:
        if getattr(actor, 'player_guarding', False):
            return Pose(*facing, 'guard')
        if getattr(actor, 'player_aim_target', ''):
            return Pose(*facing, 'aim')
        stance = getattr(actor, 'player_hunting_stance', 'normal')
        return Pose(*facing, 'guard' if stance == 'aggressive' else
                    stance if stance in ('stalk', 'crouch') else default)
    task = next(iter(getattr(actor, 'tasks', ())), {})
    if activity == 'working' or task.get('kind') == 'activity':
        return Pose(*facing, 'work')
    if getattr(actor, 'goal', '') in ('fight', 'attack', 'defend'):
        return Pose(*facing, 'guard')
    return Pose(*facing, default)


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
        action = pose.action if pose.action in ('crouch', 'stalk', 'guard', 'aim', 'limp', 'crawl') else (
            'sprint' if sprint or measured_run else 'walk')
        stride = {'sprint': 1.94, 'stalk': 1.05, 'crouch': .9, 'limp': .96, 'crawl': .8}.get(action, 1.35)
        # Grid-only animals can advance a whole cell per discrete turn.
        progress = (self.distance + distance/stride) % 1.
        return Step(foot, heading(dx, dy), progress, now, action, not player and distance >= .95)


class Gait:
    """Bounded to current, visible actors. Drop tracks on any space change."""
    def __init__(self):
        self.rows = {}
        self.space = None
        self.transitions = {}
        self.resting = {}

    def sample(self, space, actors, now, sprint=False):
        previous = self.rows if space == self.space else {}
        tracks = {}
        transitions = {}
        resting = {}
        for uid, foot, pose, player in actors:
            old = previous.get(uid)
            step = old and old.next(foot, pose, now, sprint=player and sprint, player=player)
            tracks[uid] = step or Step(foot, (pose.dx, pose.dy), 0., -1., 'idle')
            if pose.action in ('downed', 'dead', 'sleep'):
                resting[uid] = pose.action
            elif uid not in self.resting and uid not in self.transitions:
                continue
            elif step is not old:
                # Once the actor departs, gait takes precedence over getting up.
                continue
            was = uid
            if pose.action == 'dead' and not old:
                # Remains and short-lived render copies have distinct IDs.
                was = uid.replace('body:', 'npc:', 1).replace('fallen:', '', 1)
                if uid.startswith('actor:fallen:player:'):
                    was = 'actor:gpu-viewer'
            if was in previous and 'creature:' not in uid:
                prior = self.resting.get(was)
                if pose.action == 'dead' and prior not in ('dead', 'sleep'):
                    start = now - (3 * FALL_SECONDS['die'] / 8 if prior == 'downed' else 0)
                    transitions[uid] = ('die', start)
                elif pose.action == 'downed' and prior != 'downed':
                    transitions[uid] = ('collapse', now)
                elif pose.action == 'sleep' and not prior:
                    transitions[uid] = ('lie_down', now)
                elif prior in ('downed', 'sleep') and uid not in resting:
                    transitions[uid] = ('rise' if prior == 'downed' else 'wake', now)
                elif uid in self.transitions and prior == resting.get(uid):
                    action, start = self.transitions[uid]
                    if 0 <= now-start < FALL_SECONDS[action]:
                        transitions[uid] = (action, start)
        self.space, self.rows = space, tracks
        self.transitions, self.resting = transitions, resting

    def pose(self, uid, original, now, *, keep_heading=False):
        from .work_motion import active_pose
        step = self.rows.get(uid)
        if uid in self.transitions:
            action, start = self.transitions[uid]
            phase = int(8 * (now - start) / FALL_SECONDS[action])
            if 0 <= phase < 8:
                return Pose(original.dx, original.dy, action, phase)
            del self.transitions[uid]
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
        if keep_heading and step.action != 'idle' and not original.at_target and original.action not in (
                'mayor_write', 'mayor_count', 'training_swing'):
            original = replace(original, dx=step.heading[0], dy=step.heading[1])
        if original.action == 'crawl':
            return Pose(original.dx, original.dy, 'crawl', 4)
        return active_pose(uid,original,now)
