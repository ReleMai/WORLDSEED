"""Initial contents for already furnished settlement rooms and readable manuals."""
from dataclasses import replace

from worldseed.core.rng import hash_u64
from worldseed.systems.interior_state import InteriorPile
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.state import BookState

# Small domestic possessions. Bulk commercial stores, freight, pantry and
# workshop stock are allocated separately by PropertyStorageSystem.
SUPPLIES = {
    "wardrobe": ("woven_cloth", "linen_shirt", "quilted_jerkin", "leather_glove", "walking_boot", "felt_cap"),
    "household_chest": ("soap", "plant_cordage", "bone_needle", "woven_cloth", "bone_ring", "stone_knife"),
    "pantry_cabinet": ("carrot", "turnip", "bread", "dried_meat", "bean_crispbread", "hearth_root_stew"),
    "inn_barrel": ("clean_water", "small_ale"),
    "armory_locker": ("leather_bracers", "crafted_helmet", "stone_knife", "crafted_sword", "patched_jerkin"),
    "tool_chest": ("stone_hammer", "bone_awl", "stone_axe", "rope", "riveted_work_gloves"),
    "supply_crate": ("fiber", "plant_cordage", "wood"),
    "grain_bin": ("wheat", "flour", "wheat_seed"),
    "medicine_cabinet": ("herbal_tonic", "soap", "medicinal_herb"),
    "tabletop": ("bread", "carrot", "parchment", "soap"),
}
# These are small samples in the existing once-only household allocation.
# Sale orders, purses, evidence and workshop production have separate owners.
SAMPLES = {
    "armor_rack": ("crafted_helmet","leather_bracers"), "weapon_rack": ("crafted_sword",),
    "armory_locker": ("quilted_jerkin","stone_knife"),
}
WORKROOM = {
    "brewery": ("wheat","small_ale"), "pottery": ("clay_lump","kiln_grog"),
    "clinic": ("linen_compress","dosing_cup"),
    "bakery": ("flour","wheat"), "mill": ("wheat","wheat_seed"),
    "weavery": ("spun_yarn","woven_cloth"), "butcher": ("dried_meat","meat"),
    "inn": ("bread","small_ale"), "market": ("woven_cloth","soap"),
}
SUBJECTS = {
    "barn": ("husbandry", "farming"), "smithy": ("metalworking",),
    "clinic": ("medicine",), "fishery": ("fishery",), "inn": ("brewing", "cooking"),
    "watchhouse": ("hunting",), "barracks": ("hunting",), "workshop": ("woodcraft",),
    "mill": ("milling",), "tannery": ("leatherwork",), "residence": ("textiles", "cooking", "baking"),
    "shrine": ("medicine", "scholarship"), "brewery": ("brewing",), "bakery": ("baking",),
    "market": ("textiles", "pottery", "leatherwork"), "weavery": ("textiles",),
}


def _shelve(sim, town, plan, store, choices=None):
    uid = "manual:" + store.uid
    if uid in sim.state.books or not store.items.get("core:book"):
        return choices
    if choices is None:
        categories = SUBJECTS.get(plan.function)
        choices = sorted(r.id for r in sim.registry.recipes.values()
                         if (not categories or r.category in categories) and not r.knowledge
                         and r.category != "misc_recovery" and r.outputs)
    if not choices:
        return choices
    rid = choices[hash_u64(sim.seed, "household-manual", uid) % len(choices)]
    from .language_books import edition
    recipe = sim.registry.recipes[rid]
    sim.state.books[uid] = BookState(
        uid, recipe.name + " · A practical guide", "Local guild", "recipe:" + rid,
        sim.state.clock_minute, town.culture_id, "container:" + store.uid,
        edition(sim.state,sim.seed,uid,town.culture_id),
    )
    return choices


def _place_loose(sim, plan, stores):
    """Leave a small find on a reachable apron, out of travel lanes and exits."""
    from worldseed.systems.interiors import position_clear, exit_reachable
    from worldseed.systems.npc_visits import standing_points
    table = {s.interior_furniture_uid for s in stores}
    exits = [p for _, p in sim.interiors.exits(plan)]
    for item in sorted(plan.furniture, key=lambda f: (f.uid not in table, f.uid)):
        for x, y in standing_points(item):
            if (any(abs(x-a) + abs(y-b) < 1600 for a, b in exits)
                    or any(stair.rect.contains(x, y) for stair in plan.stairs)
                    or not position_clear(plan, x, y) or not exit_reachable(plan, x, y)):
                continue
            choices = ("parchment", "fiber") if plan.function in {"archive", "school", "shrine"} else (
                "plant_cordage", "fiber", "stone_flake", "bark", "bone_needle")
            choices = WORKROOM.get(plan.function, choices)
            iid = "core:" + choices[hash_u64(sim.seed, "household-loose", plan.uid) % len(choices)]
            if iid in sim.registry.items:
                plan.piles.append(InteriorPile("remnant:" + plan.uid, x, y, {iid: 1}))
            return


