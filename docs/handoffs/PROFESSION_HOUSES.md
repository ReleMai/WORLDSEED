# Work buildings, shop freight and simulation time

[Research archive](../research/BLOOD_RESEARCH.md) · [Verification and samples](../evidence/blood/premises.json) · [Windows isolation](../research/PROCESSOR_ISOLATION.md) · [Next systems](../research/MINES_AND_WATER.md)

## Finding a new logging lodge

Start a fresh **Capital — city gates** game with seed `worldseed-market-0`. Silverhaven has a real logging workplace on the timber parcel. Look for its sign, tool rack, timber and trees. The building uses the existing woodland lodge art at full building scale. Visit during the workday. Workplace access and a worker's right to open a chest are separate permissions.

Hold **Ctrl** over a visible building for its registration day. Inside, hold **Ctrl** over a visible patch of floor to see the four most recent recorded events. Deliveries, withdrawals, sales, inheritance and observed condition changes leave entries. The public card withholds internal activity and inventory. Registration records when the civic ledger first saw the enclosed address. It cannot reconstruct an unknown construction date. Historic entries are not fabricated for earlier saves.

## From parcel to production

* Old forestry and quarry lots drew a hut or shed as a single outdoor object. Plan 20 gives each eligible lot one enclosed, road-connected workplace. Logging camps have a joinery bench, managed trees and stock storage. Mine offices have ore handling, tools and storage. A mouth identified by the cave generator stays outside the building. A mine office cannot create a deposit, tunnel or shaft.
* The same structure ID controls rooms, employment, access, storage, deeds and rent. Foresters and miners prefer their actual workplace for returns. Household storage remains available when a store is full or inaccessible. An actor must reach an indoor fixture to complete an ordinary transfer. Joiners can use the lodge bench. Commercial purchases preserve operating stock. The mining office uses the existing miners' terrace art.
* Lodge doors follow 05:00–18:00 hours and mine offices 06:00–19:00. Staff retain authorized entry. A picked or forced lock keeps its prior state. Fields, pens and street stalls remain outdoor activities. The barn now handles farm storage and its grain sacks support seed saving without a separate miniature shed.
* [Enclosed shop freight](SHOP_FREIGHT.md) follows a merchant from the sales counter to a real chest, through the public exit and onto a wagon. The 32-step street limit, volume, prices, ownership and return rules apply. Ground-floor stock is eligible. Individual porter animation, upstairs pickup and player outbound consignments remain open.
* [Labor](BLOOD_LABOR.md) moves market pressure and material shortage scoring into the native preview and batches repetitive supply work. [NPC execution](BLOOD_NPC_TICKS.md) moves storage approach selection into Blood and reduces repeated collision and outdoor routing work. Ordinary play retains Python. Python owns the schedule, authorizations, inventory, saving and commits of simulation effects.

## What the measurements mean

| Controlled comparison on the same plan 19 world | Earlier | Current |
| --- | ---: | ---: |
| Labor reservation for three towns, Python | 158.94 ms | 45.46 ms |
| Same reservation, Blood preview | 48.41 ms | 37.06 ms |
| Ten market NPC updates, Blood preview | 257.78 ms | 249.67 ms |
| Ten seasonal NPC updates, Blood preview | 339.35 ms | 334.48 ms |
| Midnight NPC call alone, Blood preview | 40.31 ms | 40.46 ms |

These isolate separate changes on separate pinned processors. The midnight NPC spike was essentially unchanged. The following measurements instead compare the two current backends on a fresh plan 20 world.

| Plan 20, whole simulation advance | Python | Blood preview |
| --- | ---: | ---: |
| First market minute | 83.88 ms | 40.37 ms |
| Season boundary at minute 43,200 | 143.89 ms | 94.62 ms |
| Worst sampled minute in the seasonal runs | 216.47 ms | 97.09 ms |

Windows, CPython 3.13.5, logical processor 4, Blood 0.0.27. Three paired trials per scene alternated order. Each ran 900 scripted inputs at 60 Hz, producing ten advancing calls to `RealtimeSimulationDriver.pump`. The first two rows are medians. The clock started at minute 480 or 43,197. The spring test included 323 existing crops and 50 staged plantings. Timings include the simulation call and light instrumentation. Each scene had one matching final digest across its six runs and zero reported worker errors or fallbacks. Other tests were active on the desktop. Treat these as diagnostic measurements. The seasonal preview included a median 23.77 ms NPC call and 31.48 ms daily economy call. The 23.54 ms labor reservation is inside economy. Do not add it twice.

The spikes still exceed 16.67 ms. Next measure why a route was discarded, which door or claimant blocked it and how often the same ingredients were evaluated. Stage read-only work ahead of midnight only with explicit invalidation on changes to stock, prices, titles and workers. Preserve the final decision order. See the [deferred 1080p study](../research/FRAME_VALIDATION.md). No rendered trial was requested for this pass.

## Verification and compatibility

* The [door audit](../../tools/check_profession_houses.py) placed a permitted visitor at each threshold in a disposable copy. All 47 buildings across 20 functions passed entry, access to the primary indoor store, registration and exit. This includes 21 residences and three enclosed markets. A separate mining fixture covered the office absent from Silverhaven. This check grants temporary guest permission. It does not test an uninterrupted outdoor walk between all doors.
* [Regression tests](../../tests/test_profession_houses.py) cover locked doors, invitations, addressed return tasks, actual ledger transfers, observation, compaction and save defaults. All 25 synthetic layouts passed. Exact whole-plan comparisons covered those resource profiles and settlement ranks. Legacy plans retain their geometry. The scalar serialization of flat piece records matches the earlier recursive representation.
* Python and Blood matched 105 market and 76 spring checkpoints, a full day at 25 state checkpoints with four SQLite tables and a full 120 days at five seasonal checkpoints. Recorded worker errors and fallback counts were zero. Creation, movement, waiting, Python reload and further play matched on a separate fresh wilderness save. The plan 20 save passed the verifier and a separate one-seed 120-day soak passed its invariants.
* Local development checks passed 277 Blood-related tests, 72 construction and geography tests, 147 property and integration tests, compilation and content and visual audits. Suites overlap. Native tests passed 93 checks including cached results. Read the [processor investigation](../research/PROCESSOR_ISOLATION.md) before using this host for release validation. The full release and long-horizon tests remain outstanding.
* New saves use settlement plan 20. Worldgen 9, hydrology 2, routes 4 and schema 3 stay unchanged. Old properties load with unknown registration and no recent events. Freight adds a packed stage and optional exit ID. No new random streams or global shortcuts. Rebuild the preview DLL when moving the source to a different machine.
