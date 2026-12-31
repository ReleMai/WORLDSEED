# Where WORLDSEED uses Blood

**The regular game runs the simulation in Python.** The [Windows preview](../../tools/play_blood_preview.py) sends selected calculations to a local Blood DLL in a child process. Python owns the clock, random draws, actor identities, regional plans, commands, inventories and saves. The worker receives numeric buffers and returns results. It cannot independently advance the world.

The [terrain DLL](../../tools/blood_terrain/package.blood) exposes 32 functions. Four remain for comparisons. The preview shares terrain, pathfinding and simulation functions between startup and live play. A session calls only the functions its workload needs.

[Decks and taverns](DECKS_AND_TAVERNS.md) adds rescue work to markets, species-specific team care to husbandry and patron decisions to industry. See [previous crew, ore and lodging work](TAVERN_VOYAGES.md). Room offers, physical entry, payment, permissions, sleep, storage and save validation run in Python. Keeper scheduling, movement and utility choices share the existing NPC pipeline.

## Which path runs

| Entry point | World creation or loading | During play |
|---|---|---|
| Regular launcher | Python | Python |
| Preview, eligible new wilderness character | Hybrid | Reuses the creation worker for the same simulation |
| Preview, other origins or resumed saves | Python | Starts a worker if the live checks pass |

[Creation](../../tools/blood_terrain/preview.py) requires worldgen 9, hydrology 2, river and coast morphology 2, resourcegen 5, settlement plans 22, routes 4, 32-cell chunks, preparation radii of 8 and 2 chunks and no mod manifests. [Play](../../tools/blood_terrain/play.py) independently checks for an unmodded world with worldgen 9 and settlement plans 17 through 22. Failed eligibility checks or an unavailable DLL select Python for that phase. The temporary hooks support one simulation per process.

Both launchers share the [updated renderer](BLOOD_PATH_RENDER.md). Python selects the scene, orders commands and composes the UI. The preview sends sprite rectangles and their authorized clips to Blood for vertex generation. OpenGL runs the shaders. No pixels or GPU resources cross the Blood worker boundary.

## Live simulation

[Autonomous shipping, pumps and player employment](COASTAL_FLEETS.md) reuse five existing worker exports. Rebuild the preview library to enable their added operations.

| System and adapter | Blood calculation | Python responsibility |
|---|---|---|
| [Time and routines](../../tools/blood_terrain/schedule.py) | `ws_schedule_v1` merges hour and fixed-tick boundaries for advances up to 30 days and builds daily intervals across midnight. | Chooses shifts and leisure from identity and live needs. [Runs each effect](../../worldseed/sim/engine.py) in order, including hourly effects before coincident local ticks. |
| [NPC activation](../../tools/blood_terrain/activity.py) | [`ws_window_v1`](../../tools/blood_terrain/window.py) retains up to 4,096 relative positions, accepts changes and returns elevation-aware distance tiers. | Selects local buckets, checks life, indoor status and current tasks, preserves actor order and decides who ticks. |
| [Goals and job offers](../../tools/blood_terrain/decisions.py) | `ws_decisions_v1` scores up to 4,096 combined [goal and routine requests](../../tools/blood_terrain/routines.py) at the fixed tick minute. It respects saved deadlines, applies urgency and route exclusions, keeps the current goal on a close call and ranks jobs by priority, demand and stable IDs. | Supplies needs, urgency and route history. Builds tasks from the labor and station results below and applies reservations. |
| [Forestry and farming](../../tools/blood_terrain/extraction.py) | `ws_extraction_v1` enumerates unclaimed tree search rings and filters field cells against obstacles, gates and roads. Logging can also reuse the dense terrain and surface kernels below. | Reads actual trees, claims and plots in order, stops the search, validates the chosen target and applies harvest, depletion and transfers. |
| [Indoor paths](../../tools/blood_terrain/interior_paths.py) | `ws_interior_v1` builds a visibility graph from current geometry and uses distance and turn costs in A*. Walking treats missing floor as a solid obstacle. | Supplies walls, furniture and floor voids, rechecks selected segments and handles new or redirected routes. Modular homes and unsupported geometry use Python. |
| [Indoor movement](../../tools/blood_terrain/interior_paths.blood) | `ws_indoor_move_v1` resolves player and NPC axis sweeps against walls, furnishings and voids on supported registered plans. | Rechecks the endpoint, updates coordinates and handles facing, exits and portals. |
| [Indoor execution](../../tools/blood_terrain/execution.py) | `ws_execution_v1` retains collision geometry for up to 128 floors. It follows up to four corners per resident for up to 512 routes, including negative rounding, obstacle sliding and blocked-route decisions. | Rechecks the current plan, position, waypoints and obstacles at the actor's turn. Commits facing, world alignment, portal transitions and consequences in order. |
| [Outdoor NPC paths](../../tools/blood_terrain/outdoor.py) | `ws_outdoor_v1` builds a terrain cost table and runs bounded A* on an 81×81 grid. Up to 24 short pending routes [share a request](../../tools/blood_terrain/outdoor_group.py). Live changes trigger corrections and oversized traces use an individual search. | Checks live costs in traversal order, including occupancy, locks, hazards, crossings and weather. Handles unsupported requests or a 64-pass limit and commits movement. |

