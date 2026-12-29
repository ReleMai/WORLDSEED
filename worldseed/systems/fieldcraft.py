"""Carcass yields and practice. A prime cut replaces its equivalent in bulk meat."""
from __future__ import annotations

from worldseed.systems.state import CarcassState
from . import progression

SKILLS = ('field_dressing', 'butchery')
SKINS = ('core:ringtail_pelt', 'core:lynx_pelt', 'core:drake_feathers', 'core:fresh_hide')


def carry_limit_kg(state):
    from .talents import power
    return 50+5*power(state,"field_dressing","carry")


def validate_fieldcraft(raw):
    xp = raw.get("player_processing_xp", {})
    if not isinstance(xp, dict) or any(k not in SKILLS or type(n) is not int or not 0 <= n < 300
                                       for k, n in xp.items()):
        yield "invalid carcass processing practice"
    last = raw.get("last_monster_night", -2)
    if type(last) is not int or last < -2 or last > int(raw.get('clock_minute', 0)) // 1440:
        yield "invalid night encounter date"
    row = raw.get("carried_carcass")
    if row is None:
        return
    try:
        c = CarcassState(**row)
        if (not isinstance(c.uid, str) or not c.uid or c.uid in raw.get("carcasses", {}) or
                not isinstance(c.species_id, str) or ':' not in c.species_id or c.deboned or
                any(type(v) is not int for v in (c.x, c.y, c.z, c.killed_minute, c.quality)) or
                not 0 <= c.quality <= 100 or not 0 <= c.killed_minute <= raw.get("clock_minute", 0) or
                not isinstance(c.harvested_parts, list) or not isinstance(c.embedded_items, dict) or
                any(type(q) is not int or q <= 0 for q in c.embedded_items.values()) or
                not isinstance(c.organ_damage, dict)):
            yield "invalid or duplicated carried carcass"
    except (TypeError, ValueError):
        yield "malformed carried carcass"


def body_mass(c, registry):
    sp = registry.species.get(c.species_id)
    if not sp:
        return 0
    # After jointing only the frame and connective tissue travel with the hunter.
    if c.butchered:
        grams = sum(registry.items[i].mass_g * n for i, n in sp.carcass.items()
                    if i in ('core:bone', 'core:sinew', 'core:marrow_bone'))
    else:
        grams = sp.mass_kg * 1000
    if c.skinned and not c.butchered:
        grams -= sum(registry.items[i].mass_g * n for i, n in sp.carcass.items() if i in SKINS)
    return max(100, grams) + sum(registry.items[i].mass_g * n for i, n in c.embedded_items.items()
                                if i in registry.items)


def practice_cost(level):
    return 30 + 15 * level


def practice(state, skill, amount):
    if skill not in SKILLS:
        return ''
    progression.earn(state, amount, skill)
    level = state.player_skills.get(skill, 0)
    if level >= 10:
        return ''
    xp = state.player_processing_xp.get(skill, 0) + amount
    while level < 10 and xp >= practice_cost(level):
        xp -= practice_cost(level)
        level += 1
    state.player_processing_xp[skill] = xp if level < 10 else 0
    if level > state.player_skills.get(skill, 0):
        state.player_skills[skill] = level
        return f'{skill.replace("_", " ").title()} advances to {level}.'
    return ''


def joint_cuts(outputs, quality, table_bonus, rank=lambda _:0):
    """Trade three half-kilo portions for a haunch, two for ribs or one for strips."""
    bulk = outputs.get('core:raw_game_meat', 0)
    if not (table_bonus or rank("field")) or not bulk:
        return
    if quality >= 75-2*rank("haunch") and bulk >= 3:
        outputs['core:game_haunch'] = 1
        bulk -= 3
    if quality >= 45-2*rank("rib") and bulk >= 2:
        outputs['core:game_ribs'] = 1
        bulk -= 2
    if quality >= 45-2*rank("loin") and bulk:
        outputs['core:loin_strips'] = 1
        bulk -= 1
    if bulk:
        outputs['core:raw_game_meat'] = bulk
    else:
        del outputs['core:raw_game_meat']
