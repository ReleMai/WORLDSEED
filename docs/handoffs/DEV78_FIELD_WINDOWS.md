# Dev78 · The village journal

## Playing on Windows

- Open **WORLDSEED Launcher.exe**. Continue follows the displayed save. Play opens character creation, saved worlds and game options through the main menu. Check for updates reads successful main-branch Windows builds.
- Right-click a town board. Page through pinned work orders, village remarks and the price list. Select a contract for its terms. Jobs are funded by the existing commissions system. The signed remarks are flavor text chosen per settlement and day in the `board-voices` random domain.
- Choose **Buy**, **Sell** or **Barter** at the market. Search and sort work within each list. Select **Enter Stalk** for odds on reachable goods. **Steal** opens a separate confirmation for one item. A witnessed theft can still transfer the item and raise local crime heat. A fumble leaves the goods on the stall. Moving away, changing cover or losing stock can invalidate a quote.
- Introduce yourself, then try **Lessons**, **Jobs** and **Ask about the area**. The current answer comes first. Follow the highlighted terms or use the replies. A worker can teach one eligible skill, piece of knowledge or recipe per game day. Trade, age, actual expertise, your prior knowledge, trust and local heat affect what is offered. The person must still be in reach. Lessons consume 15, 20 or 25 game minutes, respectively.
- Use **Health** for Anatomy, Nutrition and Gear, or select **Gear** directly above the toolbar. Click a body part to inspect wounds, bleeding, scars and care. Review meal history and nutrient reserves or use equipment controls to wear, remove, ready or lower items. Temperature units are under **World → Options & help → Game & interface options**, the settings shortcut or main menu Options.
- Open **World → Map, places & lore journal → Lore journal** for chapter tabs, notes and bookmarks. Attach entries to an explored cell. Switch on **Detailed** in the map to see resources, trees and dated wildlife sightings.
- Ordinary graphical gameplay windows share the active clock. WASD moves while reading. Text entry keeps those keys for typing. Clicking exposed world or HUD space closes the active route stack and passes that click to the world with fresh visibility checks. Esc backs up one route. Pause, focus loss and combat keep their own holds. A conversation can hold a nearby speaker while other people move. Aiming uses **T** to steady, leaving **A** available for left.

## Ownership and compatibility

`ui/live_panels.py` uses the existing session frame, realtime driver, movement callback and one retained world surface. The next clean world frame consumes a forwarded pointer event once. Windows use the existing terminal widgets, navigation stack and action commands. The text backend retains its paged fallbacks. `character_sheet.py` draws from the same body, meal and equipment data used by actions. `temperature.py` formats local and atlas temperatures. Only the local display preference changes.

`systems/mentoring.py` computes offers without a grant. `LessonCommand` validates reach and recomputes eligibility on execution. A skill lesson adds one rank up to the teacher and trust caps. Lore uses existing knowledge, and demonstrated patterns enter Crafting through the same recipe record as experimentation. No practice item is created. The existing player relationship map stores one optional `lesson_day` integer per teacher. Existing saves have no prior lesson by default. Replies use the bounded conversation notebook. There is no new geography or save schema version.

- [Eight-direction animals, room lighting, doors and furnishings](DEV78_ART.md)
- [Door queues, workyards, detection and theft](DEV78_VILLAGE.md)
- [Journal, map memory and target revalidation](DEV78_JOURNAL.md)

## Development validation

- Compilation and bounded test groups included 35 Dev78 checks, 56 desktop checks, 85 conversation and navigation checks, 37 trade and launcher checks and an 84-test graphics and session group. Groups overlap. Three optional EGL tests skipped on Windows. The native WGL path ran on an RTX 4060 Ti.
- On a staged Ravenhaven save copy, actual SDL events opened Health, moved left while time advanced, switched to Gear with an outside click and opened a visible ground cell's context menu with an outside right-click. A hidden tile correctly supplied no menu. A second copy confirmed the market review returned a single-item command and Vera's lesson raised Trading from 0 to 1. The saved copy passed `tools/verify_save.py`. Journal persistence, NPC replay and animal coverage are detailed in the linked reports.
- This was targeted development testing. A combined test process hit its deadline during repeated world creation and a separate large Windows SDL run aborted. The affected groups passed in fresh, bounded processes. The full RC14 hardening suite and long economic soaks remain separate release checks. Reopen the journal to see newly acquired records. Old saves start recording wildlife sightings as the player explores.
- The original presentation test expected the removed shadow to allocate a surface. The updated regression checks the exact panel, inset and header geometry and requires direct painting without shadow allocation or blitting.
