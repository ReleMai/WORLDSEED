# Dev89 journal and construction

## Journal

The open book now owns its vellum pages, tab index, engraving, navigation and wax-seal close button. It scales with the viewport, with no floating title, frame, footer or resize control. Notes has the New note action. Editing, deletion, bookmarking and attaching an entry to the atlas keep their original command paths.

More turns to a typeset two-page opening. Ledger uses the same book for categories, entries and details. The seal and Escape return one level, preserving selection and page position. Left and Right change journal tabs. On a full opening they turn pages, as do the on-page arrows and Page Up or Page Down. Completed stories appear under Lore. The ordinary terminal console and its pager remain available.

- `ui/book_spread.py` owns the binding, page layout and shared reader. `draw_reader(term, title, text, page, subtitle=..., back=...)` draws one opening and returns the last zero-based spread index. The caller handles flipping and navigation. An opt-in `leaf_breaks=True` recognizes a standalone `[[leaf]]` in physical books. Player notes remain literal.
- `ui/lore_book.py`, `lore_entries.py`, `lore_journal.py` and `journal_pages.py` use the existing reading list, discovery-filtered ledger queries and reports. `ui/screens.box` returns unwrapped body text when width is None. The magic report prints material names and counts on paper. The journal no longer calls the leatherwork window controls.
- One binding and the last reader layout are cached per terminal. Active journal routes keep their own current text layout. No world generation, game RNG, clock advance or save-format changes are required. Existing field notes, bookmarks and reading history remain authoritative.

## Exterior construction

The graphical Build route opens an illustrated catalogue instead of the house carousel. All shows 48 plans in this content set. The type tabs filter 32 ordinary structures, five pier modules, ten cabin styles and one farm plot. Green checks indicate available supplies. Legality of the chosen site is still checked by the simulation.

Select a plan for its actual materials, time, description and effects. The arrow keys move selection, Tab cycles groups and Page Up or Page Down changes the grid page. Choose build site opens a compass on the same screen. Click a direction or use the arrows and Enter. Farm uses a tilling tool on the ground underfoot. Home and port cards open their designers. Choosing a pier component starts its designer with that component selected. Escape returns one level. Existing interior furnishing, blueprint deposits and terminal construction remain separate.

- `app._building_menu`, `ui/build_catalog.py` and `ui/build_draw.py` use the live registry, inventory and existing Build and Till commands. Home and port placement continue through `ui/home_designer.py`. Thumbnail sources follow in-world fixture artwork and the asset registry. At most 128 scaled plan images are retained.
- Both routes use `NavigationStack`. No new global controls or persistent fields were added.

## Validation

The bounded focused run passed 52 tests across `test_dev89_menus`, `test_dev78_journal`, `test_dev88_gear`, the journal navigation test in `test_ui_rc2`, `test_dev86_design`, `test_dev88_ports`, `test_homestead_panels`, `test_homestead_art` and `test_survival_construction`. New checks cover report navigation, ledger discovery, manuscript reflow, all catalogue artwork, cancellation, real material and time costs, tilling and mouse selection of a port component.

Disposable save copies were replayed at 640 × 480 in software and 1280 × 800 on native OpenGL. The supplied character was indoors, so the exterior preview used a temporary outdoor presence in memory. The command tests use a prepared outdoor clearing. These are targeted checks, without a full release run.
