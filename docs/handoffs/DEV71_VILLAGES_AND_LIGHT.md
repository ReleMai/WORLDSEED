# Dev71 · Village livelihoods and outdoor light

Two generated settlements ran for 21 days each with four named workers in each town. [Weekly counts, balances and example transactions](../evidence/dev71/villages.json) include both reload boundaries. The main remaining problem is household purchasing power when a trade cannot find inputs.

## What a player can follow

* Meet a resident, then open Belongings in their profile while they are in sight to see family cash, lifetime receipts and spending, the pantry target, missed meals and outstanding shopping needs. Physical supplies stay at their address. Cash comes from the family's actual purses. Families reserve food before less urgent supplies, favoring the home that has gone longest without a meal when the budget cannot feed both.
* Watch a shopper collect paid goods at the market and deliver them to storage. A hungry resident takes food from their pack, their pantry or a paid meal at the market. A seated meal counts once. Residents can finish eating before heading to bed instead of cycling through their doorway.
* Watch a farmer reserve a well, walk to its edge, draw a load that fits and carry it to dry soil. Each successful watering spends one flask at the plot. A drink at a well or reachable freshwater bank takes time and yields no trade goods. Banks serve drinking only. Irrigation needs a well or available stock. The activity line distinguishes fetching, carrying, waiting and field work.
* Follow a lumberjack from a depleted tree to storage and the market. A carpenter can use the logging hut for a timed bowl-carving job. Advanced joinery still needs a workbench. Logging competes for real labor, earns wage credit and leaves excess drops on the ground. Shrine recruitment leaves assigned specialists at their posts.

## Three weeks on site

| Completed activity | Greenmarch, forest-village | Mistbrook, mill-road |
| --- | ---: | ---: |
| Gathering | 16 trees, 95 timber | 8 harvests, 7 beans, 15 wheat and 2 cabbage |
| Workshop output | 9 bowls, 7 soap | 10 soap, 1 tonic |
| Drinks at water sources | 199 at freshwater banks | 162 at the well |
| Irrigation | No irrigated fields | 14 well trips, 43 flasks drawn, 35 applications |
| Deposits into physical storage | 32 | 20 |
| Sales to market | 30 | 20 |
| Wage payments | 37 | 72 |
| Family orders | 66 | 74 |
| Orders delivered | 65 | 73 |
| Gross sales in copper | 1171 | 757 |
| Days with a recorded food shortage | 10 | 1 |

Greenmarch stored 95 timber and sold 87 in mixed loads. Its carpenter made 9 bowls, deposited 9 and sold 9. Weekly bowl sales were 3, 3, 3. The day-one ledger shows how the trades connected.

| Game time | Recorded action |
| --- | --- |
| 09:26 | Lumberjack felled a pine at (2205, 1822), gathering seven wood, three bark and three pine boughs. |
| 11:06 | Deposited the full load. Two minutes later, collected five wood and the byproducts for sale. |
| 12:28 | Market paid 94 copper for that mixed load. |
| 15:30 | Carpenter bought one wood for 12 copper. |
| 18:13 | Consumed one wood at the hut and made a bowl. |
| 20:19 | Stored the bowl, then picked it up for sale two minutes later. |
| 22:00 | Sold the bowl for 23 copper. |

In Mistbrook the first recorded irrigation load contained four flasks. The farmer spent one per application across three plots, returning to the first plot after it dried again. See the target IDs and inventory deltas in the example records.

The market pools identical items, so the trace cannot identify a particular piece of timber after sale. Sales include existing goods. Counting a deposit or sale as new production would double count stock. Drinking visits are separate from irrigation draws. The field count covers successful applications, potentially multiple visits to one plot. The evidence does not track each subsequent sip from a carried flask.

### Household cash in copper

Each closing balance equals starting cash plus recorded income less spending. The first day starts at 08:00, so its first midnight check covers a partial day. A recorded shortage means a resident missed a meal at that check. Unmet shopping targets can also reflect a low reserve.

| Town and family | Opening | Income | Spending | Closing | Consecutive days short at end |
| --- | ---: | ---: | ---: | ---: | ---: |
| Greenmarch 1 | 73 | 214 | 285 | 2 | 3 |
| Greenmarch 2 | 104 | 1024 | 610 | 518 | 0 |
| Mistbrook 1 | 64 | 633 | 697 | 0 | 0 |
| Mistbrook 2 | 77 | 370 | 445 | 2 | 0 |

Greenmarch's healer and cook shared the first budget. In a two-day follow-up before the shopping adjustment, one five-copper shift could buy only one four-copper meal for two addresses. Using the last meal to break ties helps share scarce food. The cook completed no production batches in this trial. Sustained access to paid work and ingredients remains an open balance issue.

### How to repeat the observation

Use a new outdoor Village start with seed text `forest-village` or `mill-road`. The trials used the standard village selector, a two-chunk initial preparation radius, an empty player pack and an observer placed in the selected town center. Only the active named workers receive this level of detail. No production jobs, wages, inventories, weather or merchandise were injected. This is an accelerated simulation playtest with a stationary observer. It does not test leaving the region or off-screen catch-up.

