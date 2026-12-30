# NPC routes and access to indoor storage

[Research index](../research/BLOOD_RESEARCH.md) · [Per-tick samples](../evidence/blood/npc-ticks.json) · [Display test plan](../research/FRAME_VALIDATION.md)

## What changed

1. A worker approaching storage now asks [Blood](../../tools/blood_terrain/interior_paths.blood) which side of the fixture has a clear route back to the exit. It tries south, east, north and west in that order. The worker can route around a bench or partition. A solid wall, blocked landing or missing floor can rule out a side. The [adapter](../../tools/blood_terrain/interior_paths.py) checks the chosen route against current room geometry and rechecks rejected requests with Python. It uses the existing `ws_indoor_move_v1` export with ten input words and 363 result words for this operation. Rebuild the [preview DLL](BLOOD_TERRAIN.md#reproduce-on-windows) with its adapters.
2. [Indoor routes](../../worldseed/systems/interiors.py) reuse inflated wall, solid fixture and missing-floor bounds within one path search. Tests retain the distinction between standing flush against an obstacle and travelling along a blocked tangent. The existing 256-entry approach cache now includes the floor version, layout and missing corners. Changes to a wing invalidate a cached approach even if the chest stays put.
3. [Outside](../../worldseed/systems/pathfinding.py), A* now uses two-dimensional keys on the current level and creates a world position only on first probe. It keeps the same cardinal order, cost query sequence, search limit, tie rules and stopping radius. There is no cross-actor cost cache. Occupants, damage and locks remain live.
4. The [preview](../../tools/blood_terrain/spatial.py) decodes each frequently visited street cell once in an 8,192-entry cache. It retains the address and original Blood projection, discards them whenever a grid is replaced, and checks the current chunk, terrain and live overlays on each probe. Tests remove a board, change the weather and evict the underlying chunk during successive walks.

This changes how NPCs find a place to work. Inventory transfer still requires the actor to enter the correct room and reach the fixture. Python owns permissions, actual movement, the work ledger and inventory. No new persistent fields, commands, random domains or simulation cadence.

## Where time went

In a diagnostic profile of ten active ticks around spring midnight in the plan 19 market, there were 144 outdoor route searches and 54,703 movement cost calls. In Python, calls to the movement cost function accounted for about 2.01 s of profiled time. The preview's spatial checks accounted for about 251 ms in the corresponding run. Profiler overhead is substantial. Use the timings below for the comparison.

## Paired measurements

Each row below measures only `NPCSystem.tick_update`. The first market tick includes initial occupation choices. The third tick of the season replay crosses midnight. The ten-tick figures are sums over ten simulated minutes. They exclude rendering, startup, player input processing and scheduled systems outside the NPC call.

| Median, ms | Python before | Python after | Blood preview before | Blood preview after |
| --- | ---: | ---: | ---: | ---: |
| First market tick | 146.45 | 127.79 | 64.38 | 60.32 |
| Ten market ticks | 715.11 | 581.55 | 257.78 | 249.67 |
| Midnight at the season change | 70.93 | 66.06 | 40.31 | 40.46 |
| Ten ticks around the season change | 1,185.35 | 1,043.52 | 339.35 | 334.48 |

Python saved 18.7% across ten market ticks and 12.0% across ten seasonal ticks. The corresponding preview savings were 3.1% and 1.4%. The single midnight NPC spike **did not improve** in the preview. The new median rose 0.15 ms, smaller than the variation between runs. A three-pair pilot before the street cache had also shown a 40.63 to 44.44 ms increase at midnight. The narrow 16.67 ms display budget is still at risk even before drawing.

The revised preview selected 32 fixture approaches on the market walk and four on the seasonal walk. Most of the time around the season change still goes to outdoor routing. Over ten ticks the median of those searches fell from 265.88 to 259.80 ms in the preview. Every one of the 24 final traces and 24 pilot traces ended with the same digest for its scene. The workers reported no errors or fallbacks. The timing runs checked final state separately from the request-by-request tests below.

Three pairs per scene and backend on Windows, Intel Core i7-14700K, CPython 3.13.5, Blood 0.0.27 x86-64. The test process and its children used logical processor 23 to limit variance during crash investigation. The desktop was shared. The comparison swapped the relevant routing and fixture methods from `e4a6a77` into the same development snapshot, sharing the rest of the game and the rebuilt DLL. It alternated order between pairs. An earlier experimental harness bypassed native routing in the old fixture method and was discarded.

Each trial opened a private copy of the same plan 19 Silverhaven checkpoint from `worldseed-market-0`. For the second scene, [stage_season_end](../../tools/check_blood_civilization.py) advanced another copy to minute 43197 with 373 crops, including 50 test plantings. The script fed 900 inputs at 60 Hz, reversing horizontal movement every 30 inputs. It measured calls with a monotonic timer and compared the final [authority digest](../../tools/market_trace.py) for each trial. The input frequency describes the script. No rendered frame rate was measured.

## Verification and limits

Three targeted runs on CPython 3.14.2 passed 123 interior and NPC tests, 101 navigation and schedule tests, and 52 preview tests. They include overlapping cases. Each used logical processor 22 for the test process. The 101 navigation tests also passed unrestricted with Python development checks. Two earlier 3.14 runs failed during fixture setup in settlement planning, once with an access violation in dataclass conversion and once with an unexpected iterator in a road calculation. The [Windows investigation](../research/PYTHON_CRASHES.md) remains open.

A separate deterministic comparison against the previous implementation matched 120 outdoor routes, including every cost probe in order. On 320 room layouts with varying wall and fixture locations, the selected storage faces and paths agreed with both the previous Python functions and Blood. All 640 native requests were checked, with zero errors or fallbacks. These checks cover the exercised layouts.

The [fixture tests](../../tests/test_blood_interior_paths.py) cover the four approach directions, a partition, a missing wing corner, an unreachable cupboard and invalid worker replies. The [household walk](../../tests/test_dev51_interior_floors.py) now starts four legal steps from the frontage. The old fixed offset put the resident inside another sealed house on plan 20. The test still requires entry, stairs, rest, morning departure and preserved cargo.

The next performance target is repeated outdoor planning around busy doors. Record which destination or blocker made a path invalid before attempting to reuse it. Any proposed optimization must preserve first-probe order and live checks at each step.
