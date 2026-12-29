"""Physical volumes and the player's memory of the works inside them."""
from collections import Counter
from dataclasses import replace
from functools import lru_cache
import json

from worldseed.config import DATA_DIR
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.systems.state import BookState
from . import language_books

BOOK = "core:book"
TRADE = "core:trade_tongue"


@lru_cache(maxsize=1)
def anthology():
    rows = json.loads((DATA_DIR / "reading_stories.json").read_text(encoding="utf-8-sig"))
    return {row["id"]: row for row in rows}


def read_stories(state):
    catalog = anthology()
    return [(key, row["title"], row["author"], "\n\n".join((row["text"],*row.get("leaves",()))))
            for key in state.player_read_texts
            if (row := catalog.get(key))]


def text_key(book):
    # A copyist may change, sell or replace the binding. The lesson remains the same.
    if book.knowledge.startswith(("recipe:", "story:")):
        return book.knowledge
    return f"{book.knowledge}|{book.title}"


def edition_key(state, book):
    """Translations teach different words, even when the story is familiar."""
    code = language_books.code_for(book, anthology().get(book.knowledge), state)
    key = text_key(book)
    return key if code == TRADE else f"edition:{code}|{key}"


def has_read(state, book):
    return edition_key(state, book) in state.player_read_texts


def title(state, book):
    row = anthology().get(book.knowledge)
    if language_books.locked(state, book, row):
        return language_books.script(state,language_books.code_for(book,row,state),book.title)
    return book.title


def label(state, book):
    return ("Fully Read" if has_read(state, book) else "Unread") + " · " + title(state, book)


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
    code = language_books.edition(state,seed,uid,culture,primer=row.get("language"))
    state.books[uid] = BookState(uid, row["title"], row["author"], key,
                                 state.clock_minute, culture, owner, code)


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
    if state.reading_edition >= 3:
        return
    try:
        carried = sim.entities.get(sim.player_id, Inventory).count(BOOK)
    except (IndexError, KeyError):
        carried = 0
    if state.reading_edition == 0:
        known = set(state.player_knowledge) | {"recipe:" + r for r in state.player_discovered_recipes}
        # Earlier editions recorded the learned fact but no separate completion flag.
        for b in copies(state, "player", carried):
            if b.knowledge in known and text_key(b) not in state.player_read_texts:
                state.player_read_texts.append(text_key(b))
    bound = Counter(b.owner for b in state.books.values())
    def complete(owner, count, culture=""):
        for i in range(bound[owner], count):
            uid = "volume:" + owner + ":" + str(i)
            if uid in state.books:
                uid = state.uid("book")
            bind_story(state, sim.seed, uid, owner, culture)
    if state.reading_edition < 2:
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
        plan = state.interiors.get(store.interior_space_id)
        if (not town or not plan or plan.observed_objects or plan.explored_cells or plan.explored_detail
                or plan.observed_walls or not _untouched(state,store,plan)):
            continue
        if state.reading_edition < 2 and bound[owner] == 1 and "manual:" + store.uid not in copied:
            curate_shelf(sim,store,plan,protected)
        # Edition three changes only the language of unseen original stock.
        # A missing or moved volume is never replaced, even on a full shelf.
        if bound[owner] != store.items[BOOK]:
            continue
        for prefix in ("manual:", "anthology:"):
            book = state.books.get(prefix + store.uid)
            if (not book or book.owner != owner or book.condition != 100 or book.language_id != TRADE
                    or book.copied_from_uid or book.uid in copied or text_key(book) in protected):
                continue
            row = anthology().get(book.knowledge)
            if row and (book.title,book.author) != (row["title"],row["author"]):
                continue
            if not row and (not book.knowledge.startswith("recipe:") or book.author != "Local guild"):
                continue
            book.language_id = language_books.edition(state,sim.seed,book.uid,book.culture_id,
                                                      primer=row and row.get("language"))
    state.reading_edition = 3


def _untouched(state, store, plan):
    prop = state.properties.get(store.property_id)
    intel = state.casing_intel.get(store.property_id)
    return (store.profile_id == "core:archive_bookcase" and store.kind == "property"
            and store.owner != "player" and not store.picked and not store.pick_attempts
            and store.last_tampered_minute < 0 and store.condition == 100
            and prop and prop.owner_uid != "player" and plan.owner_uid != "player"
            and not (intel and (store.uid in intel.storage_notes or store.uid in intel.storage_uids)))


