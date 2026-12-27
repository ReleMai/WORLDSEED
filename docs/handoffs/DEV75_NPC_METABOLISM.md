# Dev75 · Named residents, meals and market access

A visible, introduced resident's profile shows body reserves, the most recent meal, hourly absorption and energy use, and any slowdown alongside the household budget. This read model has no simulation effects. Food shopping now counts portions because one sitting can use several items. The pantry still shows a fallback ration target.

## Behavior

- The existing fixed-tick resident and household binding decides who has a physical diet. At each active hour, AI charges hunger, thirst, rest and energy once, including indoor residents. The existing aggregate household ration path covers distant members. Resuming a body after a gap skips elapsed distant hours. Moving families keep their inventory and purse. Unrepresented residents keep their original aggregate simulation.
- The local menu ranks real foods by energy and nutrient deficits. A sitting draws up to eight units from one accessible fixture, a pack or an in-person market sale. Inventory and family cash limit the order. The meal goal is 800 kcal or 950 under greater hunger or low energy. Actual intake depends on availability, payment and the 1,800 ml stomach limit. Pack selection excludes paid delivery cargo. Meal receipts include actual ingredients, calories, protein, carbohydrate, fat, fiber and hydration. A market meal debits the family, credits the town and decrements the purchased stock. Drinking requires an accessible source or consumption of carried clean water.
- Resident bodies reuse the player digestion, storage, energy and hourly expenditure rules. An active hour can absorb six 90 ml increments. Energy use starts at 72 kcal, plus effort for sampled walking, work assignments and completed paid shifts. Sweat consumes water and electrolytes. One hunger point accrues per 24 kcal expended, retaining the fractional remainder. A resident below 500 kcal of combined stored and digesting energy feels at least moderate hunger. A consumed serving relieves one point per 21 kcal, bounded to 1–45. The resident calculation uses neutral thermal drift. Job duration can increase up to 40% under dehydration, exhaustion, energy depletion or protein and lean tissue loss. Persistent severe thirst and depleted reserves can reduce HP to one. Trauma and illness retain their own death handling. Wound healing and outbreak susceptibility use individual nutrition when available.
- `npc_metabolism.daily_food_cost` quotes up to 1,800 kcal against finite asks. It returns the available subtotal if local supplies fall short. Up to four hours of completed local work can earn a wage floor tied to that basket, capped at 48 copper for four hours and limited by the town purse. Business wages have their own payer and settlement rule. Locally posted food prices compare stock per 100 residents with existing market targets. The quoted population is clamped to 25–125 to bound the effect of scale. The actual market inventory remains unchanged by quoting. Active procurement expresses available household food, including already paid orders, in equivalent portions of the preferred staple. Demand is bounded to 2–12 portions per active person. An unaffordable or unavailable basket can leave a real shortfall.
- `NPCState.metabolism` defaults to an empty mapping on legacy loads. `body_for` creates the fixed-size pool on first physical use. `advance_hour` deduplicates clock boundaries, `valid` checks shape, bounds and counters, and the save verifier reports invalid bodies. History uses existing bounded household receipts and budget snapshots. No new random namespace, schema migration, geography change or recurring per-meal object.
- A transient cache holds up to 256 fixture approach results. A changed room boundary, entrance, wall or solid fixture invalidates the matching geometry. Access rights, door locks, actual movement, stock and transfers still run through the existing systems. A repeated three-day Blackhold window produced a byte-identical report. The only serialized simulation difference was the wall clock. Elapsed time went from 154.9 to 122.4 seconds in these two samples before subsequent route improvements.

## Food substitution after the first replay

Fixed commodity targets could make every staple expensive together, even where another crop filled the stalls. The final model counts half of the other foods' calories as potential substitutes, converted to portions of the quoted food and scaled for population. This can reduce a scarcity markup down to the ordinary base price. Only a surplus of the item itself can drive the price below base. Goods, export reserves and wage ceilings remain unchanged by quoting. Prices are shared by customers and traders. A price refresh totals stocked calories once per market. The [connected study](DEV75_CONNECTED_WORLD.md) includes all three runs.

## Design references

