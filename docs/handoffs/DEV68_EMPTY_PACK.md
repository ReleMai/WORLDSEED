# Dev68 · Three nights from an empty pack

**Phase 2 remains open.** The river route was survivable using only gathered materials. On the third night, the decision to cook the remaining forage affected health by morning. The next priorities are reliable startup, finding safe water away from town and testing whether a new player can discover this route unaided.

## What happened

All river runs started at 08:00 on Spring 1 with an empty inventory and full reserves. The table compares the same campsite at 08:00 on Spring 4. Food and water are points remaining out of 100.

| Run | Food eaten | Drinks | HP | Food | Water |
| --- | --- | ---: | ---: | ---: | ---: |
| Before tuning | Three roasts, 419 kcal | 2 | 122/122 | 42 | 48 |
| Dev68, same actions | Three roasts, 419 kcal | 2 | 114/122 | 0 | 19 |
| Dev68, cooked six more onions | Six roasts, 833 kcal | 3 | 122/122 | 29 | 70 |

The character had five greens and two onions left in the provisioned run. The brush lean-to provided shelter, but the cold still blocked healing on the third night. Body temperature reached 41/100. Calories describe the food. Satiety controls the game meter.

![Spring 4 at the lean-to after skipping the extra food](../evidence/dev68-survival/day-four.png)

## How to repeat the river run

Use a new wilderness world with seed text `first-light` (seed bytes in hex `66697273742d6c69676874`). The test character Ash had strength 7, agility 6, endurance 8, intellect 6, perception 7 and will 8. Survival, foraging, fishing and crafting started at 0. Talents were Haggler, Hardy, Quick Study and Stonewise. Preparation covered 289 chunks.

1. Start on the riverbank at (-77, -3). The first view offered no easy stone or food. Walk north to the boulder, then west. Gather fallen branches, stone, wild onions and greens around (-85, -44). The scripted route collected eleven onions and five greens.
2. Experiment with one stone, then two brush, then a flake, stone, branch and cordage. These produced prototypes and learned the three recipes. Make two more cordage. Return to (-82, -5). Build a campfire to the north and a brush lean-to to the west. Both were ready by 11:15.
3. Roast two onions and eat the portion. Rest for four and then eight hours. On day two drink from the river at (-82, -4). This is untreated water with illness risk. Eight bare-hand casts took 23 minutes each. Casts four and six landed a bluegill and a channel catfish.
4. Roast the bluegill with an onion and eat it. Roast the catfish in the evening. Sleep eight hours, save and reload at 06:17 on day three. The catfish had 12 hours 39 minutes left. Eat it and drink again.
5. For the better outcome, roast three pairs of onions, eat each and take a third drink. Spend the equivalent time waiting in the comparison run. At 21:57 check the eight-hour sleep forecast, sleep and wait until 08:00.

The run used scripted movement, visible right-click targets, menu selections and simulation commands. Timed waits compressed downtime. Movement advanced one minute per three successful keyboard steps within each walking sequence. The harness suppressed offline time during test reloads. It supplied no goods, recipes, location changes or stat adjustments. The tester knew the recipe combinations. This leaves the [independent first-day test](../ROADMAP.md) outstanding.

![Catfish portion after reload](../evidence/dev68-survival/meal.png)

![Wake-up reserve forecast on a 640 by 480 display](../evidence/dev68-survival/sleep.png)

## Other starts and pointer checks

- **Mistbrook, village seed `mill-road`.** Reduced initial preparation to 25 chunks after full village starts failed or timed out. Started at (-1378, 235) with no items. Saltwater correctly offered fishing without drinking. Gathered pickerelweed, cattails, reeds and clay. Followed roads, knocked at a locked residence and entered the unlocked Outskirt Camp. Entry counted as trespassing. The menu now warns before entry. A day of outdoor rest near the well left 24 food and 40 water. After eating the remaining forage and drinking, day three at 05:38 showed 118 HP, 37 food and 97 water.
- **Wilderness seed `cliffside-test-7`.** Branches, brush and stone were available at the start. A nearby wolf interrupted movement within the first few minutes. The encounter stopped the automatic approach. This start still warrants a difficulty review.
- **Native GPU input at 1280×720.** Mouse events exercised saltwater, a hand cast, gathering, knocking, entry and the stone well at (-1402, 289). Walking to the well reopened the choices. Drinking spent five minutes, took water from 50 to 100 and left the pack alone. A separate fixture with an inserted shallow cell checked cast feedback during combat. That fixture was excluded from the survival results.

