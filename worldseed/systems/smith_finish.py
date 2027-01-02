"""Resolve a completed hot workpiece once, at the quenching trough."""
from array import array

from worldseed.core import daylight
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from . import arrows, gear_traits, pottery, skills, talents, workshop_perks


def grade_reference(purity, quality, fit, damage, skill, bonus, roll, rank, talent):
    """Match the integer units and boundaries in ws_smith_finish_v1."""
    base = (purity * 2 + quality * 3 + fit * 5) // 10
    # Even a master cannot buy back fractures with surplus skill points.
    grade = max(1, min(100, base + skill + bonus + roll - 5) - damage)
    chance = 0
    if rank >= 5 and talent and grade >= 70:
        chance = min(90, 12 + (rank - 5) * 8 + grade - 70 + talent * 2)
    return grade, chance


def grade(*row):
    fn = getattr(daylight.native(), "ws_smith_finish_v1", None)
    if not fn:
        return grade_reference(*row)
    return tuple(daylight._batch(fn, 2, array("i", row)))


def _roll(sim, pattern, material, purity, quality, fit, damage):
    state = sim.state
    bonus = (workshop_perks.rank_for(state, pattern.rid, "finish")
             + 2 * workshop_perks.rank_for(state, pattern.rid, "grade")
             + 3 * pottery.rank(state, pattern.iid))
    star = workshop_perks.NAMING.get(pattern.skill)
    talent = talents.power(state, pattern.skill, star[0]) if star else 0
    roll = hash_u64(sim.seed, "smith.finish.v1", pattern.rid, material, sim.clock.minute, sim.turn) % 11
    return grade(purity, quality, fit, damage, skills.bonus(sim, pattern.skill),
                 bonus, roll, talents.effective(state, pattern.skill), talent)


def _engrave(sim, piece, chance):
    """Keep rolled stats independent of the maker's right to name a piece."""
    mark = piece.components["gear"]
    draw = hash_u64(sim.seed, "smith.name.v1", piece.uid, piece.material, piece.base_item)
    mark["named"] = draw % 100 < chance
    piece.name = mark["base"]
    if mark["named"]:
        first = ("Amber", "Briar", "Cinder", "Dawn", "Morrow", "Thorn", "Storm", "Vale")
        last = (("guard", "watch", "haven", "ward") if sim.registry.items[piece.base_item].armor
                else ("song", "fall", "wake", "bite"))
        title = first[draw // 100 % len(first)] + last[draw // 800 % len(last)]
        piece.name = f"{title} · {piece.name}"
        piece.history.append(f"Named {title} at the final quench.")


def _components(sim, pattern, material, quality, result, fittings):
    components = {"crafting": {"quality_version": 1, "recipe_id": pattern.rid,
                               "material_quality": quality, "source": "refined"}}
    head = {"material": material, "quality": result, "condition": 100}
    design = sim.registry.designs.get(pattern.rid)
    if not design:
        components["body"] = head
    else:
        from .smithing import STOCK
        head["input_item"] = next(k for k, v in STOCK.items() if v == material)
        components[design.primary_component] = head
        # A newly quoted bill can differ from the parts paid at the anvil.
        for slot, iid in (fittings or pattern.fittings).items():
            option = design.components[slot][iid]
            components[slot] = {"input_item": iid, "material": option["material"],
                                "quality": sim.registry.items[iid].crafting_quality, "condition": 100}
    return components


def finish(sim, pattern, material, purity, quality, fit, damage, fittings=None):
    """The anvil already charged all inputs. Award the authored output count."""
    result, chance = _roll(sim, pattern, material, purity, quality, fit, damage)
    iid = arrows.product(pattern.iid, material.removeprefix("core:"))
    item = sim.registry.items[iid]
    inv = sim.entities.get(sim.player_id, Inventory)
    inv.add(iid, pattern.count)
    message = f"{item.name} ×{pattern.count} · Q{result}"
    recipe = sim.registry.recipes.get(pattern.rid)
    # Bulk components and arrowheads use the normal commodity/arrow stacks.
    if gear_traits.is_gear(item) or (recipe and recipe.material_quality):
        components = _components(sim, pattern, material, quality, result, fittings)
        notes = [f"Purity {purity}% · shape {fit}% · damage {damage}%"]
        for _ in range(pattern.count):
            piece = sim.artifacts.create(iid, "player", sim.clock.minute, quality_hint=result,
                                         material_override=material, components_override=components,
                                         process_notes=notes, origin="craft")
            if "gear" in piece.components:
                _engrave(sim, piece, chance)
                if pattern.count == 1:
                    effects = sim.artifacts.describe_effects(piece)
                    stat = {"Tools": "tool", "Armor": "armor", "Weapons": "damage"}[pattern.tab]
                    message = (gear_traits.craft_notice(piece) or
                               f"{piece.name} · {piece.components['gear']['rarity']} · Q{result}")
                    message += f" · {stat} {effects[stat + '_percent']}% · life {effects['durability_percent']}%"
    pottery.record(sim.state, iid)
    if recipe:
        workshop_perks.after_order(sim, recipe)
    skills.practice(sim, pattern.skill, 8)
    skills.practice(sim, "smithing", 3)
    return message