[SCUM's digestion notes](https://store.steampowered.com/news/posts/?appids=513710&enddate=1661789358&feed=steam_community_announcements) and [Cataclysm DDA's consumption implementation](https://github.com/CleverRaven/Cataclysm-DDA/blob/master/src/consumption.cpp) informed the distinction between fullness and delayed absorption already used in [Dev74](DEV74_NUTRITION.md). Comparing an affordable food basket against purchasing power follows the broad approach of [Food Prices for Nutrition](https://www.worldbank.org/en/brief/2022/03/01/foodpricesfornutrition). The numerical rates and nutrient indices are game balance choices.

## Checks

`tests.test_dev75_npc_metabolism` covers active and distant hours, indoor continuity, physical pickup, multi-item receipts, delayed absorption, full stomach rejection, dietary choices, actual water use, reserved cargo, finite asks, effort and wage limits, prolonged shortages, slower jobs, impaired mending, observational profiles, missing legacy fields and malformed saves. Use `tools/run_ci_check.py` to bound targeted checks.

### Controlled price test

The fixed-shift test uses identical stalls with 64 loaves each, 24 copper in the worker's purse, 150 clean water units, 30 days of four completed heavy labor hours per day, and two purchase opportunities daily. Only the quoted bread price changes. Both workers spend 57,600 kcal and consume 3,575 water points. Each day reconciles cash between town and worker, and matches income minus spending to the worker's balance. The bread-only diet depletes vitamin reserves in both cases.

| Ask per loaf | Wages over 30 days | Loaves eaten | Energy eaten | Final energy | Final fat | Final stamina |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 11c | 660c | 60 | 57,000 kcal | 1,300 kcal | 13,000 g | 93 |
| 46c | 1,440c | 30 | 28,500 kcal | 0 kcal | 10,179 g | 1 |

This fixture isolates affordability. The linked trial below lets residents choose their own work, meals, routes and purchases.

### Calibration on matched starting saves

The [paired observations](../evidence/dev75/food_calibration.json) compare three days at Stoneford from the initial linked checkpoint and another three from the day-nine checkpoint. The pilot jointly changed hunger, portion targets and posted food prices. Each window observes 288 active resident-hours. No inventory, money, market load, job, occupation or household membership was edited.

| Stoneford window | Eaten / spent before | Eaten / spent in pilot | Deficient hours before → pilot | Hunger ≥80 hours before → pilot |
| --- | ---: | ---: | ---: | ---: |
| Days 1–3 | 68.2% | 74.6% | 31 → 20 | 0 → 6 |
| Days 10–12 | 73.4% | 85.6% | 111 → 57 | 1 → 26 |

The initial rule relieved eight hunger points even for a small snack. It masked energy deficits. Charging closer to actual energy improved the relation between appetite and fuel, but families with little money still missed meals. Scaling food prices by local population helped most on the revisit. The joint change improved intake while revealing episodes of high hunger. The paired windows measure the combined effect. They cannot establish the contribution of each change independently or long-run sustainability.

### Linked study method

Use `tools/audit_connected_villages.py --prepare --output logs/dev75/start` under a bounded runner to generate the connected checkpoint. The seed is `trade-test`. The tool selects the first village and prepares a shared hydrology window before caching neighboring plans. The ordinary generator chooses the geography, gateways, households, residents, jobs, purses, stock and road network. The observer visits the three actual town anchors in three-day rotation. At each relocation, the harness warms the normal load radius before activation so residents can observe prepared freshwater banks. Only the observer jumps between towns. Local NPCs still need physical access, travel and work, and distant households use the ordinary reduced simulation.

From a fresh checkpoint, run `tools/audit_connected_villages.py --source logs/dev75/start/village.db --output logs/dev75/trial --extended --days 33` under an explicit deadline. Fifteen-minute calls preserve every active minute tick and crossed hour. Every three days the extended mode saves, verifies and writes the cumulative report. Resume from that verified database and adjacent report into a new output directory with the remaining day count. The source database stays read-only and intervening wall time is excluded. The tool checks the clock, sampling settings and appetite model before extending an existing report. A different build can start a fresh study from the generated start.

Every simulated hour checks resident bodies and nonnegative inventories, purses, town and faction finances and traveling cohort balances. Transaction and meal hooks count settled events before compaction. Daily intake must equal the change in cumulative resident intake. Meal intake counts swallowed energy. Energy balance also depends on pending absorption, fat and lean mass. Hours with low reserves, hunger or severe thirst can overlap. Employment events include hires even if no shift was subsequently paid. Output counts describe completed named activity callbacks. Water use and individual farm steps can also appear there. The trial is a headless observation across three regions of one generated world, with no player assistance or scripted employment.

### 33 consecutive days before calibration

The [baseline daily evidence](../evidence/dev75/connected_baseline.json) runs from minute 480 to 48,000. All three villages kept two outgoing routes and their return connections. The observer spent 12 days in Stoneford, 12 in Ironhold and nine in Blackhold. This baseline uses the initial Dev75 diet, wages and employment implementation throughout, before the appetite, population price and transport adjustments. The final nine days used copies of those economic modules in the extended runner. The paired windows above measure the subsequent calibration separately.

| Town | Population start → end | Named alive | Town copper start → end | Named copper start → end | Active hours | Intake / expenditure |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stoneford | 46 → 47 | 4 | 1,436 → 1,243 | 166 → 51 | 1,152 | 53.6% |
| Ironhold | 98 → 98 | 9 | 1,426 → 1,744 | 371 → 64 | 2,374 | 62.6% |
| Blackhold | 108 → 109 | 10 | 1,091 → 1,377 | 403 → 329 | 2,160 | 57.9% |

- Households served 351 meals from packs and 83 at markets. Their 261,397 kcal matched the intake counters exactly. The residents expended 443,220 kcal and drank 31,150 hydration points. Of 5,686 active resident-hours, 2,818 showed a deficient reserve, 638 reached hunger 80 and 221 reached thirst 95. Every named resident survived. The lowest final HP was 68. Aggregate food stress stayed zero despite individual shortages. All three towns had food available at the end. This is a material access and purchasing power problem.
- Twelve hires and ten contract endings occurred. Market hires received 1,597c over 158 payroll records. Ordinary household wages transferred 5,300c in 201 records. No workshop wage or employment relocation occurred naturally during this run. The directed migration check covers a distinct situation.
- Eight caravans departed. Four sales transferred 44 units for 326c, three caravans were lost and one was in transit at the end. Combined town, NPC and faction cash was 7,704c initially and at day 24, then 7,610c at day 33. The monthly budgets recorded 44c of property maintenance. The remaining 50c is consistent with one monthly crossing repair. The audit did not record a dedicated repair receipt. Trade proceeds held on completed caravan records are already credited to their towns and excluded from this balance.
- All eleven three-day checkpoints and the final standalone `tools/verify_save.py` check passed. A Windows process exited with code 3221225477 during the first attempt at days 13–15. Resuming from verified day 12 with bounded CPU affinity reproduced the logged counters for days 13–14 and completed the window. A similar exit affected an exploratory pilot. The cause of the native failures is unconfirmed. The 221-test targeted integration run passed with CPU affinity after an unpinned run reported a transient iterator type error in the settlement road planner. This is development validation. Full release hardening remains separate.
