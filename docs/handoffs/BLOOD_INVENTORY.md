# Where WORLDSEED uses Blood

**The regular game runs the simulation in Python.** The [Windows preview](../../tools/play_blood_preview.py) sends selected calculations to a local Blood DLL in a child process. Python owns the clock, random draws, actor identities, regional plans, commands, inventories and saves. The worker receives numeric buffers and returns results. It cannot independently advance the world.

The [terrain DLL](../../tools/blood_terrain/package.blood) exposes 22 functions. **Eleven support world creation, seven more support play and four remain for comparisons.** A session calls only the functions its workload needs.

## Which path runs

| Entry point | World creation or loading | During play |
|---|---|---|
| Regular launcher | Python | Python |
| Preview, eligible new wilderness character | Hybrid | Reuses the creation worker for the same simulation |
| Preview, other origins or resumed saves | Python | Starts a worker if the live checks pass |

[Creation](../../tools/blood_terrain/preview.py) requires worldgen 9, hydrology 2, river and coast morphology 2, resourcegen 5, settlement plans 17, routes 4, 32-cell chunks, preparation radii of 8 and 2 chunks and no mod manifests. [Play](../../tools/blood_terrain/play.py) independently checks for an unmodded world with worldgen 9 and settlement plans 17. Failed eligibility checks or an unavailable DLL select Python for that phase. The temporary hooks support one simulation per process.

Both launchers share the [updated renderer](BLOOD_PATH_RENDER.md). Scene selection, draw preparation and UI composition are Python code. OpenGL runs the shaders. No pixels or GPU resources cross the Blood worker boundary.

## Live simulation

| System and adapter | Blood calculation | Python responsibility |
|---|---|---|
| [Time and routines](../../tools/blood_terrain/schedule.py) | `ws_schedule_v1` merges hour and fixed-tick boundaries for advances up to 30 days and builds daily intervals across midnight. | Chooses shifts and leisure from identity and live needs. [Runs each effect](../../worldseed/sim/engine.py) in order, including hourly effects before coincident local ticks. |
| [NPC activation](../../tools/blood_terrain/activity.py) | [`ws_window_v1`](../../tools/blood_terrain/window.py) retains up to 4,096 relative positions, accepts changes and returns elevation-aware distance tiers. | Selects local buckets, checks life, indoor status and current tasks, preserves actor order and decides who ticks. |
| [Goals and job offers](../../tools/blood_terrain/decisions.py) | `ws_decisions_v1` scores ten goals, applies urgency and route exclusions, keeps the current goal on a close call and ranks jobs by priority, demand and stable IDs. | Supplies needs, urgency and route history. Checks labor, supplies and stations, builds tasks and handles reservations. |
| [Forestry and farming](../../tools/blood_terrain/extraction.py) | `ws_extraction_v1` enumerates unclaimed tree search rings and filters field cells against obstacles, gates and roads. Logging can also reuse the dense terrain and surface kernels below. | Reads actual trees, claims and plots in order, stops the search, chooses a target and applies harvest, depletion and transfers. |
| [Indoor paths](../../tools/blood_terrain/interior_paths.py) | `ws_interior_v1` builds a visibility graph from current geometry and searches for ordered waypoints. | Supplies walls, furniture and floor voids, rechecks selected segments and advances waypoints. Modular homes and unsupported geometry use Python. |
| [Indoor movement](../../tools/blood_terrain/interior_paths.blood) | `ws_indoor_move_v1` resolves player and NPC axis sweeps against walls, furnishings and voids on supported registered plans. | Rechecks the endpoint, updates coordinates and handles facing, exits and portals. |
| [Outdoor NPC paths](../../tools/blood_terrain/outdoor.py) | `ws_outdoor_v1` builds a terrain cost table and runs bounded A* on an 81×81 grid, including new passes when live costs change. | Checks live costs in traversal order, including occupancy, locks, hazards, crossings and weather. Handles unsupported requests or a 64-pass limit and commits movement. |

## New wilderness world

The startup hooks end when creation finishes. Ordinary exploration, later town generation and daily wildlife updates run in Python. Logging temporarily reuses two functions, `ws_sample_v1` and `ws_surface_v2`.

