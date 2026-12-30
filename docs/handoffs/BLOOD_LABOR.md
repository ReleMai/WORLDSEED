# Labor allocation at the seasonal boundary

[Research index](../research/BLOOD_RESEARCH.md) · [Timings and state comparisons](../evidence/blood/labor.json) · [Previous farm and market work](BLOOD_FREIGHT.md) · [Windows diagnostics](../research/PYTHON_CRASHES.md)

The controlled test found a **23.5% reduction in Blood reservation time** and a **71.4% reduction in Python reservation time**. These measurements cover one part of midnight processing. Even the fastest median below exceeds the entire 16.67 ms display budget. The pending [1080p study](../research/FRAME_VALIDATION.md) is separate.

| Forced reservation for three towns | Earlier implementation at `e4a6a77` | Current implementation |
| --- | ---: | ---: |
| Python, median of ten calls | 158.94 ms | 45.46 ms |
| Blood preview including Python preparation and transfers | 48.41 ms | 37.06 ms |
| Blood worker supply requests per pass | 18 | 1 |
| Recipes requiring a separate public stock check in Blood | 816 | 48 |

## Why this was expensive

A first Python profile showed 834 calls to check worker supply, including repeated scans of chests, salvage recipes, household purchasing power and 58 searches across the settlement's entire fixture list for station IDs. A preview profile put 36 ms of an instrumented 113 ms into worker material preparation. The profiles include instrumentation costs and do not supply the medians above.

* [Economy](../../worldseed/systems/economy.py) groups adult workers and property containers by town once during the daily pass. The groups contain references to the actual people and stores. Each town sees its live balances. New arrivals and same-day rebinding can still run independently. A profession with neither workers nor available labor is removed after the apprenticeship decision.
* [Worker quotes](../../worldseed/systems/professions_supply.py) share station identities, work positions, tools, relevant tag candidates, budget and price reads for one reservation. The scope closes on exceptions and before production. Each candidate still gets its own unspent budget. Nothing is withdrawn until execution.
* [Blood](../../tools/blood_terrain/labor_jobs.blood) computes local demand, public eligibility, per-input shortage penalties and fixed-material readiness for every active job. Market pressure cannot revive a private order or an order with no demand. A ripe field can still receive a named worker even with a full market. The same fixed input result covers simple public recipes. Separate checks remain for catalysts and tagged substitutes.
* [The adapter](../../tools/blood_terrain/labor_supply.py) sends all active professions' supply quotes together. It omits impossible salvage sources. A negative answer can reject a candidate early. Positive answers still require the worker's own containers and physical station. Existing whole-crew and representative allocation remain in Blood. The game commits assignments and owns stock, wages, property, physical actions and history.

## Method and exactness

The local comparison used Windows CPython 3.13.5, a release x86-64 Blood 0.0.27 library and hash seed 42. The primary run pinned the disposable shell and child processes to logical processor 19 while investigating [intermittent Windows exits](../research/PYTHON_CRASHES.md). A second run with Python development checks and no affinity restriction reproduced the same state and order digests. Machine load and affinity affect timing, so compare columns within one run.

1. Start from a private copy of the plan 19 Silverhaven fixture for `worldseed-market-0`. [Stage the season boundary](../../tools/check_blood_civilization.py) three minutes before midnight. The fixture contained 87 NPCs, 23 households, three settlements and 373 crops, including 50 planted by the setup.
2. Reload a separate copy per arm. Run 269 movement steps at 60 inputs per second in Python, alternating horizontal direction every 30 steps. At minute 43,199 install the selected labor implementation. The baseline used the earlier economy, profession and labor adapter code with the same game setup and backwards-compatible DLL. This isolates labor changes from new settlement layouts and earlier movement.
3. Reserve day 30 jobs for every town in ledger order once, then repeat ten times against that same market without advancing time or running production. The timings cover reservation calls and collecting ordered process IDs and worker counts. Loading, hashing, saving, rendering, and the separate dual-execution verification arm are excluded. This diagnostic does not simulate eleven days of work.
4. Compare the [authority digest](../../tools/market_trace.py) before work, after the first call and after all calls. Compare the complete ordered list of jobs and crew sizes on every pass. Both prior and current Python and Blood arms and the extra verification arm matched exactly. Blood verified all 572 labor exchanges in that arm with zero errors and zero fallbacks, including 613 demand rows per pass.

A preliminary unrestricted repeat completed the four timed arms but failed opening the verification copy. Python reported an unhashable dictionary in `physicalization._merge_cell`, followed by a locked temporary database during cleanup. Both full repeats described above passed. A clean repeat cannot establish crash resolution.

## Handoff

Mode 8 of `ws_labor_v1` takes a bounded request per town. The adapter limits the catalog to 4,096 processes per request, supply candidates to 8,192 and packet size to 240,000 integers. Oversized jobs keep the Python path. A malformed worker reply disables that adapter for the session. Rebuild the [preview library](BLOOD_TERRAIN.md#reproduce-on-windows) before testing. This work adds no save fields, random streams or UI routes. Existing workplace and assignment displays use the same ledger.

The native check reported 93 passing tests, including 84 cached results. The focused Python run passed 135 tests across labor, crafting, workshops, forestry, household finances, freight, careers, production and physical professions. [New coverage](../../tests/test_blood_labor.py) includes corrupted replies, order pressure, market tag overlap, input changes, failed quote cleanup, isolated town storage and the entire job catalog at five stock levels.

The next profiling priority is the remaining cost of worker-specific material selection, followed by the per-occupation request count for offers and crew distribution. Keep stock, wage and activity mutations in their current order. Test loaded settlements with different trade access before generalizing this one capital's timings.
