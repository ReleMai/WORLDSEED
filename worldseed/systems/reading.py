"""Physical volumes and the player's memory of the works inside them."""
from collections import Counter
from functools import lru_cache
import json

from worldseed.config import DATA_DIR
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.systems.state import BookState

BOOK = "core:book"
TRADE = "core:trade_tongue"


@lru_cache(maxsize=1)
def anthology():
    rows = json.loads((DATA_DIR / "reading_stories.json").read_text(encoding="utf-8-sig"))
    return {row["id"]: row for row in rows}


def read_stories(state):
    catalog = anthology()
    return [(key, row["title"], row["author"], row["text"]) for key in state.player_read_texts
            if (row := catalog.get(key))]


def text_key(book):
    # A copyist may change, sell or replace the binding. The lesson remains the same.
    if book.knowledge.startswith(("recipe:", "story:")):
        return book.knowledge
    return f"{book.knowledge}|{book.title}"


def has_read(state, book):
    return text_key(book) in state.player_read_texts


def label(state, book):
    return ("Read" if has_read(state, book) else "Unread") + " · " + book.title


def copies(state, owner, count, first=""):
    """One order for all physical movements. Spent lessons leave the pack first."""
    if count <= 0:
        return []
    owners = {owner} if isinstance(owner, str) else owner
    rows = [b for b in state.books.values() if b.owner in owners]
    rows.sort(key=lambda b: (not has_read(state, b), b.uid))
    if first:
        rows.sort(key=lambda b: b.uid != first)
    return rows[:count]


def available(sim, shelf_uid=""):
    if shelf_uid:
        from worldseed.systems.household_goods import readable
        return readable(sim, shelf_uid)
    return copies(sim.state, "player", sim.entities.get(sim.player_id, Inventory).count(BOOK))


def market_owners(sim, town):
    library = sim.institutions.library_for_settlement(town.uid)
    return {town.uid, library.uid} if library else {town.uid}


def valid_transfer(sim, cmd):
    """A retained row may outlive the stock it quoted."""
    from worldseed.sim.commands import BuyCommand, StealContainerCommand, TakeFromContainerCommand
    if cmd.item_id != BOOK:
        return False
    if isinstance(cmd, BuyCommand):
        town = sim.state.settlements.get(cmd.settlement_id)
        rows = copies(sim.state, market_owners(sim, town), town.stocks.get(BOOK, 0)) if town else []
    elif isinstance(cmd, (StealContainerCommand, TakeFromContainerCommand)):
        store = sim._command_container(cmd.container_uid)
        rows = copies(sim.state, "container:"+store.uid, store.items.get(BOOK, 0)) if store else []
    else:
        rows = available(sim)
    return any(b.uid == cmd.book_uid for b in rows)


def bind_story(state, seed, uid, owner, culture=""):
    catalog = anthology()
    keys = tuple(catalog)
    key = keys[hash_u64(seed, "reading.selection.v1", uid) % len(keys)]
    row = catalog[key]
    if not culture and state.cultures:
        culture = sorted(state.cultures)[hash_u64(seed, "reading.translation", uid) % len(state.cultures)]
    state.books[uid] = BookState(uid, row["title"], row["author"], key,
                                 state.clock_minute, culture, owner, TRADE)


def add_anthology(sim, town, store, goods):
    """An additional founding volume on selected stocked, undisturbed shelves."""
    uid = "anthology:" + store.uid
    if (uid in sim.state.books or store.owner == "player" or store.picked
            or store.last_tampered_minute >= 0 or not store.items.get(BOOK)
            or store.profile_id != "core:archive_bookcase"
            or hash_u64(sim.seed, "reading.shelf.v1", store.uid) % 3 != 0
            or not goods.container_fit(store, BOOK)):
        return
    missing = BOOK not in town.stocks
    town.stocks[BOOK] = town.stocks.get(BOOK, 0) + 1
    goods.stage_from_settlement(town, store, sim.state.clock_minute, items={BOOK:1},
                                source_kind="household_effects", source_uid=store.interior_space_id)
    if missing:
        town.stocks.pop(BOOK, None)
    bind_story(sim.state, sim.seed, uid, "container:" + store.uid, town.culture_id)


def prepare_collection(sim):
    """Legacy copies get identities on load. Never resupply emptied or tampered shelves."""
    state = sim.state
    if state.reading_edition >= 2:
        return
    try:
        carried = sim.entities.get(sim.player_id, Inventory).count(BOOK)
    except (IndexError, KeyError):
        carried = 0
    if state.reading_edition == 0:
        known = set(state.player_knowledge) | {"recipe:" + r for r in state.player_discovered_recipes}
        # Earlier editions recorded the learned fact but no separate completion flag.
        for b in copies(state, "player", carried):
            if b.knowledge in known and not has_read(state, b):
                state.player_read_texts.append(text_key(b))
    bound = Counter(b.owner for b in state.books.values())
    def complete(owner, count, culture=""):
        for i in range(bound[owner], count):
            uid = "volume:" + owner + ":" + str(i)
            if uid in state.books:
                uid = state.uid("book")
            bind_story(state, sim.seed, uid, owner, culture)
    complete("player", carried)
    protected = {text_key(b) for b in state.books.values() if b.owner == "player"}
    protected.update(state.player_read_texts)
    if state.reading_edition == 0:
        protected.update(known)
    copied = {b.copied_from_uid for b in state.books.values() if b.copied_from_uid}
    for store in sorted((c for c in state.containers.values() if c.items.get(BOOK)), key=lambda c:c.uid):
        town = state.settlements.get(store.settlement_id)
        owner = "container:" + store.uid
        if not state.reading_edition:
            complete(owner, store.items[BOOK], town.culture_id if town else "")
        if town and bound[owner] == 1 and "manual:" + store.uid not in copied:
            plan = state.interiors.get(store.interior_space_id)
            if plan and not plan.observed_objects and not plan.explored_cells:
                curate_shelf(sim, store, plan, protected)
    state.reading_edition = 2