```powershell
python -u tools/run_ci_check.py --name village-1 --timeout 180 -- python -u tools/audit_village_life.py start.db --days 7 --output logs/week1
python -u tools/run_ci_check.py --name village-2 --timeout 180 -- python -u tools/audit_village_life.py logs/week1/village.db --days 7 --output logs/week2
python -u tools/run_ci_check.py --name village-3 --timeout 180 -- python -u tools/audit_village_life.py logs/week2/village.db --days 7 --output logs/week3
python tools/verify_save.py logs/week3/village.db
```

Each run opens the source read-only, uses SQLite backup into a new directory, excludes wall-clock absence on load, advances six movement updates per game minute and saves a fresh checkpoint. Each report records successful activity completions, actual inventory changes, hourly transfer and market records, deliveries and daily family budgets. Counts exclude pending intentions. The tool rejects negative inventory or worker cash at sampling time and verifies the checkpoint. Use a fresh output directory for each run.

## Outdoor GPU rendering

| Same river before | With relief, rain response and ripples |
| --- | --- |
| ![Earlier river](../evidence/dev71/beforeRiver.png) | ![River with moving highlights](../evidence/dev71/river.png) |
| **Late light at 16:50** | **Campfire at 22:00** |
| ![Late daylight](../evidence/dev71/sunset.png) | ![Firelight](../evidence/dev71/night.png) |

The bottom pair uses a placed campfire and selected times on a disposable save. These are native game captures. Seasonal day length and cloud cover control shadows and terrain light. Current water catches moving highlights. Explored water stays still. Outdoor firelight checks a five-by-five neighborhood and stops at sight blockers, corners and missing cells. The indoor lighting calculation is unchanged.

**Frame cost.** These Windows 1280 × 720 probes used five warm-up frames and 60 moving frames with the existing GPU launcher and renderer. Times include movement and presentation. Background simulations were running, so treat the numbers as short samples. The new effects cost about 1 ms at the median in two scenes. The 1080p performance target remains unverified.

| Scene | Earlier median / p95 in ms | Dev71 median / p95 in ms |
| --- | ---: | ---: |
| Rainy river | 15.91 / 28.27 | 16.92 / 30.48 |
| Meadow | 17.65 / 32.71 | 18.58 / 36.47 |
| Coastal settlement | 12.91 / 19.01 | 12.55 / 20.40 |

### Art sources

The bundled 1K JPEG pairs are [Poly Haven CC0 assets](https://polyhaven.com/license). We checked the downloads against the publisher's checksums. Five terrain sets are new. The grass, forest and beach sets gained matching displacement maps. The GPU material cache downsamples each pair to 320 × 320 and packs height in the fourth channel of the opaque texture. The package checks both files for every layer. No downloads occur in play.

| Surface | Artist |
| --- | --- |
| [Leafy Grass](https://polyhaven.com/a/leafy_grass) | Charlotte Baglioni |
| [Forest Ground 01](https://polyhaven.com/a/forrest_ground_01), [Coast Sand 01](https://polyhaven.com/a/coast_sand_01), [Brown Mud Dry](https://polyhaven.com/a/brown_mud_dry), [Brown Mud Leaves 01](https://polyhaven.com/a/brown_mud_leaves_01), [Aerial Grass Rock](https://polyhaven.com/a/aerial_grass_rock) | Rob Tuytel |
| [Rocky Terrain 02](https://polyhaven.com/a/rocky_terrain_02) | Amal Kumar |
| [Gravelly Sand](https://polyhaven.com/a/gravelly_sand) | Dario Barresi |

## Implementation and verification

* Household ownership stays in `household_economy`, `household_meals`, commerce and existing family, delivery and transfer records. The engine synchronizes households after property binding. The AI, interiors and service schedules use the same activity and storage interfaces. The observational profile uses `ui/household.py`.
* `npc_water`, activities, professions and settlement roles use existing assignments, station reservations, inventory, soil and resource deltas. Walkers use legal passing bays within six steps. Pathfinding avoids a futile search when every endpoint is occupied. Water searches use local wells and prepared ground within eight tiles of a worker plus bounded spokes up to 48 tiles from town. A failed search backs off for 90 game minutes.
* Save schema and geography versions remain unchanged. Existing task dictionaries carry water purpose and existing reservation metadata holds quantities. Older water tasks default to the previous draw amount. Shortage memory is bounded to 40 entries and the family ledger to 80. No new RNG stream. Distant populations continue using coarse updates.
* The GPU scene bridge, ground materials, sun projections, atmosphere, terminal and sprite/post shaders use detached viewport data. Up to 128 sprite casts and eight local lights contribute per frame. World time, discovery, weather and collision stay with the simulation.
* Development checks passed locally. The integrated household, profession, routine and UI selection ran 114 tests, the job lab 28, property, lighting and introduction checks 54, renderer and packaging 128 and native game checks 12. Windows used the native standalone OpenGL context in place of EGL and CPU affinity for simulation runs. Both final checkpoints passed the save verifier. Compilation, content and visual audits, GPU launcher self-check and a one-seed, one-year aggregate smoke test passed. The manual release suite and executable builds were skipped.
* Next, track the two households after leaving and returning, trace the cook's access to inputs and test demand after the local market fills. Test more seeds and seasons before tuning wages globally.
