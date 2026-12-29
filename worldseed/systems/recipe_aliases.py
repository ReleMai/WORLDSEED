"""Consolidate retired recipe identities on load. Item ids remain independent."""
ALIASES = {
    "core:beachgrass_fiber": "core:strip_fibrous_plants",
    "core:saltmarsh_grass_fiber": "core:strip_fibrous_plants",
    "core:eelgrass_fiber": "core:strip_fibrous_plants",
    "core:cordage": "core:reclaim_plant_fiber",
    "core:bark_cordage": "core:plant_cordage",
    "core:twist_prepared_fiber": "core:plant_cordage",
    "core:fiber_line": "core:twist_mixed_cord_line",
}


def _text_key(key):
    prefix, marker, rid = key.rpartition("recipe:")
    if not prefix or prefix.endswith("|"):
        return prefix + marker + ALIASES.get(rid, rid) if marker else key
    return key


def migrate(state):
    def canonical(ids):
        return list(dict.fromkeys(ALIASES.get(rid, rid) for rid in ids))
    state.player_discovered_recipes = canonical(state.player_discovered_recipes)
    state.player_unseen_recipes = canonical(state.player_unseen_recipes)
    for row in state.player_work_queue:
        if row["kind"] == "craft":
            row["id"] = ALIASES.get(row["id"], row["id"])
    for rows in (state.player_crafting_log, state.player_crafting_hints):
        for row in rows:
            if isinstance(row, dict) and row.get("recipe_id") in ALIASES:
                row["recipe_id"] = ALIASES[row["recipe_id"]]
            if isinstance(row, dict) and row.get("also_learned"):
                row["also_learned"] = [rid for rid in canonical(row["also_learned"]) if rid != row.get("recipe_id")]
    for order in state.player_commissions.values():
        order.recipe = ALIASES.get(order.recipe, order.recipe)
    for book in state.books.values():
        book.knowledge = _text_key(book.knowledge)
    state.player_read_texts = list(dict.fromkeys(map(_text_key, state.player_read_texts)))
    state.player_knowledge = list(dict.fromkeys(map(_text_key, state.player_knowledge)))
