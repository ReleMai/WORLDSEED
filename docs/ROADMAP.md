# WORLDSEED roadmap

**Current source milestone · [Dev75 connected villages](handoffs/DEV75_CONNECTED_WORLD.md)**

Start with `PLAY_WORLDSEED_GPU.bat` in the extracted build or `python run_worldseed_gpu.py` in the source checkout. The [combined build notes](handoffs/DEV73_COMBINED_BUILD.md) cover the workbench, weather and validation. [Crafting discovery](handoffs/CRAFTING_WORKBENCH.md) and the [Dev72 survival, village and map changes](handoffs/DEV72_WEATHER_AND_VILLAGES.md) run together. The game still uses save schema 3.

**Next decision · What keeps an employed household fed through a lean month?** [Hiring and moves](handoffs/DEV75_EMPLOYMENT.md), [food and metabolism](handoffs/DEV75_NPC_METABOLISM.md) and [caravan orders](handoffs/DEV75_EXCHANGE.md) now run together. Trace the poorest households through water queues, ordinary working hours and shop payments. Compare against a second connected region before further tuning. Try [personal and market quests](handoffs/DEV75_QUESTS.md) and [hunting and processing](handoffs/DEV75_FIELDCRAFT.md) on the same visit.

## Previous milestone · [Dev74 living world](handoffs/DEV74_LIVING_WORLD.md)

| Phase | Dev74 implementation | Next evidence or extension |
| --- | --- | --- |
| Household economics and workshops | [Budgets](handoffs/DEV74_HOUSEHOLDS.md), paid market shifts, [order costs, sales and returns](handoffs/DEV74_WORKSHOPS.md) | Follow business hiring, capital purchases and household moves across reachable employers. |
| Movement | [Weighted routes, right of way and bounded retries](handoffs/DEV74_NAVIGATION.md) | Measure queues across a busy crossing and a damaged multi-town road. |
| Inventories | Search, ranking, carried loads, gear comparison, filtered transfers | Measure with large stores and determine how mixed-age stacks should split on transfer. |
| Injury and diet | [Wounds and treatment](handoffs/DEV74_TRAUMA.md), [digestion and exertion](handoffs/DEV74_NUTRITION.md) | Follow a long untreated injury, care and food supply together on a campaign save. |
| Development | [Funded infill and expeditions](handoffs/DEV74_GROWTH.md) | Verify a naturally founded daughter settlement and a new bakery in the same connected trial. |
| Knowledge | [Speaker reports, charts, journal and search](handoffs/DEV74_KNOWLEDGE.md) | Play through a merchant lead, a road closure, a stale report and a visit. |
| Presentation | Native GPU effects and optional local audio | Check the mix on speakers and headphones and profile dense smoke and rain. |
| Verification | Three extended village cohorts, separate market, injury, diet and growth experiments | Perform the manual Windows release gate before distributing a binary. |

## Refinement order