def supply_floor(sim, plan, bindings):
    """A bounded one-time endowment of domestic goods for generated floors.

    Goods join the founding ledger then transfer to the exact storage fixture.
    A loaded or emptied fixture never independently requests a refill.
    """
    legacy_bar = plan.household_supplied and plan.function == "inn" and not plan.floor_index
    if (plan.household_supplied and not legacy_bar) or plan.layout_id == "core:modular_home":
        return
    prop = sim.state.properties.get(plan.building_id)
    if not prop or prop.owner_uid == "player" or plan.owner_uid == "player":
        return
    town = sim.state.settlements.get(prop.settlement_id)
    if not town or not getattr(sim, "seed", None):
        return
    plan.household_supplied = True
    goods = SettlementPhysicalGoodsSystem(sim.state, sim.registry)
    from worldseed.systems.interior_furnishing import furniture_base_piece
    from worldseed.systems.reading import bind_story, curate_shelf, founding_anthology
    shelves = {f.uid for f in plan.furniture if furniture_base_piece(f.piece_id) == "core:wall_shelf_piece"}
    stores = sorted((c for c in bindings.values() if c.kind == "property" and c.owner != "player"
                     and c.property_id == plan.building_id and c.interior_space_id == plan.uid),
                    key=lambda c: c.uid)
    manuals = None
    from .furniture_storage import storage_function
    by_fixture = {f.uid:furniture_base_piece(f.piece_id).removeprefix("core:").removesuffix("_piece") for f in plan.furniture}
    for store in stores:
        role = store.interior_furniture_uid.rsplit(":",1)[-1]
        if role in ("cashbox","market_stock","evidence"):
            continue
        kind = by_fixture.get(store.interior_furniture_uid,"")
        # Earlier generated inns bound this bar as a desk. Preserve the
        # paper and upgrade only the original, untouched paper-only counter.
        # A new bar, even after the player empties it, is never issued twice.
        bar = kind == "tavern_counter"
        if legacy_bar and (not bar or store.seeded_from_settlement or store.items != {"core:parchment": 1}):
            continue
        rule = storage_function("core:"+kind+"_piece") or {}
        samples = SAMPLES.get(role) or tuple(iid.removeprefix("core:") for iid in rule.get("supplies",()))
        if kind == "pantry_crate" or (kind=="house_chest" and plan.function in ("brewery","pottery","clinic")):
            samples = WORKROOM.get(plan.function, samples)
        profile = store.profile_id.removeprefix("core:")
        if store.picked or store.last_tampered_minute >= 0:
            continue
        had_book = bool(store.items.get("core:book"))
        if bar:
            store.seeded_from_settlement = True
        if samples:
            if store.items and not legacy_bar and profile != "archive_bookcase":
                continue
            preferred = samples
        elif profile == "archive_bookcase":
            preferred = ("book", "parchment") if store.interior_furniture_uid in shelves else ("parchment",)
        elif not store.items and profile in SUPPLIES:
            choices = SUPPLIES[profile]
            index = hash_u64(sim.seed, "household-effects", store.uid) % len(choices)
            preferred = (choices[index],)
            if (profile in {"wardrobe", "household_chest", "armory_locker", "tool_chest"}
                    and getattr(town,"founding_prosperity",0) >= 50):
                preferred += (choices[(index + 1) % len(choices)],)
        else:
            continue
        # Check combined capacity in allocation order. A second volume must
        # neither displace the first supplies nor require a second transfer.
        preview = replace(store, items=dict(store.items))
        batch = {}
        for key in preferred:
            iid = "core:" + key
            if iid in sim.registry.items and not preview.items.get(iid) and goods.container_fit(preview, iid):
                batch[iid] = preview.items[iid] = 1
        shelf = profile == "archive_bookcase" and store.interior_furniture_uid in shelves
        if shelf and had_book and any(b.owner == "container:"+store.uid for b in sim.state.books.values()):
            shelf = False  # Preserve named books deposited in old saves.
        story = ""
        if shelf and preview.items.get("core:book") and goods.container_fit(preview, "core:book"):
            story = founding_anthology(sim, store)
            if story:
                batch["core:book"] = batch.get("core:book", 0) + 1
        if batch:
            prior = set()
            for iid, count in batch.items():
                if iid not in town.stocks:
                    prior.add(iid)
                town.stocks[iid] = town.stocks.get(iid, 0) + count
            goods.stage_from_settlement(town, store, sim.state.clock_minute, items=batch,
                                        source_kind="household_effects", source_uid=plan.uid)
            for iid in prior:
                if not town.stocks[iid]:
                    del town.stocks[iid]
        if shelf:
            manuals = _shelve(sim, town, plan, store, manuals)
            if story:
                bind_story(sim.state, sim.seed, story, "container:" + store.uid, town.culture_id)
            if not had_book:
                curate_shelf(sim, store, plan)
    if not legacy_bar and not plan.piles and plan.version >= 5:
        _place_loose(sim, plan, stores)


def readable(sim, furniture_uid):
    """Resolve the physical shelf again at the moment of study."""
    store = sim.interiors.container_for_furniture(furniture_uid)
    if (not store or sim.state.containers.get("indoor-storage:"+store.uid) is not store
            or not sim.interiors.container_in_reach(store.uid)
            or sim.property_storage.blocks_actor(store, "player")):
        return ()
    count = store.items.get("core:book", 0)
    if count <= 0:
        return ()
    from worldseed.systems.reading import copies
    return tuple(copies(sim.state, "container:"+store.uid, count))


def trade_books(sim, town, count, *, buy, book_uid=""):
    """Keep named copies with the actual stack in multi-book trades."""
    library = sim.institutions.library_for_settlement(town.uid)
    owners = {town.uid, library.uid} if library else {town.uid}
    source = owners if buy else {"player"}
    from worldseed.systems.reading import bind_story, copies
    books = copies(sim.state, source, count, book_uid)
    if buy:
        for _ in range(count - len(books)):
            bind_story(sim.state, sim.seed, sim.state.uid("book"), "player", town.culture_id)
    for book in books[:count]:
        if buy:
            if library and book.uid in library.book_uids:
                library.book_uids.remove(book.uid)
            book.owner = "player"
        elif library and len(library.book_uids) < library.capacity:
            book.owner = library.uid
            if book.uid not in library.book_uids:
                library.book_uids.append(book.uid)
        else:
            book.owner = town.uid
