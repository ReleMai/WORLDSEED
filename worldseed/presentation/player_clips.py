"""PixelLab actions for the original Wanderers. Unmatched kits stay articulated."""
from dataclasses import replace
from functools import lru_cache
import json

from worldseed.config import PACKAGE_ROOT
from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_tailoring import BOOTS, BREECHES, TUNICS
from .player_sprites import STARTER_BOOTS, STARTER_DYES, dyed, plate
from .material_finishes import color as tone

# Props drawn into an action must agree with the tool or weapon in play.
TOOLS = {'chop': 'core:felling_axe', 'mine': 'core:iron_pick',
         'fish': 'core:reed_rod', 'spear': 'core:fishing_spear',
         'saw': 'core:tensioned_timber_saw'}
WEAPONS = {'aim': 'core:short_bow', 'duel_shot': 'core:short_bow',
           'duel_swing': 'core:iron_sword', 'duel_thrust': 'core:iron_sword',
           'duel_overhead': 'core:iron_sword', 'parry': 'core:iron_sword',
           'draw_weapon': 'core:iron_sword', 'sheathe': 'core:iron_sword',
           'finishing_blow': 'core:iron_sword', 'axe_swing': 'core:stores_axe',
           'spear_thrust': 'core:wooden_spear', 'knife_stab': 'core:stone_knife'}
RESTING = {'dead': 'die', 'downed': 'collapse', 'sleep': 'lie_down'}


@lru_cache(maxsize=1)
def catalog():
    return json.loads((PACKAGE_ROOT / 'assets/player_clips.json').read_text(encoding='utf-8'))


def _layers(art):
    """Return only worn starter layers. None means the entire kit needs the rig."""
    look, gear, pose = art.look, art.gear, art.look.pose
    if look.material():
        # An item painted into the plate cannot carry an individual finish.
        return None
    if pose.at_target:
        # The standalone sawing, planing and weaving takes include furniture.
        return None
    if ((pose.phase < 0 and pose.action not in RESTING) or not look.player
            or look.resident or look.cargo or look.uniform
            or look.watch_torch or look.dune_mail or look.hair != 'swept'
            or look.skin != COLORS['sand'] or look.hair_color != COLORS['chestnut']
            or look.eyes != COLORS['hazel'] or look.facial_hair != 'none' or look.scar != 'none'
            or look.clothes in ('work_apron', 'potter_apron', 'runner_wrap')):
        return None
    if pose.implement != TOOLS.get(pose.action, ''):
        return None
    # The action carries a snapshot of the implement selected at command time.
    # In live play the same item is also in the character's hand.
    held = gear.get('hand')
    if pose.implement:
        if held and held != pose.implement:
            return None
    elif held != WEAPONS.get(pose.action):
        return None
    if set(gear) - {'shirt', 'legs', 'left_foot', 'right_foot', 'hand'}:
        return None
    layers = []
    if 'legs' in gear:
        if gear['legs'] != 'core:canvas_trousers':
            return None
        layers.append(('breeches', tone(look.material('legs'), BREECHES[art.style][3])))
    if (gear.get('left_foot') != gear.get('right_foot') or
            look.material('left_foot') != look.material('right_foot')):
        return None
    if 'left_foot' in gear:
        if gear['left_foot'] != STARTER_BOOTS[art.style]:
            return None
        layers.append(('boots', tone(look.material('left_foot'), BOOTS[art.style][3])))
    if 'shirt' in gear:
        if not art.starter_tunic:
            return None
        color = look.tunic
        if color == STARTER_DYES[art.style]:
            color = TUNICS[art.style][art.sex == 'female']
        layers.append(('tunic', tone(look.material('shirt'), color)))
    return layers


@lru_cache(maxsize=1)
def phase_index():
    from .clip_phases import phase_table, python_cells, specifications
    data = catalog()
    specs = specifications(data)
    return phase_table(specs, python_cells(specs), data['columns'])


def duel_frame(pg, look):
    """Only the side-on duel stage can show the unscaled sword arc."""
    from .player_sprites import Wardrobe
    actions = catalog().get('arena', {}).get(look.sex, ())
    pose = look.pose
    if pose.action not in actions or (pose.dx, pose.dy) != (1, 0):
        return None
    art = Wardrobe(pg, look)
    layers = _layers(art)
    if layers is None:
        return None
    return _paint(art, pose.phase % 12, actions.index(pose.action), 'arena', layers)


def action_frame(art):
    pose = art.look.pose
    layers = _layers(art)
    if layers is None:
        return None
    if pose.action == 'sprint':
        x, y = art.col, pose.phase % 8
        base = 'run_body'
    else:
        # Keep a completed fall on its final cell until the actor changes state.
        source = RESTING.get(pose.action, pose.action)
        frames = phase_index().get((art.sex, source, art.col))
        if not frames:
            return None
        if source in ('rise', 'wake'):
            # The get-up template begins on the floor. A blackout leaves
            # the actor kneeling, so push off from the actual last pose.
            anchor = None
            if pose.phase == 7:
                anchor = replace(pose, action='idle', phase=-1)
            elif source == 'rise' and pose.phase <= 2:
                anchor = replace(pose, action='collapse', phase=(7, 5, 4)[pose.phase])
            elif pose.phase == 0:
                anchor = replace(pose, action='sleep', phase=-1)
            if anchor:
                from .character_models import model_surface
                return model_surface(art.pg, replace(art.look, pose=anchor))
        y, x = frames[-1 if pose.action in RESTING else pose.phase % len(frames)]
        base = 'clips'
    return _paint(art, x, y, base, layers)


def _paint(art, x, y, base, layers):
    prefix = 'run_' if base == 'run_body' else base + '_'
    frame = plate(art.pg, art.sex, x, y, base).copy()
    for part, color in layers:
        frame.blit(dyed(art.pg, art.sex, x, y, prefix + part, color), (0, 0))
    return frame
