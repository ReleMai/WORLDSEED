# Strategic ocean shipping routes

## Scope and authority

This extends the [mine-to-harbor work](MINE_TO_HARBOR.md) with autonomous coastal shipping. The engine hands its existing settlement planner to `RoutePlanner`. The fleet economy can ask for daily `ocean_lanes()`, resolve a particular voyage with `ocean_lane(origin, destination)`, or check present access with `ocean_open(lane)`. These are simulation preparation calls. Renderers, inspection and trade panels should only read the resulting fleet records.

[OceanRoutes](../../worldseed/systems/ocean_routes.py) derives one landing per eligible town from the regional settlement anchor. It uses the world's saved geography, prepared drainage cores and coastal mouth deposits. Where a settlement skeleton is prepared, the nearest street within 96 tiles must remain usable, including its linked infrastructure. A distant regional anchor can support a landing before the town has a detailed street plan. Access between the settlement and its shore is an aggregate transfer. The planner does not place new docks, invent roads or create a second town stock ledger.

The scheduler considers eight rotating origins each game day. Each can examine six nearby settlements and attempt the two nearest qualifying ports within 1,536 tiles of taxicab distance. Each chart allows return travel even if a new town later displaces the pair from the daily shortlist. Endpoints are sorted before solving. A lane's stable ID includes both settlements and every traversed cell, so outbound and homebound traffic share the same ID and opposite paths.

The chart uses a 16-tile hydrology lattice and favors deeper water. It requires all drainage cores in the endpoint rectangle to be prepared. It rejects an unprepared crossing instead of generating world data. The approach stays in the town's own core and reaches an ocean node within 96 tiles. Every traversed cell must pass the geological sea-level and coastal-deposit checks. A one-tile island can force a detour. The planner gives up after four searches, each limited to 160 path nodes and 12 nodes of lateral search margin. These limits can exclude valid narrow straits, ports across a drainage boundary and long detours. V1 through v7 geography remains untouched.

Hourly service checks changed terrain against saved and pending deltas, plus live street condition and built structures. A player skiff crossing a lane can hold a sailing until it moves. Current blockages suspend passage on the same chart. They do not rewrite base terrain or strand a return path under a new ID. Depth is a freight rating from 1 to 5 based on mean water depth. Base travel takes one hour plus one minute per tile moved before freight handling and sailing conditions.

## Blood and persistence

The [preview adapter](../../tools/blood_terrain/seaways.py) sends the cost grid to `ws_roads_v1` and batches exact geological elevations with `ws_sparse_v1`. No new worker ABI is needed for navigation. Verification compares every selected node and every returned elevation with the Python reference. Normal play falls back to Python after worker errors or invalid replies. Landing selection, coastline overlays, access checks and authoritative world updates remain in Python.

Geometry, access and coverage caches belong to one planner and are reconstructable. They hold at most 128 port entries, 128 street choices, 64 solved charts, 64 coverage records and 64 terrain checks. The voyage keeps its endpoints and lane ID in fleet state. Navigation adds no separate save fields, generation versions, random draws or migration.

## Validation

The [navigation regressions](../../tests/test_ocean_routes.py) include real v9 terrain, a subgrid headland, a complete land barrier, order-independent reconstruction, a rotating partner list, skiff movement, street and crossing closures, saved and pending terrain changes, unchanged legacy worlds, missing domains, native parity and an invalid-worker fallback. The following bounded development run passed all 29 tests on Windows with the worker present.

```powershell
python -u tools/run_ci_check.py --name seawayfinal --timeout 145 -- py -3.13 -X faulthandler -u -m unittest -v tests.test_ocean_routes tests.test_dev88_ports tests.test_blood_harbor tests.test_regional_civilization_routes tests.test_regional_transport_phase2 tests.test_regional_transport_phase3
```

On disposable copies of the v20 `worldseed-market-0` fixture, Silverhaven and Ashridge shared `ocean-lane:8d1f8951c3dcba7a687a2e0f`. Its 1,175 distinct cardinal cells were water, with depth rating 2 and base travel of 1,234 minutes. Inland Ravengate had no sea lane. The native solver checked 2,880 lattice nodes and 1,160 exact elevation samples, with both batches verified and zero fallbacks. Moving a real player skiff between (-1233, 400) and (-1233, 401) via `ports.sail` closed and reopened the route in Python, native and verification runs.

### Navigation timing

Five fresh fixture copies per mode were loaded with `tools.bench_market._copy` under Python 3.13 on logical processor 22. The native worker was already running. Each pass timed the first `ocean_lanes()` call, initial `ocean_open()`, 150 paired route lookups and access checks, then 30 more checks incrementing the terrain revision before each one. The table gives medians across copies. The warm and revision columns each use a per-copy median.

| Mode | Cold chart | Initial access | Warm lookup and access | Changed terrain revision |
| --- | ---: | ---: | ---: | ---: |
| Python | 49.70 ms | 3.32 ms | 0.078 ms | 0.98 ms |
| Blood preview | 16.94 ms | 3.40 ms | 0.080 ms | 1.00 ms |

Cold chart preparation fell by 65.9% on this particular coastline. The warm lookups use the same Python authority in both modes. These isolated timings exclude save load, worker startup, the rest of the daily economy, rendering and frame pacing.

The next physical step is a plan-bound dock and an exact last-mile porter task. Full release hardening and a rendered sailing trial remain separate checks.
