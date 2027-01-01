"""Bounded duration adjustments for successfully committed player work.

Existing recipe/resource skill scaling remains with its owning system. Callers
can supply a skill only for work that does not already apply one. This module
has no simulation, rendering, RNG or persistence side effects.
"""
from __future__ import annotations


def player_design_minutes(sim, base_minutes):
    from worldseed.config import MINUTES_PER_ACTION
    from worldseed.systems.crafting import assembly_minutes
    adjust = getattr(sim, '_work_minutes', None)
    work = assembly_minutes(base_minutes)
    return max(MINUTES_PER_ACTION, adjust(work, skill='crafting') if callable(adjust) else work)


def player_recipe_minutes(sim, recipe, skill_level, work_bonus, batches=1):
    """Quote a work order with the same minimum and work modifiers as execution."""
    from worldseed.config import MINUTES_PER_ACTION
    from worldseed.systems.crafting import recipe_minutes
    if recipe.id == 'core:craft_split_sound_wood' and hasattr(sim, 'settlement_physicalization'):
        from worldseed.systems import yard_work
        work_bonus += yard_work.adjacent_bonus(sim)
    minutes = recipe_minutes(recipe, skill_level, work_bonus)
    from worldseed.systems.skills import recipe_bonus
    minutes = max(1, minutes * (100-recipe_bonus(sim,recipe))//100)
    adjust = getattr(sim, '_work_minutes', None)
    if callable(adjust):
        minutes = adjust(minutes, tool_qualities=tuple(recipe.tool_qualities))
    from worldseed.systems import workshop_perks
    return workshop_perks.minutes(sim,recipe.id,max(MINUTES_PER_ACTION,minutes),batches)


def adjusted_work_minutes(minutes: int, *, skill: int = 0, stamina: int = 100,
                          wound_severity: int = 0, tool_quality: int = 0,
                          rain: int = 0, wind_speed: int = 0) -> int:
    if minutes <= 1:
        return max(0, int(minutes))
    factor = 100 - min(25, max(0, int(skill)) * 3)
    factor += min(45, max(0, int(wound_severity)) // 5)
    factor += 15 if stamina < 25 else 7 if stamina < 50 else 0
    factor -= min(12, max(0, int(tool_quality)) * 2)
    factor += min(30, max(0, int(rain)) * 3)
    factor += min(10, max(0, int(wind_speed) - 30) // 7)
    factor = max(55, min(180, factor))
    return max(1, (int(minutes) * factor + 99) // 100)
