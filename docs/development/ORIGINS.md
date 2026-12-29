# Character creation and origins

## Controls

The graphical New World step keeps the title painting behind six scenario buttons. Each choice shows a scene, what the character starts with and a first task. Use the mouse or focus Scenario with the arrow keys, then press Left or Right. Workshop adds a Profession row with arrows. Tab advances and Escape returns to the previous step, retaining the draft. The Review page shows the chosen trade.

The two name fields have independent Roll buttons. World name offers 1,023 possible names and Character name offers 1,279. Type over a suggestion to replace it. Rolling a name cannot change the map seed, profession or appearance. The graphical seed field has its own Roll button. The text fallback offers a generated name as the editable default in each prompt.

## State ownership

- `worldseed/ui/new_world.py` owns the unsaved draft. `title_screen.py` uses the shared menu and navigation stack. `scenario_art.py` shows the chosen scenario using a second two-frame Landscape cache and the existing gallery. `title_theme.py` shares the title's button outline with other menus.
- The graphical Workshop draft defaults to Carpenter. Both creation flows pass a named `StartSelection.profession` through `app._open_world` to `Simulation(workshop_profession=...)` and `workshop_start.begin`. The selected Trade owns the station, tools, recipes, starting skills and contacts. Its household record and physical objects already persist. Nothing rerolls on load. Direct legacy launchers without a profession retain the `workshop.trade.v1` fallback. The seed still determines geography and town type.
- `creation_names.py` uses OS entropy for unsaved suggestions. It never consumes simulation RNG or alters an existing save.
- `systems/appearance.py` accepts existing five-key appearance dictionaries intact. New character dictionaries add `facial_hair`, `scar` and, for clothed scenarios, `clothes`. The existing state serializer and verifier share this validator. No save or generation version change. Older sprite-index defaults preserve the original hair cycle.
- Five tailored cuts cover Wilderness, Village, Workshop, Bandit and Capital. Naked and Afraid retains the existing base layer. These are cosmetic, with no protection or inventory value. Workshop and Bandit still receive actual gear from their authoritative starter kits. After camp creation the runner's livery takes the company's true colour. Other equipped clothing can cover the starting cut.
- The immutable `CharacterLook` keys the existing bounded render caches. Creation, world actors, HUD, inventory and the player's warrant use the saved look. The examination plate reflects the face without converting cosmetic scars into wounds. Hollow Crown now has its own held sword profile and guard art.

## Checks

`test_title_screen`, `test_ui_rc2.GraphicalStartupNavigationTests`, `test_dev90_workshop`, `test_character_models`, `test_dev79_gear`, `test_dev85_illustration`, `test_dev96_justice`, `test_actor_animation`, `test_frontier_visuals` and `test_dev21_mouse_ui` passed together in a bounded 77-test run. One previous run ended with process status -1 and no assertion. The verbose rerun with fault reporting passed.

Inspected generated 640×480 and 1280×720 previews with dummy SDL. The five workshops each completed a real first recipe through prepared street fixtures. An isolated fresh world on seed `copper` started an Alchemist instead of its legacy Blacksmith roll. Its station, starter pestle, recipe and custom appearance survived a save/reload. `tools/verify_save.py` passed. Full packaging and long campaign tests are separate from these checks.
