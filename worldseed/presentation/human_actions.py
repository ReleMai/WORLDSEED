"""Cosmetic gestures selected from existing commands and visible actor state."""

CYCLES = {
    'shield_bash': .48, 'parry': .45, 'dodge': .52, 'brace': .70,
    'draw_weapon': .65, 'sheathe': .70, 'shield_block': .55,
    'wave': 1.25, 'handshake': 1.4, 'beg': 1.55, 'shiver': 1.2,
    'bleed': 1.0, 'crawl': 1.3, 'cheer': 1.5,
    'stagger': .83, 'axe_swing': .64, 'spear_thrust': .54,
    'knife_stab': .42, 'finishing_blow': .78,
}

_ACTIONS = {
    'ShieldBashCommand': 'shield_bash', 'ParryCommand': 'parry',
    'DodgeCommand': 'dodge', 'BraceCommand': 'brace',
    'ReadyWeaponCommand': 'draw_weapon', 'ClearReadyWeaponCommand': 'sheathe',
    'IntroduceNPCCommand': 'wave',
}

ARMED = frozenset(('shield_bash', 'shield_block', 'parry', 'brace', 'draw_weapon', 'dodge', 'stagger',
                   'sheathe', 'axe_swing', 'spear_thrust', 'knife_stab', 'finishing_blow'))


def attack_motion(item):
    from .character_weapons import PROFILES, HEAVY_TOOLS
    name = item.removeprefix('core:')
    family = PROFILES.get(name, HEAVY_TOOLS.get(name, ('',)))[0]
    if family == 'axe':
        return 'axe_swing'
    if family in ('spear', 'barb', 'jointed', 'trident'):
        return 'spear_thrust'
    if family == 'knife':
        return 'knife_stab'
    return 'strike'


def player_action(command, sim):
    kind = type(command).__name__
    if kind == 'CompanionCommand':
        return 'wave' if command.dismiss else 'handshake'
    state = getattr(sim, 'state', None)
    if kind == 'AttackCommand':
        return attack_motion(getattr(state, 'player_readied_weapon', ''))
    if kind == 'GuardCommand' and getattr(state, 'player_equipment', {}).get('offhand'):
        return 'shield_block'
    if kind == 'WaitCommand' and state:
        if any(w.get('bleeding', 0) > 0 for w in getattr(state, 'player_wounds', ())):
            return 'bleed'
        if hasattr(sim, 'entities') and hasattr(sim, 'player_id'):
            from worldseed.entities.components import Vitals
            vitals = sim.entities.get(sim.player_id, Vitals)
            if vitals and vitals.body_temp <= 25:
                return 'shiver'
    return _ACTIONS.get(kind)


def npc_action(sim, npc, task, activity, minute):
    if task.get('kind') == 'wait' and any(
            w.get('bleeding', 0) > 0 for w in getattr(npc, 'wounds', ())):
        return 'bleed'
    return {'beg': 'beg', 'celebrate': 'cheer', 'mourn': 'mourn',
            'greet': 'wave'}.get(task.get('action') or activity)


def reaction(sim, npc, activity, minute):
    """Visible reactions take precedence over an interrupted work order."""
    state = getattr(sim, 'state', None)
    if getattr(state, 'tactical_foe', ''):
        from worldseed.systems.aftermath import yielding
        if yielding(sim, npc):
            return 'beg'
    event = (activity or '').partition(' (')[0]
    if event == 'drinking ale':
        return 'drink'
    if event == 'socializing':
        return 'talk'
    if event == 'playing dice':
        # A tie has no winnings. A winner without a household can still
        # announce the win in earshot of the player.
        home = state.households.get(npc.family_uid)
        if home and any(row.get('kind') == 'dice_winnings' and row.get('member') == npc.uid
                        and 0 <= minute - row['minute'] < 3 for row in reversed(home.ledger)):
            return 'cheer'
        if any(row.uid == npc.uid and row.emoji == 'coin' and row.tone == 'normal'
               and row.until - row.duration <= minute < row.until
               for row in getattr(sim, 'heard_speech', ())):
            return 'cheer'
        return 'sit'


def mourners(current, state, minute, prefix='', *, indoor=False):
    """Only consider an adjacent body and relative admitted in the same frame."""
    if not getattr(state, 'graves', None):
        return
    from .actor_poses import Pose, heading
    from worldseed.systems.assault_response import connection
    from dataclasses import replace

    # Indoor software uses raw IDs for both people and bodies.
    raw = indoor and not prefix
    bodies = {}
    for key, (foot, look) in current.items():
        if not look or look.pose.action != 'dead' or not (raw or key.startswith(prefix + 'body:')):
            continue
        uid = key if raw else key.removeprefix(prefix + 'body:')
        grave = state.graves.get('grave:' + uid)
        if grave and 0 <= minute - grave.death_minute < 10 and (victim := state.npcs.get(uid)):
            bodies.setdefault(foot.cell, []).append((victim, foot))
    if not bodies:
        return
    for key, (foot, look) in current.items():
        if key == 'player' or not look or look.pose.action not in ('idle', 'wait', 'pray', 'talk', 'sit'):
            continue
        uid = key if raw else key.removeprefix(prefix + 'npc:')
        if not (raw or key.startswith(prefix + 'npc:')) or not (npc := state.npcs.get(uid)):
            continue
        x, y, z = foot.cell
        nearby = (row for i in range(x-1, x+2) for j in range(y-1, y+2)
                  for row in bodies.get((i, j, z), ()))
        for victim, other in nearby:
            dx, dy = other.x - foot.x, other.y - foot.y
            if dx*dx + dy*dy > 2.25 or connection(npc, victim) not in ('family', 'friend'):
                continue
            if indoor:
                from worldseed.systems.interior_state import UNIT
                from worldseed.systems.interiors import segment_clear
                presence = state.interior_actors.get(uid)
                plan = presence and state.interiors.get(presence.space_id)
                if not plan or not segment_clear(plan, (presence.x, presence.y),
                                                  (round(other.x*UNIT), round(other.y*UNIT)), radius=1):
                    continue
            current[key] = foot, replace(look, pose=Pose(*heading(dx,dy), 'mourn'))
            break
