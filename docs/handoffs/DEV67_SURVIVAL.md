# Dev67 · Survival and right-click controls

26 December 2026 · [Roadmap](../ROADMAP.md) · [Dev66 baseline](DEV66_REFINEMENT_BASELINE.md)

This is the first implementation pass for Phase 2. Run `python run_worldseed_gpu.py` from the source checkout. No new game content or geography changes ship in this pass.

## Try it

| Control | What to look for |
| --- | --- |
| **Enter → Craft, build & farm → Cook a meal** | Check the fire, pot, ingredients and water. Add ingredients, select Review, then choose Cook meal. Filling the last slot never starts cooking. The preview shows the work time and what water it will use. |
| **E** or **Enter → Survival & body → Eat** | The soonest expiring usable meal appears first. The list shows the next portion's calories. Select a meal to compare all remaining portions, their total, the game date and time of expiry and the countdown. Esc returns to the selected row. |
| **F → Nutrition, recent servings & illness** | Compare recent servings and seven-day totals. The same report is available under **Tab → Character & survival**. Check food and water reserves, temperature, cover and treatment before resting. |
| **Right-click** | Choose all or one stack from a pile, collect nearby matching stacks, open a container, harvest, chop a tree, inspect water or approach a visible door. A residence may allow knocking. Locks, tools, reach and current visibility still apply. |
| **B** and **Enter → Travel, trade & knowledge** | Inspect materials and work time for a build plan. The market shows available stock, money on both sides and cumulative prices. Escape from a quantity or site returns to the selected item or plan. |

![Two servings, their nutrients, expiry and cooking costs at 640 by 480](../evidence/dev67-survival/cook-640x480.png)

[Eat screen at 720p](../evidence/dev67-survival/eat-1280x720.png) · [Right-click pickup at 720p](../evidence/dev67-survival/pickup-1280x720.png)

## Simulation and saves

- [Food](../../worldseed/systems/food.py) keeps original batch totals. Each serving takes its integer share, with leftover units assigned to the earliest portions. A 1,053 kcal stew yields 527 then 526 kcal. Satiety, hydration, macros, food groups and timed meal bonuses follow the same division. Diet effects still derive from the player's diet. Rejected meals consume no time or stock.
- A positive expiry is inclusive. The minute the deadline arrives, the player cannot eat the meal. Normal and offline time advancement remove spoiled player portions. Inspection leaves the meal untouched. Existing shelf lives run from the start of cooking, so work takes part of the displayed time. Roast lasts 24 hours, stew 36, porridge 30 and broth 20.
- Schema 3 gains one optional field, `PreparedMealState.batch_portions`. Old meals infer the original yield from the ingredient count and remaining portions. A missing deadline remains unrecorded, as does freshness for ordinary stacks with no per-item timestamp. Previous excess credits stay in historical diets. Live and saved diet history now share a 300-entry cap.
- [Water access](../../worldseed/systems/water_access.py) checks prepared visible cells, wells, salt and brackish water, carried water and cookware. An intact well restores 55 hydration, a carried flask uses its item value of 25 and untreated freshwater restores 45 with illness risk. Untargeted drinking prefers a well, then a flask. Water-based cooking uses a nearby valid source before spending one flask. A right-click uses the selected source only.
- [Recovery](../../worldseed/systems/recovery.py) evaluates safety at the end of a rest. Sheltered, thermally safe rest restores up to 1 HP and 1 blood per full hour if both reserves exceed 25, bleeding has stopped and fractures are splinted. Well-fed adds 1 HP per full active hour. Stamina and pain benefit from comfort. Zero effective exposure lets temperature approach 50.
- Optional command targets for water and indoor piles are transient. Outdoor approaches use visible prepared ground, a 14-tile target range, a 320-node path search and at most 24 moves. Movement stops on lost sight, an obstacle or combat. Existing command, door and resource owners apply the result. Station and comfort lookups use nearby structure buckets where available. No new RNG domains or generation versions.

## Local verification

The bounded development runs covered 127 simulation and save cases, 126 interaction and UI cases, and 12 native GPU cases. Run the focused regressions with these commands.

```powershell
python -m compileall -q worldseed tools tests
python -u tools/run_ci_check.py --name survival --timeout 180 -- python -u -m unittest -v tests.test_meal_portions tests.test_meal_ui tests.test_survival_water_recovery tests.test_survival_construction tests.test_survival_trade tests.test_survival_controls tests.test_world_context_actions
```

- The action-hub test cooks with three pieces of meat and one flask, eats, checkpoints to SQLite, reloads, finishes and reads 1,053 kcal in Health. Boundary tests cover missing deadlines, odd totals, stale commands and offline expiry. The RC7 freshwater fixture now puts its puddle on grass because the original coordinate was ocean.
- The save verifier passed for a partially eaten stew and a temporary copy of a Dev64 world. The older copy retained location, inventory, vitals, clock, turn, recipe discovery and generation versions. The original bytes stayed unchanged.
- The cabin check enters, drops gear on the floor, rests, reloads, retrieves the gear and exits. Other tests cover invalid sources, recovery blockers, shelter versus exposure, insufficient construction stock and trade limits.
- The Windows GPU startup and import checks passed. Captures use a prepared camp. Scripted mouse events opened the actual world popup at 1280×720 and 1920×1080, took three stones and left two wood. Meal layouts were also checked at 640×480. Focus changes were simulated. A one-seed, one-year full-policy simulation completed 120 days without invariant errors.

## Next playtest

Run the [first-day route](../ROADMAP.md#1--first-day-and-first-reload) without supplied materials. Try a shoreline, a forest and a village. Record the first confusing prompt, hydration balance after the flask change, meal expiry while travelling, an interrupted approach and a night in a cabin. Resize, physically Alt-Tab while moving and check nested pauses. Repeat across several days and an older save copy. Broader release validation, packaging, sustained frame timing and unfamiliar-player testing remain open.
