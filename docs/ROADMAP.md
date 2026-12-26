# WORLDSEED roadmap

**Current goal — make the first day understandable and the next few days worth playing.** A new character starts empty, learns to make a useful tool, secures food and water, makes camp and returns to the same world after saving. A player who gets stuck should be able to tell what is missing and what to try next.

Work through **systems and UI together**, one player decision at a time. Hold new content until the existing survival, building and village loops pass the playtests below. See the [Dev68 three-day playtest](handoffs/DEV68_EMPTY_PACK.md), [Dev67 survival changes](handoffs/DEV67_SURVIVAL.md) and [Dev66 baseline](handoffs/DEV66_REFINEMENT_BASELINE.md).

## Where development stopped

[Dev72](handoffs/DEV72_WEATHER_AND_VILLAGES.md) extended the [Dev71 village tests](handoffs/DEV71_VILLAGES_AND_LIGHT.md)
to three 30-day comparisons. Household food shortages fell from 58 to 9 village-days
out of 90. The new map exposes terrain, contours and regional weather. Ground
moisture, shelter, wet clothing and fires now affect survival.

Next, trace periods without profitable orders after day 17, especially in Greenmarch,
and test Froststead's timber income once local buyers have enough wood. Check
whether the poorest family can pay for two meals per person on days with no
logging orders. Repeat after leaving the region, including a return during a wet
spell. Track buyers' use of stored bowls and compare physical and distant stocks.

[Dev69](handoffs/DEV69_EXPLORATION.md) improved wilderness placement, ground materials, walking and interior entry. The next performance priority is to prepare newly approached settlement layouts in bounded stages. Compare the same route, saved geography and first visible frame before considering an engine change.