def curate_shelf(sim, store, plan, protected=()):
    """Select a work for an untouched single binding. No stock or UID changes."""
    state = sim.state
    book = state.books.get("manual:" + store.uid)
    if (not _untouched(state,store,plan) or store.items.get(BOOK) != 1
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
    book.language_id = language_books.edition(state,sim.seed,book.uid,book.culture_id,primer=row.get("language"))


def _resolve(sim, cmd):
    from . import language
    state = sim.state
    books = available(sim, cmd.shelf_uid)
    if not books:
        return None, ("Move within reach of a book in unlocked storage." if cmd.shelf_uid
                       else "You are not carrying a readable book.")
    book = (next((b for b in books if b.uid == cmd.book_uid), None) if cmd.book_uid else
            next((b for b in books if not has_read(state,b)), books[0]))
    if not book or book.condition <= 0:
        return None, "That volume is no longer available."
    row = anthology().get(book.knowledge)
    code = language_books.code_for(book,row,state)
    fluency = language.level(state, code)
    minimum = language_books.requirement(book,row,state)
    # Copies can share a story ID yet carry lessons in different tongues.
    if fluency < minimum:
        return None, (f"Requires {minimum}% {language.name(state,code)} · you know {fluency}%. "
                       "Try a beginner book, lessons or signs first.")
    if book.knowledge.startswith("recipe:") and book.knowledge[7:] not in sim.registry.recipes:
        return None, "The diagrams are incomplete."
    if book.knowledge.startswith("story:") and not row:
        return None, "The pages of this edition are missing."
    return book, ""


def plan_read(sim, cmd):
    """Pin an accessible copy and count every printed word before time passes."""
    from . import language, skills
    book, error = _resolve(sim, cmd)
    if error or cmd.keyword or has_read(sim.state, book):
        return cmd, 0, error
    body = passage(sim, book).replace(language_books.BREAK, " ")
    count = sum(1 for _ in language.TOKEN.finditer(body))
    code = language_books.code_for(book, anthology().get(book.knowledge), sim.state)
    pace = max(10, sim.state.player_literacy // 2 + 2 * skills.bonus(sim, "reading"))
    from .study_perks import genre
    from .talents import power
    pace += 3*power(sim.state,"reading","speed_"+genre(book,anthology().get(book.knowledge)))
    pace += 2*power(sim.state,"reading","shelf" if cmd.shelf_uid else "pack")
    if code!=TRADE:
        pace += 3*power(sim.state,"reading","foreign")
    pace = max(5, pace * (100 + language.level(sim.state, code)) // 200)
    return replace(cmd, book_uid=book.uid), max(1, (count + pace - 1) // pace), ""


def study(sim, cmd):
    """Commit once, after elapsed time. Recheck shelf, ownership and language."""
    from . import language, skills
    from .progression import award
    book, error = _resolve(sim, cmd)
    if error:
        return False, error
    state = sim.state
    row = anthology().get(book.knowledge)
    code = language_books.code_for(book,row,state)
    if cmd.keyword:
        if not cmd.book_uid or not has_read(state, book):
            return False, "Open this lesson first."
        return language_books.attempt(sim, book, row, cmd.keyword)
    if has_read(state, book):
        return True, "Fully read · Already learned"
    from .study_perks import genre
    from .talents import power
    kind = genre(book,row)
    threshold = 35-2*power(state,"reading","open_"+kind)
    if state.player_literacy < threshold:
        state.player_literacy += 2+power(state,"reading","try")
        return False, f"You practise reading. Literacy {state.player_literacy}% of {threshold}%."
    if code != TRADE:
        terms = (language_books.exercise(state,book,row)[1] if row and row.get("language") else
                 language_books.glosses(state,book,row,passage(sim,book)))
        count = language_books.learn_terms(sim, code, terms.values())
        state.player_read_texts.append(edition_key(state,book))
        words = f"{language.name(state,code)} {language.level(state,code)}% · {count} new words"
    else:
        words = ""
    if text_key(book) in state.player_read_texts:
        return True, "Fully read · " + words
    key = book.knowledge
    if key.startswith("recipe:"):
        recipe = sim.registry.recipes.get(key[7:])
        if recipe.id in state.player_discovered_recipes:
            notice = "Recipe already known"
        else:
            sim.crafting.record_recipe(recipe.id)
            notice = "Recipe learned · " + recipe.name
    elif key.startswith("story:"):
        skill = row.get("skill")
        if skill:
            level = state.player_skills.get(skill, 0)
            skills.award_rank(sim,skill)
            notice = skill.title() + (" +1" if level < 10 else " · Mastered")
        elif row.get("language"):
            notice = language_books.difficulty(row)
        else:
            notice = "Lore added to your journal"
            award(sim, 10, "scholarship")
    else:
        notice = "Already known"
        if key not in state.player_knowledge:
            state.player_knowledge.append(key)
            notice = "Learned · " + key.split(":")[-1].replace("_", " ").title()
    state.player_read_texts.append(text_key(book))
    state.player_literacy = min(100,state.player_literacy+power(state,"reading","write_"+kind))
    if kind=="story" and (rest:=power(state,"reading","rest")):
        from worldseed.entities.components import Vitals
        vitals = sim.entities.get(sim.player_id,Vitals)
        vitals.stamina = min(100,vitals.stamina+3*rest)
    if effort:=power(state,"scholarship","research_"+kind):
        skills.practice(sim,"scholarship",effort=effort)
    skills.practice(sim,"reading")
    award(sim, 20, "reading")
    return True, " · ".join(filter(None, ("Fully read", notice, words)))


def _source(sim, book, row):
    from worldseed.systems.reading_manuals import guide, ESSAYS
    if book.knowledge.startswith("recipe:"):
        recipe = sim.registry.recipes.get(book.knowledge[7:])
        return guide(sim.registry, recipe) if recipe else "The diagrams are incomplete."
    if row:
        return language_books.BREAK.join((row["text"],*row["leaves"]))
    return ESSAYS.get(book.knowledge, "A copyist has preserved a fragment of this study. In the margin, "
                      "in a finer hand, someone has written the subject again and added a small star.\n\n"
                      + book.knowledge.split(":")[-1].replace("_", " ").title())


def passage(sim, book):
    """Use the physical edition's language for both graphics and terminal readers."""
    row = anthology().get(book.knowledge)
    if row and row.get("language"):
        return language_books.exercise(sim.state,book,row)[0]
    body = _source(sim,book,row)
    if language_books.locked(sim.state,book,row):
        return language_books.script(sim.state,language_books.code_for(book,row,sim.state),body)
    return body