## Farms, markets and named families

[Market wards](BLOOD_MARKET_WARDS.md) extends the [first farming and industry pass](BLOOD_CIVILIZATION.md) with results for new and legacy towns.

| System and adapter | Blood calculation | Python responsibility |
|---|---|---|
| [Husbandry](../../tools/blood_terrain/husbandry.py) | `ws_husbandry_v1` calculates [ox, draft horse, mule and donkey condition and ration use](DRAFT_ANIMALS.md), channel flow, irrigation, weeds, vermin, stage-specific growth, nutrient uptake and separate root and deep soil water balances, fallow recovery, wildlife health, births, losses and dispersal. | Supplies local weather, freshwater intakes, crop and habitat identities and commits soil changes and individual reconciliation. |
| [Production](../../tools/blood_terrain/industry.py) | `ws_industry_v1` computes [patron drinking, spending, room bids and gambling stakes](TAVERN_LIFE.md), [ore assays, crushing recovery and furnace quality](ORE_GRADES.md), [mine service requirements](SPECIALIST_CREWS.md), works backward through finished orders, ranks apprentices, selects [steward duties, grades and hourly wages](PLAYER_EMPLOYMENT.md) and calculates shift pay, trade training and skill progress. | Selects eligible jobs and ingredients, reconciles crews, pays from existing cash and completes physical work. |
| [Markets](../../tools/blood_terrain/markets.py) | `ws_markets_v1` computes [rescue progress and weather holds](SHIP_RESCUE.md), [sailor watches, provisions, wages and steering](SHIP_HOUSEHOLDS.md), [parcel capacity and loaded movement speed](HANDS_AND_HARBORS.md), ranks directed bids and sponsors, packs cargo, calculates ferry and skiff handling limits, ocean export bids and hourly sailing progress, grades workmanship, sizes funded sourcing orders, quotes famine relief, measures hardship and computes rivalry. | Supplies real roads, keeps guild accounts and private freight, applies ordered commitments, debits and settles cargo and uses migration results from the society kernel. |
| [Kinship](../../tools/blood_terrain/kinship.py) | `ws_kinship_v1` scores marriages, courtship, births, inheritance shares, commercial rents and hardship offers among relatives. | Supplies ancestry, family relationships and deterministic rolls. Retains family history, personal wealth, civic titles and property bindings. |

## Additional systems in the preview

These are individual calculations within the game. A system can use several functions. The [latest results](BLOOD_EXECUTION.md) separate throughput, long frames and startup overhead.