def curate_shelf(sim, store, plan, protected=()):
    """Select a work for an untouched single binding. No stock or UID changes."""
    state = sim.state
    book = state.books.get("manual:" + store.uid)
    prop = state.properties.get(store.property_id)
    intel = state.casing_intel.get(store.property_id)
    if (store.profile_id != "core:archive_bookcase" or store.kind != "property"
            or store.items.get(BOOK) != 1 or store.owner == "player" or store.picked
            or store.pick_attempts or store.last_tampered_minute >= 0 or store.condition < 100
            or not prop or prop.owner_uid == "player" or plan.owner_uid == "player"
            or (intel and (store.uid in intel.storage_notes or store.uid in intel.storage_uids))
            or not book or book.owner != "container:" + store.uid or book.author != "Local guild"
            or book.condition != 100 or book.copied_from_uid or not book.knowledge.startswith("recipe:")
            or text_key(book) in protected):
        return
    # Keep specialist collections mostly technical. Schools, inns and civic
    # archives favour reading for pleasure and work on the local language.
    civic = plan.function in {"school", "archive", "inn", "library", "shrine", "market"}
    manual_share = 0 if civic else 40 if plan.function == "residence" else 70
    if hash_u64(sim.seed, "reading.curation.v2", store.uid) % 100 < manual_share:
        return
    roll = hash_u64(sim.seed, "reading.kind.v2", store.uid) % 10
    kind = "language" if roll < (5 if civic else 2) else "skill" if roll >= 8 else "lore"
    works = [r for r in anthology().values() if
             ("language" if r.get("language") else "skill" if r.get("skill") else "lore") == kind]
    row = works[hash_u64(sim.seed, "reading.title.v2", store.uid) % len(works)]
    book.knowledge, book.author, book.title = row["id"], row["author"], row["title"]


def study(sim, cmd):
    state = sim.state
    books = available(sim, cmd.shelf_uid)
    if not books:
        return False, ("Move within reach of a book in unlocked storage." if cmd.shelf_uid
                       else "You are not carrying a readable book.")
    book = (next((b for b in books if b.uid == cmd.book_uid), None) if cmd.book_uid else
            next((b for b in books if not has_read(state,b)), books[0]))
    if not book or book.condition <= 0:
        return False, "That volume is no longer available."
    if has_read(state, book):
        return True, "Rereading · Already learned"
    language = book.language_id or book.culture_id or TRADE
    fluency = state.player_languages.get(language, 0)
    if language != TRADE and fluency < 70:
        gain = max(3, min(12, state.player_literacy // 10))
        state.player_languages[language] = min(100, fluency + gain)
        if state.player_languages[language] < 70:
            return False, f"You decipher fragments of {book.title}. Comprehension {fluency+gain}% of 70%."
    if state.player_literacy < 35:
        state.player_literacy += 2
        return False, f"You practise reading. Literacy {state.player_literacy}% of 35%."
    key = book.knowledge
    if key.startswith("recipe:"):
        recipe = sim.registry.recipes.get(key[7:])
        if recipe is None:
            return False, "The diagrams are incomplete."
        if recipe.id in state.player_discovered_recipes:
            notice = "Recipe already known"
        else:
            sim.crafting.record_recipe(recipe.id)
            notice = "Recipe learned · " + recipe.name
    elif key.startswith("story:"):
        row = anthology().get(key)
        if not row:
            return False, "The pages of this edition are missing."
        skill = row.get("skill")
        if skill:
            level = state.player_skills.get(skill, 0)
            state.player_skills[skill] = min(10, level + 1)
            notice = skill.title() + (" +1" if level < 10 else " · Mastered")
        elif row.get("language") and book.culture_id in state.cultures:
            code = book.culture_id
            level = state.player_languages.get(code, 0)
            state.player_languages[code] = min(100, level + 15)
            notice = f"{state.cultures[code].name} · {state.player_languages[code]}% fluency"
        else:
            notice = "Lore added to your journal"
    else:
        notice = "Already known"
        if key not in state.player_knowledge:
            state.player_knowledge.append(key)
            notice = "Learned · " + key.split(":")[-1].replace("_", " ").title()
    state.player_read_texts.append(text_key(book))
    return True, notice


def passage(sim, book):
    from worldseed.systems.reading_manuals import guide, ESSAYS
    if book.knowledge.startswith("recipe:"):
        recipe = sim.registry.recipes.get(book.knowledge[7:])
        return guide(sim.registry, recipe) if recipe else "The diagrams are incomplete."
    row = anthology().get(book.knowledge)
    if row:
        text = row["text"]
        culture = sim.state.cultures.get(book.culture_id)
        if row.get("language"):
            phrases = [f"{word}   ·   {meaning}" for word, meaning in row["phrases"].items()]
            text += "\n[[leaf]]\nIN THIS LESSON\n" + "\n".join(phrases)
            if culture and culture.lexicon:
                words = [f"{word}   ·   {meaning}" for meaning, word in sorted(culture.lexicon.items())]
                text += "\n\n" + culture.name.upper() + "   /   LOCAL WORDS\n" + "\n".join(words)
        return text
    return ESSAYS.get(book.knowledge, "A copyist has preserved a fragment of this study. In the margin, "
                      "in a finer hand, someone has written the subject again and added a small star.\n\n"
                      + book.knowledge.split(":")[-1].replace("_", " ").title())
