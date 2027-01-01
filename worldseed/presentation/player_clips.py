"""PixelLab actions for the original Wanderers. Unmatched kits stay articulated."""
from functools import lru_cache
import json

from worldseed.config import PACKAGE_ROOT
from worldseed.systems.appearance import APPEARANCE_COLORS as COLORS
from .character_tailoring import BOOTS, BREECHES, TUNICS
from .player_sprites import STARTER_BOOTS, STARTER_DYES, dyed, plate

# Props drawn into an action must agree with the tool or weapon in play.
TOOLS = {'chop': 'core:felling_axe', 'mine': 'core:iron_pick',
         'fish': 'core:reed_rod', 'spear': 'core:fishing_spear'}
WEAPONS = {'aim': 'core:short_bow', 'duel_shot': 'core:short_bow',
           'duel_swing': 'core:iron_sword', 'duel_thrust': 'core:iron_sword',
           'duel_overhead': 'core:iron_sword'}


@lru_cache(maxsize=1)
def catalog():
    return json.loads((PACKAGE_ROOT / 'assets/player_clips.json').read_text(encoding='utf-8'))


def _layers(art):
    """Return only worn starter layers. None means the entire kit needs the rig."""
    look, gear, pose = art.look, art.gear, art.look.pose
    if (pose.phase < 0 or not look.player or look.resident or look.cargo or look.uniform
            or look.watch_torch or look.dune_mail or look.hair != 'swept'
            or look.skin != COLORS['sand'] or look.hair_color != COLORS['chestnut']
            or look.eyes != COLORS['hazel'] or look.facial_hair != 'none' or look.scar != 'none'
            or look.clothes in ('work_apron', 'runner_wrap')):
        return None
    if pose.implement != TOOLS.get(pose.action, ''):
        return None
    weapon = WEAPONS.get(pose.action)
    if gear.get('hand') != weapon:
        return None
    if set(gear) - {'shirt', 'legs', 'left_foot', 'right_foot', 'hand'}:
        return None
    layers = []
    if 'legs' in gear:
        if gear['legs'] != 'core:canvas_trousers':
            return None
        layers.append(('breeches', BREECHES[art.style][3]))
    if gear.get('left_foot') != gear.get('right_foot'):
        return None
    if 'left_foot' in gear:
        if gear['left_foot'] != STARTER_BOOTS[art.style]:
            return None
        layers.append(('boots', BOOTS[art.style][3]))
    if 'shirt' in gear:
        if not art.starter_tunic:
            return None
        color = look.tunic
        if color == STARTER_DYES[art.style]:
            color = TUNICS[art.style][art.sex == 'female']
        layers.append(('tunic', color))
    return layers


def action_frame(art):
    pose = art.look.pose
    layers = _layers(art)
    if layers is None:
        return None
    if pose.action == 'sprint':
        x, y = art.col, pose.phase % 8
        base, prefix = 'run_body', 'run_'
    else:
        data = catalog()
        row = data[art.sex].get(pose.action, {}).get(str(art.col))
        if not row or str(art.col) in data['preview_only'][art.sex].get(pose.action, ()):
            return None
        first, count = row
        # The simulation owns these eight or twelve phases, even for six-frame clips.
        period = 12 if pose.action.startswith('duel_') else 8
        # The nine-frame prop clips contain an extra reference pose before
        # their eight painted frames. Do not flash an empty hand every loop.
        if count == 9:
            first, count = first + 1, 8
        cell = first + round((pose.phase % period) * (count - 1) / (period - 1))
        y, x = divmod(cell, data['columns'])
        base, prefix = 'clips', 'clips_'
    frame = plate(art.pg, art.sex, x, y, base).copy()
    for part, color in layers:
        frame.blit(dyed(art.pg, art.sex, x, y, prefix + part, color), (0, 0))
    return frame
