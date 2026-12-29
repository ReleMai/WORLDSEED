# Dev95 workshop orders and salvage

## Work in progress

- `CraftCommand` and `ComponentCraftCommand` reserve ingredients once. Inventory projects retain paid material mass, volume, artifact ownership and metal provenance. Products, quality, skill gains, XP and commission progress are granted at completion only.
- Use Esc or Pause during work, then select the unfinished row in the pack or workbench. Damage or combat also interrupts work. Resume rechecks required stations, tools and catalysts. Traveling and resting do not finish orders.
- `systems/craft_projects.py` owns reservation, remaining time and settlement. A job is keyed by recipe or component design, with at most 24 distinct jobs. Each job keeps its batch quantity and choices. Finishing a paused queued unit by hand consumes that queue unit once. Experimental discovery prototypes still use their existing separate resolution path.
- `Inventory.projects` shares the schema 3 state field `player_unfinished_crafts`. Old saves default to an empty mapping. Validation checks its shape and bounds. Unfinished rows are protected project records with the intended product sprite. They cannot be sold, dismantled, transferred or used as ingredients. Removing modded recipes or changing their costs can prevent resumption.

## Recipes

Reclaim Plant Fiber accepts two raw bundles or five small scraps, including mixed inputs. Twist Plant Cordage accepts any two brush or bark bundles or one prepared fiber bundle. Cord line and coastal grass processing also accept interchangeable inputs. The content audit checks tagged ingredient uses and rejects self-feeding recipes.

`systems/recipe_aliases.py` redirects seven retired recipes in learned and unseen lists, hints, logs, orders, books and reading records on load. Item IDs and the established NPC process identity remain intact.

## Salvage

- `SalvageCommand` gives regular recovery, rare finds, time costs and XP. Older reserved projects finish with a single action using the same attempt. The compatibility command and save readers remain for old sessions. There is no player-facing tabletop.
- `SalvageAllCommand` rechecks the reviewed inventory snapshot, protects equipped and readied gear and stops for combat or damage. Up to 256 copies from the original snapshot are processed per confirmation. Search narrows the order. Books are excluded by default. Keep/include filters last for the open workbench.
- Open Skills, Crafting, Salvaging, Salvage mastery to learn or refund perks. Existing points and perk IDs persist. Salvaging talents now affect regular recovery. Existing deterministic salvage and quality rolls remain in use.

## Verification

Bounded checks passed for compileall, 303 crafting and integration tests, 67 early-game and workshop tests and 20 packaging tests. Suites overlap. `tests/test_dev95_crafting.py` covers reservations, pause, reload, damage, queues, component requirements, filters, full XP, skill book navigation and aliases. A paused SQLite order passed `tools/verify_save.py`. Four 960 by 720 views were rendered with dummy SDL and inspected. Packaging checks require frontier scenes, fixtures and outlaw portraits. No full release suite was run.

## NPC catalog regeneration

The follow-up gate caught the recipe generator deriving a new carpenter job from the consolidated primitive recipe. `tools/build_crafting_economy.py` now keeps the existing `core:npc_tagged_twist_prepared_fiber` weaver job bound to `core:plant_cordage` and orders tagged jobs by stable process ID. Regeneration reproduces the checked-in process catalog without changing save data or runtime recipes. The parity check passed, along with 36 focused tests and the 321 tests in the nine remaining Windows smoke groups run locally.
