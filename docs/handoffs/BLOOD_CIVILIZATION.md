# Farming, industry, markets and families in WORLDSEED

Start [the Windows Blood preview](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) after [building the matching library](BLOOD_TERRAIN.md#reproduce-on-windows). A pre-expansion DLL lacks the four new functions. Look for **Blood gameplay** and the named systems in the console. Preview saves live in `.blood-preview/`. The regular launcher uses the same game rules in Python. See the [engine inventory](BLOOD_INVENTORY.md) for supported worlds, phase selection and fallback behavior.

## Play the update

| Where to look | What to try |
|---|---|
| Enter → Craft, build & farm → Farming & crop care | Plant neighboring beds, inspect nutrients and water the wetter crop to send overflow into the drier bed. Compare repeated cereals with a bean rotation. |
| Visited settlement records and the Trade report | Check food cover and workshop inputs. Follow an ore shortage through a smith's supply chain, then check again when a charter wagon returns. |
| An introduced resident's profile | Check the career grade in Overview, household trade and cash in Cash / Gear / Pack, and known relatives in Family. Relationships require discovery. |
| Wildlife report | Identify a species in the current survey cell and improve Naturalism to see signs of scarcity, illness and crowding. |

[Field and wildlife rules](BLOOD_HUSBANDRY.md) · [Production chains and careers](BLOOD_INDUSTRY.md) · [Kinship and estates](BLOOD_KINSHIP.md)

**Art and animation.** [The growth sheet](../../worldseed/assets/atlases/crop_growth.png) was drawn with PixelLab's grid workbench. The balance was 63.50 generations before and after the work. The 32-pixel cells show sowing, sprouting, growing, flowering and ripeness. Rows follow wheat, turnip, barley, field beans, cabbage, carrot, onion, flax, corn and pumpkin. [The renderer](../../worldseed/presentation/crop_art.py) uses the same growth thresholds as the simulation, including the explicit mature flag. The live wind shader bends emerged crops with a fixed foot. Memories and seedbeds remain still. Legacy remembered appearances keep variants 0–2. The five new frames use 3–7. Both renderers read the same sheet. Player and NPC field work, crafting, carrying, wildlife and wagon movement reuse the existing physical actions and animation rigs. Ledger-only transitions create no actors or effects.

## How a regional order changes the world

1. [Industry](../../worldseed/systems/industry.py) walks the authored process graph from finished orders to raw inputs. A workshop's net gap changes labor priorities. A town's gross requirement protects that material before export. Reserves and daily workshop targets remain projections of inventory.
2. [Regional markets](../../worldseed/systems/regional_markets.py) inspect directed trade routes. A closed or quarantined connection cannot supply a new order. The general market protects at least a day of local food before exporting staples and considers two days of demand. Existing small orders retain their own stable-stock and merchant requirements. Freight has separate, more conservative food reserves.
3. [Blood](../../tools/blood_terrain/markets.blood) calculates quote quantities and scores from local surplus, missing supplies, purchasing power, price margin, travel time, risk, toll, hunger and political relations. Python settles ties by route and item ID. Each winning seller removes goods once. Funds and outstanding inventory are checked again after earlier wins.
4. The same function packs outward and return [charter wagons](../../worldseed/systems/caravan_freight.py) under space and cash limits. Relief and missing workshop inputs precede ordinary exports. Separate order and standing-contract slots cannot draw from the same unit. The captain preserves the operating float and a share of receipts. Trade still settles at real arrival prices and unsold goods return.
5. Monthly household shortages and unemployment contribute to [migration](../../worldseed/systems/migration.py). Unfilled paid handling work offsets some job pressure. Blood evaluates hardship and destination rankings. The town with the lowest combined pressure and travel cost wins, with stable ID ties. Reserved gathering and traveling beds reduce vacancies. Known roads limit departures by capacity. A closure holds the group, and replacement travel takes time. Legacy journeys without route IDs keep their former behavior.
6. For each connected faction pair, contested crossings and shared food or frontier iron shortages raise tension. Recent completed sales offset tension and toll burdens raise it. A two-way corridor counts once. [Diplomacy](../../worldseed/systems/factions.py) consumes the Blood result before existing war and peace thresholds. The existing faction treasury, patrol, road repair, conflict and territorial authorities still apply.

The worker owns no inventory, independent settlement graph, family roster or clock. Jobs and population remain bounded by existing physical and aggregate responsibilities. No new random namespace is needed for trade or wildlife. `lineage-surname` names the new founding lines. The save schema and geography versions are unchanged. See the module notes for additive fields and defaults. Distant anonymous population remains aggregate. Family records cover represented residents and discovery limits what the player sees.

## Measured results

The developer machine ran Python 3.14.2, pygame-ce 2.5.8 and the RTX 4060 Ti with the Windows OpenGL driver. Both arms loaded copies of the same pre-expansion market save with 88 NPCs. The timings include input, simulation, scene preparation, drawing and display swap at 1920×1080. Input follows a scripted 60 Hz clock with ten warmup frames. No simulation work is skipped. Loading, worker startup, a subsequent one-hour wait and verification are timed separately.

| Movement sample | Mean FPS | p95 ms | p99 ms | Worst ms | Frames over 16.67 ms |
|---|---:|---:|---:|---:|---:|
| Python, three 480-frame runs | 86.72 | 13.64 | 28.59 | 490.94 | 28 of 1,440 |
| Blood, three 480-frame runs | 97.14 | 13.30 | 21.91 | 122.68 | 27 of 1,440 |
| Python, one 3,600-frame run | 89.76 | 15.11 | 24.36 | 930.04 | 105 of 3,600 |
| Blood, one 3,600-frame run | 95.49 | 14.86 | 20.21 | 125.64 | 99 of 3,600 |

For the short runs, the columns are medians of the three runs, except that deadline counts are totals. **Sustained 60 FPS was missed.** In the longer run, presentation averaged 9.75 ms in the preview. The first NPC update took 103.08 ms and the median subsequent update took 7.00 ms. Of 40 frames advancing game time, 30 ran late. The subsequent one-hour wait took 519 ms compared with 1,045 ms in Python. The preview worker took 422 ms to start before measured movement. An individual worst frame is sensitive to host scheduling.

The long walk crossed 121 tiles and issued 174 path requests. The separate untimed passes matched all 105 gameplay and database checkpoints in that comparison and 70 in the short comparison. A fixed visual replay matched all 75 frames pixel for pixel. This compares the two implementations of the expanded rules. The prior release had different rules and the difference between these arms cannot be attributed solely to the new kernels.

### Live change of season

The `--season-end` option stages a disposable copy three minutes before midnight using safe offline advance, preserving player vitals. It marks that night's encounter as resolved because a real combat pause prevented the first probe from reaching midnight. This capital had no prepared farm parcels. The benchmark planted 50 beds on nearby open soil from existing market seed. It ran alongside other validation, so treat this single run as a stress check.

The moving replay went from minute 43,197 to 43,202 with 88 NPCs, four households, three settlements and 39 animal cohorts. All four new adapters ran during movement. They covered three town forecasts, household hardship in three settlements, crop and wildlife batches and 149 pair evaluations. The normal daytime benchmark still requires the forestry/field search and labor kernels. The seasonal case instead requires the new seasonal calculations. It checks every executed batch against Python.

| 480-frame season crossing | Mean FPS | p95 ms | p99 ms | Midnight frame, ms | Missed deadlines |
|---|---:|---:|---:|---:|---:|
| Python | 89.84 | 12.57 | 29.65 | 254.71 | 9 |
| Blood | 96.80 | 11.95 | 21.65 | 158.23 | 9 |

All 71 checkpoints matched with zero native errors or fallback. The largest spike was at the seasonal boundary in both arms. The next performance pass should measure all systems sharing this boundary and prepare read-only inputs in advance while preserving commit order.

The first Fast Gate caught oversized crop sprites. The final sheet uses a shared 0.8-tile square in both renderers, with a regression check for all five live and remembered bounds. The original readability tests remain unchanged. Repeating the 480-frame crossing after the correction gave 86.13 FPS in Python and 95.46 FPS with Blood. The midnight frame took 296.63 ms and 157.31 ms respectively. Python missed 11 deadlines and Blood missed eight. All 71 checkpoints and the separate 75-frame pixel comparison matched again.

## Verification and limitations

- Release-mode Blood compilation passed with 85 package tests, including cached tests. The Windows worker suite passed 268 tests. Other runs included 473 integration tests, 148 focused checks, the save verifier and a 120-day full-policy smoke soak with no invariant errors. Suites overlap. A separate DLL-absent run passed with native-only tests skipped.
- A new wilderness world with seed `worldseed` matched across creation, movement, waiting, stock Python reload and continued play. The single paired creation run took 25.83 s in Python and 5.55 s through the preview under concurrent validation load. This is a smoke measurement. The 1080p preview also created, closed and resumed a disposable game.
- The ordinary market matched at the initial state and every hour through 24 hours. Four 30-day full-policy advances also matched the authority digest, saved simulation validation and four generated or modified database tables. The season checkpoints use coarse offline progression. The new adapters verified 787 batches in the year replay, with no errors or fallbacks. The dedicated field, estate, payroll and rivalry scenarios exercise behavior absent from a one-faction street.
- A controlled century of family updates reached seven generations. A ten-year population trial retained all 27 species at every annual checkpoint. Neither is a full campaign balance test. The isolated family pass was slower through the worker. The larger 1,000-worker salary and training batch improved. See the individual reports for timings.
- Development checks exclude full release packaging certification and a century of the entire simulation. Keep dense population expansion behind further profiling. First investigate NPC work that coincides with a minute boundary, then submission and presentation costs on ordinary frames.

## Reproduction

Use a fresh log directory. All replay tools work with disposable copies. Use the current checkout for both arms since the gameplay rules have changed. The tests for blocked roads, competing markets, manufacturing, estates and habitat stress cover paths that a single market can miss.

```powershell
$env:PYTHONHASHSEED = '42'
New-Item -ItemType Directory -Path logs/civilization
python -u tools/run_ci_check.py --name fixture --timeout 120 -- python -c "from pathlib import Path; from tools.bench_market import _prepare; _prepare(Path('logs/civilization/market.db').resolve())"
$base = 'logs/civilization/market.db'
python -u tools/run_ci_check.py --name systems --timeout 150 -- python -m unittest tests.test_blood_husbandry tests.test_blood_industry tests.test_blood_markets tests.test_family_kinship tests.test_crop_growth_art
python -u tools/run_ci_check.py --name day --timeout 210 -- python tools/check_blood_day.py --base $base --output logs/civilization/day.json
python -u tools/run_ci_check.py --name year --timeout 210 -- python tools/check_blood_civilization.py --base $base --seasons 4 --output logs/civilization/year.json
python -u tools/run_ci_check.py --name market --timeout 390 -- python tools/bench_blood_frames.py --base $base --seconds 60 --rounds 1 --hz 60 --verify --output logs/civilization/long.json
python -u tools/run_ci_check.py --name season --timeout 390 -- python tools/bench_blood_frames.py --base $base --season-end --rounds 1 --hz 60 --verify --output logs/civilization/season.json
python -u tools/run_ci_check.py --name save --timeout 150 -- python tools/check_blood_preview.py --seed worldseed
```