| Function | Blood calculations | Remaining Python work |
|---|---|---|
| [Local terrain and interiors](../../tools/blood_terrain/spatial.py) | `ws_spatial_v1` resolves road and gate access, raised decorations, collision, vegetation clearance, dry and wet costs on up to nine loaded chunks per request, plus indoor door and stair clearances. | Reads resident chunks and live hazards, handles property access and resource depletion, binds actual furnishings and storage. |
| [Rendering](../../tools/blood_terrain/view.py) | `ws_view_v1` clips visible rectangles, calculates texture coordinates and expands each sprite to six vertices in GPU buffer order. | Determines visibility, art, layout, occlusion and animation. The graphics thread owns textures, shaders, draws and presentation. |
| [Labor and markets](../../tools/blood_terrain/labor.py) | `ws_labor_v1` calculates occupation pools, job priority, labor shares, represented workers, access ordering, logging targets and market prices. [Supply checks](../../tools/blood_terrain/labor_supply.py) include cargo capacity, budgets and salvage. Public orders reserve exact inputs and catalysts before checking remaining units against one material tag. | Determines candidate occupations, resolves tool identity and overlapping material tags, checks physical access and commits orders, payments, stocks, station leases and carried goods. |
| [Drainage and planning](../../tools/blood_terrain/nature_world.py) | `ws_nature_v1` solves bounded connected watersheds, discharge and hierarchy. Scores civilization opportunities, fits foundations and resolves site competition. [Route selection](../../tools/blood_terrain/nature_routes.py) finds neighbors, a sparse backbone and limited redundant edges. | Prepares shared boundaries, handles large windows, runoff inputs, physical travel costs, ownership, crossing damage, saved versions and plan identities. |
| [Ocean lanes](../../tools/blood_terrain/seaways.py) | `ws_roads_v1` searches the bounded approach grid and `ws_sparse_v1` returns elevations along the resulting corridor. | Checks exact water access, street condition and live obstructions. Owns the lane, ship title, escrow, cargo, refit and settlement of freight fees. |
| [Environment](../../tools/blood_terrain/nature_environment.py) | The same function evaluates six weather slots per front, fire pressure and spread candidates, [finite water flow, cave surveys and mine face quotes](DEEP_WORKINGS.md), and [pump output, fuel, wear and shared outlet capacity](POWERED_DRAINAGE.md). | Supplies the physical climate, source cells and randomness. Applies changes in simulation order. |
| [Wildlife](../../tools/blood_terrain/nature_wildlife.py) | Individual wildlife needs and [movement and home selection](../../tools/blood_terrain/nature_wildlife.py). | Controls habitat, individual identities, promotion and demotion, collisions and effects. |
| [Discovery geometry](../../tools/blood_terrain/nature_routes.py) | Circular sight masks and intermediate ray offsets for radii up to 16 cells. | Checks actual opacity in order and owns visibility, player knowledge and memories. |
| [Combat and metabolism](../../tools/blood_terrain/society_body.py) | `ws_society_v1` calculates attack chances and injury, armor, bleeding, digestion, survival energy and resident metabolism. | Chooses actions, rolls RNG in sequence, records injuries, resolves kills, rewards and inventory consequences. |
| [Health, population and factions](../../tools/blood_terrain/society.py) | Disease emergence scores and outbreak counts, mortality, migration destinations, mobilization, supply, tax and faction power. | Owns contact and infection state, family events, household transfers, diplomacy, territory, conflict decisions and supply ledgers. |
| [Player building and crafting](../../tools/blood_terrain/society_work.py) | Ingredient matching, material and finish grades, roof support, structural decay and bounded built-room checks. | Selects recipes, tools and content, moves materials, creates items and applies changes to the world. |
| [Law, dialogue and history](../../tools/blood_terrain/society_public.py) | Guard strength, enforcement, fines, heat, relationship changes, local standing, intimidation, archive aggregation and stable legend ranking. | Determines legal and social consequences, manages quests and knowledge, creates and formats events and owns archive persistence. |

## New wilderness world

Startup adapters end when creation finishes. Live adapters then install their own bounded terrain, route, ecology and discovery calculations. Ordinary exploration continues to use the Python world loader. Logging reuses `ws_sample_v1` and `ws_surface_v2`. Ocean charts reuse `ws_roads_v1` and `ws_sparse_v1`.