[Check the door warning](../evidence/dev68-survival/door.png) · [Check the well menu](../evidence/dev68-survival/well.png)

## Implementation and compatibility

- [Recovery](../../worldseed/systems/recovery.py) spends one food point every 30 minutes and one water point every 24 minutes, up from daily totals of 32 and 48 to 48 and 60. A full reserve buys time to explore. Both must stay at 26 or above for healing on waking. At 5 or below, each hour costs 1 HP for hunger and 2 for thirst. The neutral, dry, no-intake control started with 100 HP and ended days one, two and three at 100, 77 and 5 HP. FULL offline and command advances matched. SAFE offline preserved vitals.
- [Simulation](../../worldseed/sim/engine.py) and [combat](../../worldseed/systems/combat.py) charge elapsed time for wounds, stamina, exposure and meal effects. The simulation checks each crossed hour while alive and folds equal bleeding rates together. Pausing and changing the number of work frames cannot give extra stamina or accelerate clotting.
- [Item data](../../worldseed/data/items.json) reduces satiety for 15 light foods, using about one point per ten kcal as an upper guide. Two roasted wild onions now give 13 satiety instead of 23. Stored batches retain their totals and deadlines. A successor starts with a fresh diet and no active meal bonuses. Loose prepared portions are lost on death with an explicit count because ground piles store item stacks. Ordinary items still drop. Other owners' meals stay intact.
- [Food](../../worldseed/ui/meal_menu.py) and [rest](../../worldseed/app.py) previews use the same reserve calculation as the simulation. Cooking shows time left at completion. The GPU sidebar explains low reserves, body temperature, empty-pack controls and combat pause. Terminal and graphical bars both report reserves remaining.
- Water and fishing menus read visible prepared cells. Casting rechecks range, method and sight. Approaches prefer a local path of equal length, stop for danger and recheck property access. The latest action remains visible after the 150-event log fills or combat interrupts. Save schema 3, generation versions and random namespaces are unchanged.

## Verification and open issues

Local development checks passed 440 cases across the following groups. Compilation, a four-frame GPU launch, one 120-day FULL soak, content and visual audits and three SQLite integrity checks also passed. The release and packaging suites remain outstanding.

| Area | Passed | Coverage |
| --- | ---: | --- |
| Simulation and survival | 161 | [Clock cadence](../../tests/test_phase2_vital_cadence.py), swimming, wounds, combat, food, death, rest, command progress and offline time |
| UI and controls | 137 | [HUD](../../tests/test_phase2_hud.py), navigation, terminal geometry, inventory, crafting and world actions |
| Interaction and persistence | 108 | [Right-click choices](../../tests/test_phase2_context.py), property, fishing, water, cabin access, legacy food and save retry |
| Item data | 22 | Item database and sprite catalog |
| Native GPU and integration | 12 | Main game, modal input, focus, pointer, resize, pause and reload |

An unrestricted cabin reload test raised a Python type error in terrain generation. All 108 cases in that group passed on a fresh process with the restricted CPU selection below. No assertion was relaxed.

On this Windows host, unrestricted world preparation produced intermittent native failures and inconsistent Python exceptions in terrain generation. Two full wilderness starts succeeded on Python 3.13.5. Restricting one Python 3.14.2 process to logical CPUs 16–23 also completed the 289-chunk river start and reproduced the provisioned result. This test does not establish the cause. No system or game affinity setting changed. Grouped native window tests were intermittent, so each GPU main-game case ran in its own process. Required region transitions can still stall. Test physical Alt-Tab, a longer cold-weather expedition and safe water without a well before closing Phase 2.