The starting point is [RC14 Dev66, 27 October 2026](https://github.com/ReleMai/WORLDSEED/commit/11def7473edbbfccaf0e1670942ee16a53df5a8f). Run `python run_worldseed_gpu.py` from a current source checkout for the persistent game. The packaged equivalent is `PLAY_WORLDSEED_GPU.bat`. The similarly named `RUN_WORLDSEED_GPU_GAMEPLAY.bat` opens a temporary test scene.

| Area | Already in the game | Still to prove |
| --- | --- | --- |
| World and saves | [Worldgen 9 land cover](development/WORLDGEN_V9_NATURAL_LANDCOVER.md), prepared rivers and roads, exact exploration memory, [save retry](handoffs/EARLY_ACCESS_SAVE_RETRY_HANDOFF.md). Save schema 3 keeps older worlds on their recorded geography. | A multi-day trip, return home and reload on both a new world and a copy of an older save. |
| Survival and progression | Gathering, tool experiments, salvage, workstations, hunting, fishing, cooking, farming, wounds and [cabin access](handoffs/EARLY_ACCESS_CABIN_SAFETY_HANDOFF.md). | Whether players can sustain themselves, understand costs and recover without exploits. |
| Settlements | [Scheduled residents](handoffs/DEV59_NPC_SCHEDULES_HANDOFF.md), production, household storage, trade, dialogue, property and interiors. | Whether a player can follow one worker's output through a real village and understand a shortage. |
| Presentation | [Full GPU game and shared menus](handoffs/WORLDSEED_GPU_MAIN_GAME_INTEGRATION_2026-10-15.md), [Dev65 pause, speed and work feedback](handoffs/DEV65_GPU_RECOVERY_2026-10-22.md), [Dev66 rain and snow interception](handoffs/DEV66_GPU_PRECIPITATION_COVER.md). | Readability, focus changes, sustained Windows performance and device recovery. Weather cover is visual. Gameplay shelter has separate rules. |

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

**Dev68 tested all four steps in play.** [Three nights on the river and two at Mistbrook](handoffs/DEV68_EMPTY_PACK.md) exposed timing, reserve, fishing and permission issues. Dev69 verified an empty-pack axe and first harvest after reload, plus one predator start. Next, diagnose intermittent startup failures, test more hostile seeds and find a safe-water route without recipe hints. Keep Phase 2 open for independent players, physical window switching and a longer expedition.

| Order | Dev67 changes | Acceptance check |
| --- | --- | --- |
| 1. Meals | [Serving rules](../worldseed/systems/food.py) split batch totals, reject expired portions and preserve remainders. Cooking and eating use the same preview. | Cook a three-ingredient stew, eat once, reload and finish it. Both portions together match the preview. Test just before and at expiry, plus a legacy meal with no deadline. Browsing never spoils food. |
| 2. Water | [Water access](../worldseed/systems/water_access.py) unifies drinking, cooking and collection. It explains salt, illness risk, cookware, vessel and fire requirements. | Test coast, river, well and carried water. The same source gives consistent advice and outcomes. No double charge or free refill from an invalid source. |
| 3. Shelter and recovery | [Rest conditions](../worldseed/systems/recovery.py) explain temperature, protection, supplies and treatment. Neutral exposure tends toward a body temperature of 50. | Compare equivalent exposed and protected nights. Enter, store gear, rest, reload, retrieve it and leave safely. Explain any stalled recovery. |
| 4. Interaction | [Right-click actions](../worldseed/ui/world_actions.py), GPU tooltips, focus, Alt, nested pauses, pack and crafting feedback, construction quotes, health and trade navigation. | Test mouse and keyboard at 1280×720 and 1920×1080, resize and switch windows. No stuck walking, lost selection, clipped actions, accidental confirmation or time catch-up. |

Keep Enter for actions, Tab for information and WASD for movement. Escape returns one level and preserves the parent row and scroll. Inspection must leave world state and discovery unchanged. Test a rejected command as well as a successful one for every change.

## 3 · A living village and a dependable build

1. **Follow one trade.** The [job lab](development/NPC_JOB_LAB.md) and [Greenmarch](handoffs/DEV71_VILLAGES_AND_LIGHT.md) both show workers supplying a carpenter through the market. Follow purchases beyond the market into another household. Block access or remove purchasing power. Explain the delay through observed activity and prices. Revisit after travel and reload. Account for every item, payment and labor slot once.
2. **Test a longer expedition.** Run wilderness, homestead and trading approaches over several game days. Check injury, combat, hunger, tool wear, route access and return trips. Preserve discovered cells and hidden actors across an old-save reload.
3. **Measure the Windows game.** Profile forest, camp, village, interior, open panels and a large save. Record hardware, resolution, frame times, input delay, save stalls and memory growth against the [existing targets](development/EARLY_ACCESS_PYGAME_PLAN.md#8-verification-and-early-access-criteria). Test resize, focus, device loss and recovery. Include active sunlight, rain, moving water and firelight in those measurements.

**Ready for content** when the first-day route and multi-day scenarios pass, no known blocker causes data loss, duplication, trapping or inaccessible controls, and the test machine meets the agreed performance targets. Start with the early access plan's proposed 1080p targets of 16.7 ms for frame time and 50 ms for input acknowledgement at the 95th percentile. Record the hardware and any revised targets with the measurements. A release still requires the [full validation and packaging workflow](development/DEVELOPMENT.md).

## 4 · Content after refinement

Start with **one coastal provisioning chain** as a proposed pilot. Give an existing catch such as Atlantic cod a preservation route through a smoke rack, then check that a household or trader has a real use for the output. Compare yield, nutrition, labor, price and shelf life against existing fish. A player should be able to explain why they might preserve, sell or eat the catch.

Expand next into regional foods and crops, then specialist crafts and local trade opportunities where the playtests exposed gaps. Each addition needs a source, a use, discovery cues, balance and conservation checks, and save compatibility. Ship a unique sprite for each new item and run the content and asset audits. Expand only after the previous chain works in play.