| Stage | Blood calculation | Python responsibility |
|---|---|---|
| [Terrain and climate](../../tools/blood_terrain/sample.blood) | `ws_sample_v1` evaluates 21 landform, climate and fertility values per cell for dense grids, including drainage inputs. | Supplies [seeded geometry, lattice values and winds](../../tools/blood_terrain/tables.py). Supplies drainage inputs to the shared solver and builds coastal plans. |
| [Regional planning](../../tools/blood_terrain/regional.py) | `ws_sparse_v1` samples the same fields at up to 2,048 selected points. | Predicts useful coordinates and assembles plans from the native scores and competition results. |
| [Spawn](../../tools/blood_terrain/spawn.py) | `ws_spawn_v1` combines opportunity flags, counts reachable cells and scores each 29×29 neighborhood. | Supplies real tiles and resources, checks farther timber, controls candidate order and picks the start. |
| [Surface](../../tools/blood_terrain/surface.py) | `ws_surface_v2` classifies 32×32 chunks including land cover, ocean depths, wetlands, lakes, oxbows and banks. | Resolves delegated channel and shore cells, coastal mouths, caves and site overlays. |
| [Resource placement](../../tools/blood_terrain/resources.py) | `ws_resources_v1` filters seasonal tree and ground candidates against habitat and placement budgets. | Supplies rolls, applies rarity, weights and cross-chunk spacing, and stores the result. |
| [Settlement environment](../../tools/blood_terrain/settlements.py) | `ws_sites_v2` computes 64×64 blocks of slope, relief, soil, water, flood risk, farmland, resource potential and two travel costs. | Supplies prepared drainage geometry, handles mouth overrides and missing data, and selects parcels. |
| [Roads](../../tools/blood_terrain/roads.blood) | `ws_roads_v1` searches local streets and route corridors up to 512×512 cells. | Owns the strategic graph, endpoints, existing roads, exclusions, crossings and persistent route identity. |
| [Worksites and entrances](../../tools/blood_terrain/buildings.py) | `ws_worksite` finds the boundary, center, gate and fixture positions and ranks nearby roads. `ws_frontages` searches from candidate doors to streets. | Selects legal placements, accepts access paths and records them in the regional plan. |
| [Building layout](../../tools/blood_terrain/construction.py) | `ws_construction` computes wall connections, landing clearance, fixture choices and connected rooms. | Chooses materials and places pieces with stable IDs. Player construction uses the separate society calculations above. |
| [Wildlife initialization](../../tools/blood_terrain/entities.py) | `ws_entities_v1` scores habitat suitability for missing surface species from a shared 4×4 survey. | Reads the terrain, draws cohort sizes, finds spawn positions and creates individuals. |

## Experiments outside normal preview play

- The earlier `ws_potential_v1`, `ws_sites_v1` and `ws_surface_v1` are comparison paths in the [living-world](../../tools/bench_blood_living.py), [settlement](../../tools/bench_blood_settlements.py) and [surface](../../tools/bench_blood_surface.py) tools. The [previous gameplay configuration](../../tools/bench_blood_play.py) uses `ws_activity_v1` for full position transfers. The preview [checks all exports](../../tools/blood_terrain/worker.py) at startup.
- [`ws_assign_flow_v1`](BLOOD_FLOW.md) selects downstream neighbors in a **separate benchmark DLL**. The preview now solves supported connected grids with the nature function in the main DLL.

## What still limits expansion

1. **Larger towns and staggered work shifts.** Measure the cost of assigning jobs, checking live walking costs and placing inventory on the same tick. Keep reservations, movement and equal-priority order deterministic.
2. **More active wildlife and farms.** Stress-test larger cohorts, drought, flood and fire with per-day conservation checks. A daily update must still reconcile the same animals, plots and soil.
3. **Trade, migration and war.** Test broken crossings, delayed deliveries, displaced households and shortages with additional towns. Keep the same sparse routes and one treasury per faction.
4. **Denser visible streets.** Profile command preparation, texture operations and GPU submission under rain and crowding. Keep visibility and discovered terrain separate.

There is no measured increase to the safe population or world-size limits yet. Python still coordinates each turn and owns the persistent game. Further conversion requires moving groups of dependent operations together, with exact ordered inputs and explicit changes that the game can validate before applying them.

## Run and verify

[Build the Windows DLL](BLOOD_TERRAIN.md#reproduce-on-windows) from the current checkout and launch [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat). Saves and settings stay in `.blood-preview/`. Check the console for each phase. Unsupported live requests can use Python. The launcher never retries a partially created world or repeats a player command. The worker closes on leaving the session.

Use the [bounded verification commands](BLOOD_EXECUTION.md#reproduce) for fresh starts, identical checkpoint replays and a stock Python reload. Inspect native call counts, fallbacks and errors alongside elapsed time. Separate worker startup, simulation, presentation and verification. Python caching and reduced transfer costs also contribute to end-to-end gains. A passing DLL-free CI run cannot establish native parity.