| Priority | Work | How to decide it is ready |
| --- | --- | --- |
| 1 · Village livelihoods | Replay Greenmarch, Mistbrook and Froststead through day 33. Show why a worker cannot make, sell or afford a meal. | Reconcile each missed meal against hunger, access, cash and stock. Verify viable orders resume when the actual constraint clears. See the [village test plan](#village-tests). |
| 2 · Crafting and survival | Start empty in the packaged game. Gather, experiment, compare two material choices, craft at a shared station and cook through a storm. | A new player can explain the price, time, tool and weather restrictions. Rejected orders leave supplies intact. An accepted order and its journal survive reload exactly once. |
| 3 · Map and travel | Plan a wet-weather trip, leave the active village and revisit it after saving. Test a new world and a copy of an older one. | Weather and contours respect discovery. Returning restores the same doors, crops, people and stock transfers. Compare wetness, temperature and fire availability on both sides of the load. |
| 4 · Windows performance | Measure the first settlement approach, repeated interior visits, a crowded pack, map zoom and weather at 1080p. | Record cold and warm timings separately. Recheck screen scaling, window switching and the performance targets in section 3 before expanding content. |

## What is working

| Area | Already in the game | Still to prove |
| --- | --- | --- |
| World and saves | [Worldgen 9 land cover](development/WORLDGEN_V9_NATURAL_LANDCOVER.md), prepared rivers and roads, exact exploration memory, [save retry](handoffs/EARLY_ACCESS_SAVE_RETRY_HANDOFF.md). Save schema 3 keeps older worlds on their recorded geography. | A multi-day trip, return home and reload on both a new world and a copy of an older save. |
| Survival and progression | Gathering, tool experiments, salvage, workstations, hunting, fishing, cooking, farming, wounds and [cabin access](handoffs/EARLY_ACCESS_CABIN_SAFETY_HANDOFF.md). | Whether players can sustain themselves, understand costs and recover without exploits. |
| Settlements | [Scheduled residents](handoffs/DEV59_NPC_SCHEDULES_HANDOFF.md), production, household storage, trade, dialogue, property and interiors. | Whether a player can follow one worker's output through a real village and understand a shortage. |
| Presentation | [Full GPU game and shared menus](handoffs/WORLDSEED_GPU_MAIN_GAME_INTEGRATION_2026-10-15.md), [Dev65 pause, speed and work feedback](handoffs/DEV65_GPU_RECOVERY_2026-10-22.md), [Dev66 rain and snow interception](handoffs/DEV66_GPU_PRECIPITATION_COVER.md). | Check HUD and map readability, focus, sustained performance and device recovery. Verify roof protection separately from visual canopy masking. |

The registry at this checkpoint loads **646 items, 347 recipes, 82 resources, 27 species, 12 fish and 10 crops**. Use those existing choices to test progression. This sequence updates the priorities in the [early access plan](development/EARLY_ACCESS_PYGAME_PLAN.md) and [renderer roadmap](development/WORLDSPACE_RENDERER_ART_WORLDGEN_ROADMAP_2026-10-14.md). Keep their technical guidance and historical measurements.

## 1 · First day and first reload

**Automated baseline passed.** The empty-start check passed on three seeds, the stance and time controls passed their pointer tests and a copy of a Dev64 save survived reload. The automated check harvests directly and supplies a rabbit carcass, so it cannot establish walking access, hunting difficulty or whether the UI teaches the loop.

**Dev68 completed a guided empty-pack route through the fourth morning.** The [stew reproduction](handoffs/DEV66_REFINEMENT_BASELINE.md#prepared-meals) now has [simulation checks](../tests/test_meal_portions.py) and a [menu-to-reload test](../tests/test_meal_ui.py). Repeat the route with unfamiliar players to judge discoverability.

| Playtest | What to observe |
| --- | --- |
| First five minutes | From an empty pack, find a harvestable resource, identify it, gather it and pause. Check the player can distinguish a world pause from time spent on work. |
| First tool | Make flakes and cordage. Discover and craft a knife or axe. Record every unexplained failure, missing material, station requirement or unexpected cost. Preserve undiscovered recipes. |
| Camp | Obtain food and safe water, make a fire, cook and eat. Check inventory, time and health feedback after each step. |
| Return | Save and quit, reload, then choose a next goal. Compare location, time, inventory, recipes, camp and exploration memory. |

Record build, seed, starting location, resolution, elapsed time, first point of confusion and any workaround. Try a forest, a shoreline and a settlement approach. The first day is ready when three unfamiliar players can finish the route unaided in 30–60 minutes, with no lost progress or forced restarts. Address failures in the following work units and repeat the affected steps.

## 2 · Survival systems and the UI that explains them

**Survival remains open for player testing.** [Three nights on the river and two at Mistbrook](handoffs/DEV68_EMPTY_PACK.md) exposed timing, reserve, fishing and permission issues. Dev69 verified an empty-pack axe and first harvest after reload, plus one predator start. Next, diagnose intermittent startup failures, test more hostile seeds and find a safe-water route without recipe hints. Keep Phase 2 open for independent players, physical window switching and a longer expedition.

| Order | Current behavior | Acceptance check |
| --- | --- | --- |
| 1. Meals | [Serving rules](../worldseed/systems/food.py) split batch totals, reject expired portions and preserve remainders. Cooking and eating use the same preview. | Cook a three-ingredient stew, eat once, reload and finish it. Both portions together match the preview. Test just before and at expiry, plus a legacy meal with no deadline. Browsing never spoils food. |
| 2. Water | [Water access](../worldseed/systems/water_access.py) unifies drinking, cooking and collection. It explains salt, illness risk, cookware, vessel and fire requirements. | Test coast, river, well and carried water. The same source gives consistent advice and outcomes. No double charge or free refill from an invalid source. |
| 3. Shelter and recovery | [Rest conditions](../worldseed/systems/recovery.py) explain temperature, protection, supplies and treatment. Neutral exposure tends toward a body temperature of 50. | Compare equivalent exposed and protected nights. Enter, store gear, rest, reload, retrieve it and leave safely. Explain any stalled recovery. |
| 4. Interaction | [Right-click actions](../worldseed/ui/world_actions.py), GPU tooltips, focus, Alt, nested pauses, pack and crafting feedback, construction quotes, health and trade navigation. | Test mouse and keyboard at 1280×720 and 1920×1080, resize and switch windows. No stuck walking, lost selection, clipped actions, accidental confirmation or time catch-up. |

**Combined workbench route.** In the persistent game, start with an empty pack and gather the materials yourself. In Discovery, add and remove a sample, follow a clue, then use View recipe. Compare Refined first and Recovered first on a multi-batch order. Verify whole pieces spent, usable units, grade and retained tools against the actual pack. Test a reserved fixture and an exposed campfire in heavy rain. Restore access, retry and check the result after reload. Repeat with a full pack and Windows display scaling. **M** compares materials in Recipes and opens the map in the world.

**Storm route.** Follow the weather layer to a river and back. Check that ground moisture and personal wetness are clearly distinguished. Compare a sheltered fire with an exposed one. Confirm drying and insulation respond to warmth and wind, and extra respiratory risk requires an actual airborne outbreak. Inspect the map repeatedly without advancing time or revealing unknown cells.

Keep Enter for actions, Tab for information and WASD for movement. Escape returns one level and preserves the parent row and scroll. Inspection must leave world state and discovery unchanged. Test a rejected command as well as a successful one for every change.

## 3 · A living village and a dependable build

<a id="village-tests"></a>
### Village tests

The [Dev72 comparisons](evidence/dev72/villages.json) recorded 9 village-days with a household food shortage out of 90, down from 58. Fourteen resident-days still had no meal. A morning stock check cannot tell us who ate or whether a delivery arrived on time.

1. **Greenmarch · test demand and profit.** The cook completed 14 batches by day 17. All 12 morning samples from days 19–30 each showed 5 grain crumbles, 7 crispbreads and 3 root stews. Each oven order has a target of 10. Replay from the same checkpoint with and without a player buying a prepared dish. Record the stock target, actual demand, input prices, output bid, treasury, available labor, storage space and station access at assignment. Follow sales through to consumption. Separate quoted margin from cash received.
2. **Mistbrook and Froststead · test purchasing power.** Mistbrook's healer and guard finished with 1 copper and food on hand or in transit. Froststead's lumberjack and priest ended with 3 copper against a 4-copper staple, both at maximum hunger. Trace wages, rent, food earmarked for delivery, pantry access and time to the next meal. Test whether a paid shift can cover two meals when timber buyers have enough stock. Explain shortages in the household or worker view using only information the player has learned.
3. **Repeat with travel.** Compare staying in town with leaving during a delivery and returning after rain. Reconcile carried cargo, market quantities, pantry contents, money and completed work before and after a reload. Count each delivery and batch once. Record days 31–33 separately to keep the first 30 days comparable.

### Travel and performance

1. **Follow one trade.** The [job lab](development/NPC_JOB_LAB.md) and [Greenmarch](handoffs/DEV71_VILLAGES_AND_LIGHT.md) both show workers supplying a carpenter through the market. Follow purchases beyond the market into another household. Block access or remove purchasing power. Explain the delay through observed activity and prices. Revisit after travel and reload. Account for every item, payment and labor slot once.
2. **Test a longer expedition.** Run wilderness, homestead and trading approaches over several game days. Check injury, combat, hunger, tool wear, route access and return trips. Preserve discovered cells and hidden actors across an old-save reload.
3. **Measure the Windows game.** Recheck [Dev69's first approach at (−65, −72)](handoffs/DEV69_EXPLORATION.md). That build spent about 18 of 19.97 seconds materializing a settlement. Measure the same route on the current source before changing scheduling. Prepare work in bounded steps ahead of arrival and compare stable plan IDs, doors and history after reload. Profile forest, camp, village, interior, open panels and a large save. Record hardware, resolution, frame times, input delay, save stalls and memory growth against the [existing targets](development/EARLY_ACCESS_PYGAME_PLAN.md#8-verification-and-early-access-criteria). Test resize, focus, device loss and recovery. Include active sunlight, rain, moving water and firelight in those measurements.

**Ready for content** when the first-day route and multi-day scenarios pass, no known blocker causes data loss, duplication, trapping or inaccessible controls, and the test machine meets the agreed performance targets. Start with the early access plan's proposed 1080p targets of 16.7 ms for frame time and 50 ms for input acknowledgement at the 95th percentile. Record the hardware and any revised targets with the measurements. A release still requires the [full validation and packaging workflow](development/DEVELOPMENT.md).

## 4 · Content after refinement

Start with **one coastal provisioning chain** as a proposed pilot. Give an existing catch such as Atlantic cod a preservation route through a smoke rack, then check that a household or trader has a real use for the output. Compare yield, nutrition, labor, price and shelf life against existing fish. A player should be able to explain why they might preserve, sell or eat the catch.

Expand next into regional foods and crops, then specialist crafts and local trade opportunities where the playtests exposed gaps. Each addition needs a source, a use, discovery cues, balance and conservation checks, and save compatibility. Ship a unique sprite for each new item and run the content and asset audits. Expand only after the previous chain works in play.
