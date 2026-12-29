"""Shared bounded recognition modifiers for NPC sight, footsteps and theft."""
from worldseed.systems.illumination import Q, detection_scale
from worldseed.systems.talents import effective


def gear_bonus(state, registry):
    """Positive values shorten recognition range while stalking."""
    items = getattr(registry, "items", {})
    from .field_traits import ranks
    rank = ranks(state,"stealth")
    score = 0
    for slot, iid in state.player_equipment.items():
        item = items.get(iid)
        if not item or item.equip_slot != slot:
            continue
        if item.shield_type:
            score += rank("shield") - min(8, item.mass_g // 1000)
        elif item.material in {"core:iron","core:steel","core:bronze","core:copper"}:
            score += rank("metal") - 6
        elif iid in {"core:leather_hood","core:fur_lined_hood","core:bark_lined_forester_hood"}:
            score += 9 + rank("hood")
        elif item.material in {"core:leather","core:fiber"} and "clothing" in item.tags:
            score += rank("cloth") + (3 if item.mass_g < 2000 else -3)
    return max(-20, min(18, score))


def alertness(npc):
    """A normal untrained observer retains the profession's usual range."""
    skill = max(npc.skills.get(k,0) for k in ("hunting","perception","guard","stealth"))
    watchful = int("cautious" in npc.traits or "suspicious" in npc.traits)
    distracted = int(npc.hp < 40 or npc.rest >= 80 or npc.goal == "socialize")
    return min(3, (skill+2)//3 + watchful) - distracted


def recognition_scale(state, light, gear, cover=0):
    stalk = bool(state.player_stealth_mode) and state.player_hunting_stance != "aggressive"
    scale = detection_scale(light, stalk, effective(state,"stealth"))
    # detection_scale already includes the shared low stance. Applying a
    # second posture bonus masks the hood's effect at a guard's range edge.
    if stalk:
        from .field_traits import ranks
        rank = ranks(state,"stealth")
        bonus = 2 * rank("cover") if cover else 0
        if light < Q//3: bonus += 2 * rank("shadow")
        if light >= 2*Q//3: bonus += rank("glare")
        if not getattr(state,"player_equipment",{}).get("body"): bonus += rank("bare")
        if getattr(state,"player_wounds",()): bonus += rank("wounded")
        scale = scale * (100 - gear - min(40,bonus)) // 100
    if cover:
        scale = scale * (100 - cover) // 100
    return max(1, min(Q, scale))


def indoor_cover(plan, start, end):
    """Tall furnishings cut the ray. Low tables and counters obscure a crouched body."""
    from worldseed.systems.interiors import _segment_hits_rect
    from worldseed.systems.interior_furnishing import furniture_base_piece
    cover = 0
    for obj in plan.furniture:
        if not obj.solid or not _segment_hits_rect(start, end, obj.rect):
            continue
        piece = furniture_base_piece(obj.piece_id)
        if any(kind in piece for kind in ("wardrobe", "cupboard", "bookcase", "partition", "screen",
                                          "shelving", "bunk_bed", "oven", "cabinet")):
            return 100
        if any(kind in piece for kind in ("table","counter","desk","chest","stall","barrel","bench","bed")):
            cover = 35
    return cover


def natural_obstruction(resources, physical, cell, attribute):
    """Never realize a missing resource chunk from a sight or market preview."""
    read = getattr(resources, "prepared_feature_at", None)
    if not read:
        return getattr(resources, attribute)(cell) and not physical.clears_natural_feature(cell)
    feature = read(cell)
    if feature is None or feature.stage != "mature":
        return False
    definition = resources.registry.resources.get(feature.feature_id)
    return bool(definition and getattr(definition, attribute))


def outdoor_cover(physical, building, resources, cell):
    """Read only local materialized objects. Opaque walls were already tested."""
    lookup = getattr(physical, "piece_def_at", None)
    piece = lookup(cell) if lookup else None
    if piece and not piece.passable:
        if {"haystack","shed","tree"} & set(piece.tags):
            return 100
        return 30
    lookup = getattr(building, "structure_at", None)
    placed = lookup(cell) if lookup else None
    if placed:
        definition = building.registry.structures.get(placed.structure_id)
        if definition and not definition.passable:
            return 30
    lookup = getattr(resources, "prepared_feature_at", None)
    feature = lookup(cell) if lookup else None
    if feature and feature.stage == "mature":
        definition = resources.registry.resources.get(feature.feature_id)
        if definition and (definition.blocks_movement or {"reed","brush","shrub"} & set(definition.tags)):
            return 25
    return 0