| Stage | Blood calculation | Python responsibility |
|---|---|---|
| [Terrain and climate](../../tools/blood_terrain/sample.blood) | `ws_sample_v1` evaluates 21 landform, climate and fertility values per cell for dense grids, including drainage inputs. | Supplies [seeded geometry, lattice values and winds](../../tools/blood_terrain/tables.py). Solves the connected drainage network and builds coastal plans. |
| [Regional planning](../../tools/blood_terrain/regional.py) | `ws_sparse_v1` samples the same fields at up to 2,048 selected points. | Predicts useful coordinates, ranks sites, resolves competition and chooses settlements and regional links. |
| [Spawn](../../tools/blood_terrain/spawn.py) | `ws_spawn_v1` combines opportunity flags, counts reachable cells and scores each 29×29 neighborhood. | Supplies real tiles and resources, checks farther timber, controls candidate order and picks the start. |
| [Surface](../../tools/blood_terrain/surface.py) | `ws_surface_v2` classifies 32×32 chunks including land cover, ocean depths, wetlands, lakes, oxbows and banks. | Resolves delegated channel and shore cells, coastal mouths, caves and site overlays. |
| [Resource placement](../../tools/blood_terrain/resources.py) | `ws_resources_v1` filters seasonal tree and ground candidates against habitat and placement budgets. | Supplies rolls, applies rarity, weights and cross-chunk spacing, and stores the result. |
| [Settlement environment](../../tools/blood_terrain/settlements.py) | `ws_sites_v2` computes 64×64 blocks of slope, relief, soil, water, flood risk, farmland, resource potential and two travel costs. | Supplies prepared drainage geometry, handles mouth overrides and missing data, and selects parcels. |
| [Roads](../../tools/blood_terrain/roads.blood) | `ws_roads_v1` searches local streets and route corridors up to 512×512 cells. | Owns the strategic graph, endpoints, existing roads, exclusions, crossings and persistent route identity. |
| [Worksites and entrances](../../tools/blood_terrain/buildings.py) | `ws_worksite` finds the boundary, center, gate and fixture positions and ranks nearby roads. `ws_frontages` searches from candidate doors to streets. | Selects legal placements, accepts access paths and records them in the regional plan. |
| [Building layout](../../tools/blood_terrain/construction.py) | `ws_construction` computes wall connections, landing clearance, fixture choices and connected rooms. | Chooses materials and places pieces with stable IDs. Player construction stays in Python. |
| [Wildlife initialization](../../tools/blood_terrain/entities.py) | `ws_entities_v1` scores habitat suitability for missing surface species from a shared 4×4 survey. | Reads the terrain, draws cohort sizes, finds spawn positions and creates individuals. |

## Experiments outside normal preview play

- The earlier `ws_potential_v1`, `ws_sites_v1` and `ws_surface_v1` are comparison paths in the [living-world](../../tools/bench_blood_living.py), [settlement](../../tools/bench_blood_settlements.py) and [surface](../../tools/bench_blood_surface.py) tools. The [previous gameplay configuration](../../tools/bench_blood_play.py) uses `ws_activity_v1` for full position transfers. The preview [checks all exports](../../tools/blood_terrain/worker.py) at startup.
- [`ws_assign_flow_v1`](BLOOD_FLOW.md) selects downstream neighbors in a **separate benchmark DLL**. The preview uses native terrain inputs and Python [hydrology](../../worldseed/world/hydrology.py), including depression filling, downstream assignment and accumulation.

## Where additional speed could matter

The [paired gameplay replay](BLOOD_PATH_RENDER.md) isolates the remaining long NPC ticks. These proposals need their own parity and capacity tests before increasing population or map budgets.

| Priority | Next calculation to evaluate | Possible gameplay benefit and check |
|---|---|---|
| 1 | Batch [walking costs](../../worldseed/systems/walking.py) and repeated [profession supply checks](../../worldseed/systems/professions.py). | Busier markets and shifts. Compare exact paths, door permissions and job assignments at shift change, plus the worst tick. |
| 2 | Batch remaining [scene preparation](../../worldseed/presentation/live_gpu_scene.py) from visible, already prepared data. Keep graphics resources on the display thread. | Denser streets on screen. Check frame-time percentiles, visual output and hidden-entity exclusions. |
| 3 | Batch [crop, fire and fluid](../../worldseed/systems/environment.py) calculations over active cells, then [wildlife](../../worldseed/systems/ecology.py) cohort updates. | Simulate drought, harvest losses and animal movement over a larger area. Compare stocks and populations at every daily boundary and after reload. |
| 4 | Evaluate [market](../../worldseed/systems/economy.py) and [route](../../worldseed/systems/route_planner.py) scoring for realized settlements. | Track how a bridge closure changes deliveries and prices across more towns. Check cargo, money and route identity. Keep distant populations aggregated. |
| 5 | Batch disease exposure and household needs within realized cohorts. | Larger settlements could respond to shortages and epidemics. Check population, disease transitions and individual promotion against the existing daily order. |
| 6 | Evaluate faction influence and supply on the existing route graph. | Larger patrols and conflicts could respond to broken supply lines. Preserve treasuries, crossing damage and territory history. |

Combat, player survival and crafting, disease, households, migration, factions, law, history, dialogue, discovery, UI and persistence remain Python-led. Keep commands and mutations under one authority even when moving arithmetic.

## Run and verify

[Build the Windows DLL](BLOOD_TERRAIN.md#reproduce-on-windows) from the current checkout and launch [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat). Saves and settings stay in `.blood-preview/`. Check the console for each phase. Unsupported live requests can use Python. The launcher never retries a partially created world or repeats a player command. The worker closes on leaving the session.

Use the [bounded verification commands](BLOOD_PATH_RENDER.md#reproduce) for fresh starts, identical checkpoint replays and a stock Python reload. Inspect native call counts, fallbacks and errors alongside elapsed time. Separate worker startup, simulation, presentation and verification. Python caching and reduced transfer costs also contribute to end-to-end gains. A passing DLL-free CI run cannot establish native parity.
