# Dev89 · Physical books

## What changed

Pack → Read or Reread and a reachable, unlocked shelf → Read open the shared journal binding. A stack offers titles with read status. Each guide pairs an original workshop anecdote with a facing page of live ingredients, tools, time, station and yield. Primers draw their vocabulary from the source culture. Read stories remain in Journal → Lore after disposal. Arrow keys and Page Up / Page Down turn pages. Escape returns to the prior list or pack.

- `reading_manuals.json` holds 337 individual marginal texts keyed by recipe. `reading_stories.json` holds 30 tales, five skill stories and ten language primers. Six short essays also cover the existing simulation-generated scholarly discoveries.
- `systems/reading.py` resolves physical copies, migration, literacy, language, skill, lore and recipe effects. `ReadBookCommand` accepts shelf and copy identifiers. Only a successful command returns a reading notice for the reader. Browsing alone awards nothing.
- Single-volume graphical transfers, sales and salvage can select an exact copy. Stack operations and quick batches consume read copies first, then stable UID order. Salvage consumes the binding at project start, records its title, and leaves the learned text alone. Storage and floor movement retain copy ownership. Market theft uses the same library transfer path as purchases.
- Existing `core:book` remains the mass, price and stock unit. The existing `BookState` carries physical identity. No second economy, new item ID, schema bump or geography change.

## Persistence and bounds

Optional `player_read_texts` records a unique work key, shared across copies. The verifier checks type and uniqueness. Recipes and stories use their stable IDs. Other scholar works use fact plus title. The optional `reading_edition` flag guards a single legacy pass. Prior saves lacked read flags. The migration counts an already-known lesson in a carried book as read, even when it might have been learned independently. Unnamed carried or stored stock receives titles. Selected undisturbed, occupied settlement shelves with room receive one additional founding volume, booked through the physical goods transfer. Empty shelves stay empty.

New shelves draw on the same bounded endowment. RNG domains are `reading.selection.v1`, `reading.translation` and `reading.shelf.v1`. No per-tick work. The catalogue is cached and copy lookups filter existing named books when a book stack is present. No region or NPC creation. A given settlement contains a subset and may have duplicates. Literacy and foreign-script gates remain. A language primer gives its one-time reward in the edition first studied.

## Evidence

Bounded local checks passed for `tests.test_dev89_books`, the Dev88 homes tests, salvage system/tabletop/panel, Dev74 inventory and merchant trade, storage UI and inventory browser. Tests cover every manuscript and recipe, exact copy movement, consumed projects, rewards across duplicate bindings, old saves, read-only browsing, navigation and pagination. A disposable Dev88 city copy loaded with 304 books including a known Compound Botanical Tonic guide, and migrated to 396 physical copies across 151 titles. Rereading retained the existing lesson. A checkpoint passed `tools/verify_save.py`. Pack, guide and primer screenshots were inspected at 1100 × 700. These are targeted checks, without a long campaign or exhaustive release run.
