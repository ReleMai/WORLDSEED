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
