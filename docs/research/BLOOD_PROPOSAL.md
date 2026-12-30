> Historical source for the [research index](BLOOD_RESEARCH.md). Proposals and quoted instructions describe the original review. Current behavior is documented in the [engine inventory](../handoffs/BLOOD_INVENTORY.md).

# WORLDSEED — Blood Simulation Core integration plan

**Prepared:** December 30, 2026
**Repository:** [ReleMai/WORLDSEED](https://github.com/ReleMai/WORLDSEED)
**Reviewed baseline:** [main @ 2282102b4193efbdec8e88fc47ca9a48111c2e89](https://github.com/ReleMai/WORLDSEED/commit/2282102b4193efbdec8e88fc47ca9a48111c2e89)
**Game version in source:** 1.1.0 (Shadows & Steel)
**Status:** Architecture proposal and implementation backlog; no changes to the repository, no compiler installed, no benchmark or tests executed for this review.

## 1. Executive decision

Introduce an optional native computation subsystem, **Blood Simulation Core (BSC)**, beneath WORLDSEED's existing Python simulation. The goal is a larger, more interconnected world with more meaningful simulation per CPU-second, not replacing the game engine or moving every system into a new language.

The first release of BSC must be observational: given the same inputs, produce exactly the same result as the Python reference. It begins in a separate worker process, with automatic Python fallback before any live state is changed, and becomes a selectable production backend only after validation. Blood is currently early pre-alpha; its compiler, ABI behavior, and Windows runtime must be treated as experimental. The [release listing](https://github.com/anomalyco/blood/releases) reviewed showed v0.0.26 (December 28). Pin a verified compiler release and checksum; do not track dev automatically.

**Recommended first native kernel:** the deterministic hydrology priority flood and flow accumulation algorithms. The existing Python functions are numerical, bounded, testable, and largely independent of gameplay objects. Follow with the ecology cohort update (a low-risk recurring simulation), then tackle proven pathfinding, agriculture, NPC decision, logistics, and economy workloads. Keep Python's trusted gameplay rules and transaction ownership as the reference until each port independently earns adoption.

**Non-goals:** rewrite Python into Blood, replace Pygame or ModernGL, redesign controls or art, change existing world-generation algorithms, migrate saves or switch cryptographic libraries, add network services, or claim a fixed FPS gain.

## 2. What is actually in the repository

The current game is no longer the older Godot/C# project. It is a Python >=3.11 deterministic fantasy sandbox: pygame-ce, optional ModernGL/glcontext GPU path, JSON content registry, SQLite persistence, PyInstaller Windows builds, Inno Setup installer and Steam-ready Windows distribution instructions. The actual main branch is 1.1.0, not the older Dev75 milestone in the roadmap. See [pyproject.toml](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/pyproject.toml), [version](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/__init__.py) and [CHANGELOG](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/CHANGELOG.md).

| Layer | Actual owner / integration seam | Plan |
|---|---|---|
| Game commands, simulation | `worldseed/sim/engine.py` — Simulation, _advance_time, advance_realtime, advance_offline | Keep Python authoritative; inject optional backend into systems, not an independent world clock. |
| Entity/state store | `worldseed/entities/store.py`, `worldseed/systems/state.py` | Preserve dataclasses, stable IDs, component lookup and checkpoint shape. |
| Game-time | `worldseed/sim/realtime.py`, `worldseed/sim/timing.py`, `worldseed/core/clock.py`, `worldseed/core/scheduler.py` | Preserve fixed ticks, pauses, time advancement and event order. |
| Simulation fidelity | `worldseed/systems/lod.py` — LODSystem | Retain five tiers; grow capacity by batching and sparse active scheduling rather than simulating every actor individually. |
| NPCs and jobs | `systems/ai.py`, `npc_schedule.py`, `npc_metabolism.py`, `professions.py`, `activities.py`, `interiors.py`, `work_queue.py` | Extract deterministic score/growth/search math; keep activities, leases, doors, inventories and player-facing decisions in Python. |
| Geography | `world/generator.py`, `world/hydrology.py`, `world/region_blocks.py`, `world/world.py`, `systems/route_planner.py` | Native array and graph kernels, unchanged versioned geography and persisted cache rules. |
| Living ecology | `systems/ecology.py`, `resources.py`, `environment.py`, `disease.py`, `fishing.py` | Cohort growth, crop math and environmental numerical kernels. |
| Civilisation | `systems/economy.py`, `household_economy.py`, `workplace_logistics.py`, `caravan_freight.py`, `migration.py`, `family.py`, `settlements.py`, `settlement_growth.py`, `territory.py` | Regional candidate planning and aggregate simulation; preserve transactional and ownership authority. |
| UI / renderer | `worldseed/app.py`, `worldseed/ui/`, `worldseed/presentation/`, `run_worldseed_gpu.py` | No Blood rendering or UI rewrite. Use existing detached presentation data. |
| Persistence | `worldseed/persistence/database.py`, `validation.py`, state checkpoint_snapshot | SQLite and Python checkpoint behavior stay unchanged. |
| Test / performance | `worldseed/profiling.py`, `worldseed/labs/npc_jobs.py`, `tools/`, `tests/`, `.github/workflows/fast-gate.yml` | Reuse existing lab, replay, reference scenes, benchmark and integration test patterns. |

File paths beginning with systems/ or world/ in this table are relative to worldseed/. Other paths below are repository-relative.

### Existing fidelity and timing that must be preserved

| Existing tier | Current contract | Future native opportunity |
|---|---|---|
| A Immediate | <=64 cells (Chebyshev, with z-distance penalty); hourly decision cadence, physically managed actors have one-minute execution ticks | Path batches and score arithmetic; no remote autonomous mutation or reduced decision fidelity. |
| B Nearby | <=256 cells; three-hour AI, six-hour ecology profile; some active jobs still execute fixed ticks | Bounded job scheduling and navigation cache. |
| C Regional | Player's 512-cell region and immediate neighboring regions; daily AI/ecology profile | Named scheduled actors and household/cohort aggregate kernels. |
| D Distant | Realized distant space; 43,200-minute AI / 10,080-minute ecology profile | Sparse regional economic and ecological aggregates, event-driven catch-up. |
| E Potential | Unrealized space; no updates, deterministic generation only | Never instantiate the infinite world; generate upon explicit activation. |

These are the `LODSystem.PROFILES` values, not a claim every existing subsystem obeys every profile. Some systems have independent hourly/daily behavior. Preserve the effective cadence actually implemented per subsystem; any future cadence change is a separately designed gameplay change. `config.py` sets a one-minute simulation tick, 360-minute active replay limit, five-minute realtime catch-up cap, 30-day normal offline cap, and current default 1.5 wall seconds per game minute. Offline policies off/safe/full differ intentionally; safe suppresses named mortality and full faction battle resolution. Do not let kernels invent a second clock or bypass these policies.

## 3. Performance evidence and prioritization

Existing historical data is especially valuable because it identifies a CPU bottleneck by workload rather than language preference.

### Dev92 native market experiment (historical; not a new benchmark)

From [ENGINE_BASELINE.md](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/handoffs/ENGINE_BASELINE.md): Windows 11, i7-14700K, RTX 4060 Ti, scripted native OpenGL, 72 named NPCs, 60 Tier A, local 3 towns / 607 residents vs. 27 towns / 6,177 total residents, with the additional residents aggregate, not individually simulated.

| Recorded measurement | 3 towns | 27 towns | Interpretation |
|---|---:|---:|---|
| Native 1080p median frame | 16.14 ms | 15.82 ms | Ordinary frame speed did not materially degrade from distant aggregate population in this fixture. |
| Native 1080p p95 | 21.01 ms | 20.74 ms | GPU/presentation optimization still matters separately. |
| Routine save | 34.33 ms | 34.88 ms | A native simulation kernel does not fix Python state copying or storage I/O by itself. |
| Hour boundary at minute 540 | 683 ms | 689 ms | Seven new chunks generated; tree search accounted for roughly 604–606 ms. |
| Arrival boundary at 1320 | 18.13 ms | 24.28 ms | Measure larger logistics loads before porting. |
| First midnight at 1440 | 193 ms | 6,604 ms | Initial route sync ~6,346 ms including claim sites ~5,541 ms in distant case. Not a recurring steady-state daily measurement. |

The historical trace found a 0.74–0.76 ms median simulation cost in warm frames, 53 NPC path requests and 8,472 candidate cost queries, and no chunk generation during measured movement. The large spikes were specific first-time preparation operations. The current `TerritorySystem` has changed: it creates placement-pending claims and materializes against prepared hydrology, so do NOT assume the old 6.6s spike persists. First remeasure cold and warm routes at the reviewed commit. Never replace a fixed algorithm with a faster wrong one just to improve a timing.

The older October M2 synthetic save probe recorded revised snapshot capture 14.56 ms at 1,000 NPCs and 198.27 ms at 10,000, versus 58.49 and 695.12 ms in its legacy comparison. [Raw M2 measurements](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/development/M2_PERFORMANCE_MEASUREMENTS_2026-10-13.json). This is evidence to track save and memory scaling separately, not evidence Blood would accelerate that work.

### Ranked candidate matrix

| Priority | Current code | Work to extract | Rationale / risk |
|---|---|---|---|
| P0 | profiler; market, hydrology, job lab, replay, soak tools | Fresh baseline, instrumentation and wiring | Essential prerequisite. |
| P1 | `world/hydrology.py:498–588` | Priority flood, flow destinations, accumulation, gradients | Bounded integer buffers, existing domain fingerprint parity; first bridge proof. Can accelerate cold generation, not warm rendering. |
| P2 | `systems/ecology.py:48–60` | Daily cohort counts/health per cell | Independent per cell given immutable species data; useful capacity proof for many realized cells. Reconcile animals in Python. |
| P3 | `systems/ai.py:244–350`; `systems/pathfinding.py:11–75`; `systems/hex_path.py`; `systems/route_planner.py` | Weighted local search, graph candidate routes, batched path requests | High potential if cost snapshots are cheap. Cost callbacks, topology changes, occupancy, tie-breaks and old save routes are traps. |
| P4 | `systems/environment.py:144–173`, :241–295; `world/climate_v8.py`; `systems/resources.py` | Crop/soil vector arithmetic, sparse fire spread, fluid updates, resource search | Keep physical weather/roof/terrain queries in Python initially; preserve integer operations and mutation order. |
| P5 | `systems/ai.py:414–524`, `npc_metabolism.py`, `npc_schedule.py`, `professions.py` | Needs and utility scoring, schedule eligibility, candidate job rankings | Stage-by-stage extraction, no new decision authority; higher complexity. |
| P6 | `systems/economy.py:496–554`, `household_economy.py`, `workplace_logistics.py`, `caravan_freight.py` | Aggregate capacity, price/shortage calculators, freight optimization | High scale benefit, high economic integrity risk. Python commits all transfers and claims. |
| P7 | `systems/disease.py`, `family.py`, `migration.py`, `settlements.py`, `settlement_growth.py`, `territory.py` | Regional demographic, contact, migration, site and growth proposals | Only after stable core; preserve named characters/history/ownership. |
| Separate | save capture, UI/rendering, pixel assets, combat execution, installer signing | Existing optimization streams | Out of scope for native core unless separate profiling justifies a future isolated kernel. |

Priority order is proposed based on separation and code review, not measured speed. If a current benchmark says the first kernel is already cheap, it remains a bridge experiment; prioritize the next measurable hotspot for adoption.

## 4. Proposed architecture

```text
Existing Python game / Pygame / ModernGL                 UI reads prepared state
            | commands                                          ^
            v                                                   |
     Simulation (authoritative time, commands, state, saves) ----+
            | owning subsystem: hydrology / ecology / AI / economy
            | captures typed, detached inputs + revision
            v
      SimulationKernelBackend contract
          |                         |
          v                         v
     Python reference       Blood worker adapter (experimental)
     always available        bounded queue / deadlines / protocol
          |                         |
          |                 standalone worker process
          |                   ctypes -> Blood DLL/SO
          |                         |
          +-------- validated result/delta --------+
                                                  |
                                            Python subsystem
                                      commit once; update indexes;
                                      emit existing events and save
```

Blood documents C ABI exports, shared library outputs and generated headers. See [FFI guide](https://github.com/anomalyco/blood/blob/dev/docs/guide/ffi.md), [Windows documentation](https://github.com/anomalyco/blood/blob/dev/docs/windows-bootstrap.md), [targets](https://github.com/anomalyco/blood/blob/dev/docs/targets.md), and [Python ctypes](https://docs.python.org/3.12/library/ctypes.html). Validate these behaviors against the pinned release rather than assuming dev docs exactly match it.

Two execution modes:

1. **Worker mode (required for experimentation):** one persistent, supervised process hosts the native library. Use a bounded framed request/reply protocol over pipes and, if profiling justifies it, explicitly owned shared buffers. No network listener, no Python objects crossing the boundary. Simulated jobs are pure computations. On malformed response, crash, timeout or ABI mismatch, discard the result and rerun the original Python operation on the untouched snapshot. Kill/join genuinely hung workers; limit restart rate; open a circuit breaker after repeated failures.
2. **In-process native mode (optional later):** use Python's ctypes.CDLL to call a verified DLL/SO with an explicit generated C signature. CDLL can release the GIL on native calls; that does not make Python game objects thread-safe. Only detached numeric buffers enter native calls. A native access violation cannot be reliably caught in Python, and a hung in-process call cannot safely be interrupted. Enable only after sustained worker-mode success and a separate risk decision; retain worker/Python options.

### Backend modes and synchronization

- `python` (default): no Blood installed or loaded; unchanged old behavior.
- `shadow`: Python results are authoritative. Recompute snapshots in a worker, compare before optionally reporting mismatches; bounded sampled jobs, never stall normal game indefinitely.
- `blood-worker`: selected allowlisted kernels only; per-kernel disable, timeouts, safe fallback.
- `blood-native`: later, per-kernel and per-platform allowlisted opt-in only.
- Proposed dev environment flag `WORLDSEED_SIM_BACKEND=python|shadow|blood-worker|blood-native`; optional per-kernel selection in diagnostic settings. Do not add a required installer dependency or alter save content when switching equivalent backends.

Capture inputs on the owning simulation thread. Record request ID, world/seed identity, logical minute, kernel/version, resource/region revision(s), and relevant registry contract fingerprint. Worker never changes state, advances time, writes SQLite, generates unprepared terrain or calls game callbacks. At the same intended simulation boundary, validate outputs (length, ID, ranges, version, revision, invariants); apply in a deterministic order exactly once to live dataclasses; regenerate or refresh transient indices via existing mutation APIs. Use precomputation only where result remains valid. Stale dynamic results are discarded and retried/fallback on a fresh snapshot. Do not race asynchronous computation against an authoritative tick or commit according to whichever task finishes first. UI may render the previous committed snapshot while busy, never a speculative state.

### Data layout and ABI

Prefer structure-of-arrays in contiguous fixed-width buffers, explicit capacities, checked dimensions and overflow behavior. Avoid serializing entire LivingWorldState every minute. Cache immutable lookup tables by content hash; duplicate only the fields an active kernel needs. For Python parity initially preserve source collection order and stable tie rules; do not gratuitously sort a sequence if its existing ordering affects behavior. For new deterministic algorithms define tie rules before implementation.

Example proposed API shape (not compiled Blood code):

```text
ws_abi_version() -> u32
ws_kernel_version(kernel_id: u32) -> u32
ws_capabilities() -> u64
ws_hydrology_flood_v1(request, elevation, output_filled, output_parent,
                      output_rank, capacities) -> status
ws_ecology_step_v1(request, cell_offsets, count, health, capacity,
                    reproduction, mortality, diet, out_count, out_health) -> status
ws_path_batch_v1(request, cost_grid, query_rows, route_offsets, route_cells,
                 result_codes, capacities) -> status
```

Use fixed unsigned/signed 32/64-bit scalars after checking Python ranges; signed or wider widths where negative/infinite sentinels exist. Sizes and alignment must match the actual generated header. Use size_t only where the pinned ABI requires it; verify ctypes.c_size_t, field offsets, pointer and integer widths on both hosts. `@export` functions and package FFI allowlists must follow release-matched documentation. No returning borrowed slices, cross-runtime frees, retained Python pointers, callbacks, unbounded buffers, hidden mutable globals or unvalidated result structs. Caller provides nonoverlapping aligned input/output storage kept alive throughout calls. A status code is separate from output counts: e.g. OK, INVALID, CAPACITY, OVERFLOW, UNSUPPORTED. After native calls inspect Blood's documented per-thread trap status immediately as appropriate; a success-like numeric return alone is insufficient. Verify thread enter/leave requirements from generated header before permitting a hosted worker thread. Start with stateless kernels and single-threaded worker; only parallelize after parity/stress.

Protocol independently versioned (e.g. BSC_ABI_VERSION=1). Validate magic, schema, endianness, byte lengths and maximum sizes before allocating. Do not use pickle/untrusted serialized Python objects, user-selected DLL paths or runtime downloads. If a new feature deliberately changes simulation, use an explicit feature/generation rule version; the fallback must implement that same rule or feature must remain disabled rather than silently alter outcomes.

## 5. Phase 0 — Baseline and instrumentation

**Goal:** establish a reliable comparison before touching behavior.

- Create proposed branch `experimental/blood-simulation-core` from reviewed SHA; update to current clean main and reconcile changes before actual implementation.
- Keep existing Python default unchanged and all normal Fast Gate checks passing.
- Add exclusive diagnostic stages for hydration sample/flood/flow/accumulate/pack; resource search cold vs warm; path cost snapshot/search/output validation; ecology grouping/kernel/reconcile; NPC schedule/decision/physical execution; economy/households/route refresh; save capture separately. Prefer existing RuntimeProfiler, bounded stage names and sample counts; measure end-to-end and don't add overlapping nested percentiles.
- Record CPU model/ISA, OS, Python/Blood version, commit, seed, content fingerprint, scene, counts, pace, trace flags, cold/warm, peak RSS (native and Python), output hash. Use equal optimized build configurations, stable hardware/power and repeat samples.
- Rerun existing market tests with network already prepared and newly connected, tree searches in prepared and unprepared terrain, startup, save capture, regional route refresh, 33-day connected settlements and multi-seed headless soaks.
- Capture current cost query counts, how many cells actually searched, grid snapshot overhead, native compute, IPC, queue delay, validation, application and total. If input preparation dominates, optimize Python preparation/caches before adding native code.

Existing commands (source-verified; run in your actual project environment, reviewed but not executed):

```sh
python -m pip install -e ".[gpu]"
python -m compileall -q worldseed tools tests
python tools/bench_hydrology.py
python tools/bench_worldgen.py
python tools/bench_movement.py
python -u tools/run_ci_check.py --name market-sim --timeout 360 -- python -u tools/bench_market.py --resolution simulation --boundaries --output logs/blood-baseline-market.json
python run_npc_job_lab.py --headless --scenario supply_chain --minutes 720 --output logs/blood-baseline-lab.json
python tools/replay.py tests/fixtures/golden_replay.json
python -u tools/run_ci_check.py --name soak-one --timeout 360 -- python -u tools/soak_matrix.py --years 1 --seeds 1 --policy safe --json
```

Use a fresh output directory and adjust deadlines from measured progress rather than weakening tests. Run existing native Windows market with display; headless timings are not native FPS. Rerun with `--policy full` in a separate controlled job. Longer soak_matrix runs require its explicit allow-long-run flag. Test execution CI must be cancelable and maintain separate fast and long suites.

**Exit:** baseline report attached to proposed branch with exact hashes, cold/warm data and reproducible commands; no behavioral diffs.

## 6. Phase 1 — Prove the bridge, then hydrology

### 1A. Toolchain/ABI spike

Build a tiny Blood library with one version query and one bounded integer-array transform; test from a standalone C harness and Python worker on Windows x64 and Linux x86-64. Use generated C header and test structure layout, bad lengths, non-overlap guards, empty input, integer extremes, multiple calls, repeated worker cycles, trap/status and deliberately killed worker. Confirm no runtime compiler requirement at play time. Windows is the primary product target; Linux is useful for CI/native testing. Steam Deck Proton should be tested against the packaged Windows build; a native Linux depot is separate scope.

Official build pattern (illustrative package identifier; create the package manifest and exports first):

```sh
blood check
blood test
blood build ws_sim --emit cdylib --emit-header ws_sim.h -o libws_sim.so
# On Windows:
blood build ws_sim --emit cdylib --emit-header ws_sim.h -o ws_sim.dll
```

Verify exact release flags, runtime exports and CPU requirements. Pin artifacts and digests; inspect installer / archive, use explicit version, and do not download compiler at game startup.

### 1B. Hydrology kernel

The actual `HydrologyGenerator.generate` samples elevation/moisture/runoff in Python, solves priority flood, assigns flow, accumulates runoff, computes gradient/watersheds, classifies rivers/floodplain, builds payload and canonical fingerprint. A standalone domain is 64 core nodes + 8 halo nodes on each side = 80×80 = 6,400 nodes; production `prepare_window` uses shared multi-domain computation for seams.

- Extract wrapper for existing `_priority_flood` and `_accumulate` first; then `_assign_flow` and `_channel_gradients`.
- Input prepared arrays only; preserve D8 neighbor enumeration and heap key (filled elevation, global y, global x, index). Preserve boundary insertion, flood ranks, sentinel -1 and accumulation sorting.
- Keep Python `_sample_grid`, `_watersheds` ID hashes, river classification, payload and cache commits until explicitly ported. BLAKE2b ID generation not replaced. Extend the same solver seam to prepared multi-domain windows, not independent per-domain solves that change overlap.
- Differential tests on actual version 1 and 2, v9 projections, negative coordinates, flat basins, sinks, extremes, truncated buffers, repeated generation order, adjacent domain seams and old cached geography. Compare all arrays, canonical payload fingerprints and terrain samples, not just speed. Keep old versioned cache entries unchanged.
- Native candidate returns arrays; Python validates dimensions/index ranges/outlet flow acyclicity and accumulation direction before constructing existing domain objects. Error -> discard and Python fallback.

**Exit:** exact parity across frozen/generative fixtures and cross-platform runs, no cache or save changes, and either worthwhile total cold-generation gain or documented bridge-only result. Native compute gain alone is not enough.

## 7. Phase 2 — Recurring ecology and environment

Pilot `EcologySystem.daily_update` before broader changes. Existing code groups by (region_x, region_y, z), sums herbivores/omnivores/predator demand, calculates bounded integer births/deaths and mean health, then reconciles materialized animals. Species inputs come from ContentRegistry. Give worker a per-cell contiguous array and offsets; compute results in bulk; apply to existing cohort IDs; retain materialize_near/reconcile_materialized/death/dematerialize logic in Python. Tests cover habitat/layer separation, zero counts, carrying capacity, predator shortage, crowded prey, large integer cases, and notables/wounded animals across tier transitions. Include a 1-day/30-day comparison of canonical state after applying actual results.

Next, split hourly crop update into prepared climate/water-use/soil/rotation/season inputs and pure arithmetic. Python still checks precipitation cover, local temperature, registry, soil objects, and health/growth updates. For fire and fluid stepping, preserve exact current order and saturation behavior before designing any new model; current fluid code applies vertical transfers during iteration and defers horizontal changes, so blindly parallelizing would change outcomes. Keep structures/roofs/destruction/history in Python. For future enhancements, explicitly model conserved water quantities and boundary exchanges, fire moisture/wind/fuel and resource recovery, in a versioned feature distinct from parity porting.

**Exit:** daily 10k–100k-cohort capacity sweep (synthetic fixtures), no negative counts, same births/deaths/health and materialization behavior; live headless day/run and save reload match; no extra work on unrealized regions.

## 8. Phase 3 — Movement, pathfinding, and preparation spikes

The existing `local_path` is not a simple uniform A*: it uses per-search cached cost callbacks, cardinal neighbor ordering, ±40 cells from start, a node budget, goal-radius/waypoint fallback and a late weighted heuristic at three-quarters budget. `NPCSystem._plan_walk` combines queued/occupied actors, merging penalties, wet roads, passability, locks, bridges, hazards, exact leases and prepared-only surface access. Dynamic world paths are policy-heavy.

- Profile call sites and compare snapshot cost vs original lazy probes. An unconditional 81×81 grid contains 6,561 cells, much more than some searches actually visit; blindly flattening the grid may make ordinary paths slower.
- First extract a pure solver accepting a dense or sparse pre-resolved immutable cost snapshot. Build static terrain/structure arrays once per region revision, overlay current access/hazards/occupancy for relevant request on the simulation thread. Cache only unchanged static data with precise keys and bounded memory; prefer lazy Python reference for cheap/small or unknown-grid cases. No Python callbacks into native inner loop.
- Preserve exact neighbor order, serial tie-break, costs, budget, goal radius, weight switch and fallback semantics. For path batches, separate independent requests and account for occupancy/lease changes from earlier committed actor turns. Revalidate each route's next cell with existing authoritative passability; invalid/stale paths use original replan/retry.
- In regional graph search, snapshot nodes/edges/costs/closures and propose route candidates. Keep bridge/ford/road status, construction, claim IDs, territorial presence, saved route plan projection keys and route mirroring authoritative in Python. Distinguish first network sewing from steady-state rerouting.
- Recheck historical lumberjack cold search and claim materialization. Prepare bounded survey data explicitly outside render hot path only where allowed by current world contracts, not by eager generation of unseen tiles. Native search may not touch live world objects and must never reveal fog-of-war information or generate a chunk on a render read.

Test cases: weighted terrain and exact goals; impassable windows; blocked doorway and occupied service stations; two-way traffic; wet route and hazards; bridge damage/repair; cross-z rejection; long waypoint; stable replay; path detour; stale revision; stale/damaged cache; newly connected routes; no unseen generation; conditional locks.

**Exit:** improvement includes Python snapshot/validation overhead and no regression in small local calls; 100/1,000 queued search workload and dense village streets with equivalent outcomes; validate same path where the original deterministic tie-break specifies it. Benchmark current end-to-end 53/8,472 trace against baseline.

## 9. Phase 4 — Population, household, and production simulation

The current `NPCSystem.decision_update` iterates indexed NPCs and runs some hourly needs/trauma work before LOD filtering. `tick_update` handles local active actors and interior authority, party following, escort/watch/custody and physical tasks. Start by profiling the hourly scan separately; avoid adding a second global NPC scan. Introduce due-work indexes or dirty flags on Python side only after parity tests show no missed events.

### NPC computational model

- Numeric snapshot: stable actor ID/index, active flags, age/category, needs, occupation, skill bands, stamina, wounds flags, workload, current schedule, known targets and priorities, tick/tier and deterministic per-actor random keys.
- Native evaluates eligibility and utility features or ranks bounded candidate jobs/destinations. Maintain an inspectable score breakdown (hunger, urgency, skill, distance, risk, obligation).
- Python keeps exact conversation state, player/party reservations, trauma, real inventory, security/locks, pathing, profession execution and station/work order leases. Preserve active Tier A/B physical behavior. Native output is an intent, not a completed task.
- Make choices transactional: reserve station and materials through existing APIs, validate candidate still available, if conflict preserve existing retry/order. Never consume goods or assign cash simply because an intent was returned.
- Reuse the existing NPC job lab with supply_chain, workshops, scarcity, blocked_path, station_contention scenarios and scenario/seed/minute equality. Expand fixtures to larger synthetic districts without copying production job logic. Existing lab limits and exclusions remain explicit; it cannot prove full game weather/interior/economy behavior.

### Economy and logistics

- Separate read-only scoring/capacity/price/shortage/market-demand math from mutations. Cache town-to-household membership or counts to avoid repeated scans only where equivalent, with explicit updates on household change/consumption minute. `EconomySystem.daily_update` currently subtracts represented households before aggregate food consumption, an important rule.
- Existing named/physical worker claims reduce aggregate production. Retain this reconciliation and never have Blood and Python both produce for the same worker, shift or reservation.
- Aggregate demand/production plans, stock-limited batch proposals, labor assignment rank, transport capacity and bounded route trade optimization can run in Blood; Python validates recipe/tag inputs and inventory, wages, ownership, budgets and actual transfers. Backend proposals may specify ordered candidate actions and rationale, not direct write access to authoritative ledgers.
- For freight, preserve source cargo until a real handoff, no duplicated origin dispatch, actual copper budgets, travel minute/arrival ordering, unsold cargo, paid wages, road closure delay and return legs. Do not conflate transactions (audit records) with goods (current ownership).
- For multi-town concurrent planning use a two-phase approach: parallel compute independent proposals from a common revision; stable ordered Python resolve/commit for conflicts across trade edges. Recompute invalidated plans. Once parity is proven, new features may add more granular supply chains through new versioned rules.

**Exit:** invariants for goods and currency conservation with explicit production/consumption sources and sinks, mutually exclusive leases, schedules, no teleporting employees, no double production, no negative balances or inventories. Run existing tests under Python and worker; test 33-day connected-village trials and closure, scarcity, hiring/migration, bankruptcy, water shortage, and one full save/reload.

## 10. Phase 5 — New complex systems enabled by extra compute

These are proposed feature expansions, not existing features or guaranteed supported population counts. Build only after the native infrastructure demonstrates actual capacity and reusable tests.

| System | Design / practical benefit | Data and cadence | Main invariants / gameplay evidence |
|---|---|---|---|
| Living ecology expansion | Resource depletion and regrowth, predator/prey competition, seasonal migration, livestock and land-use pressure | Sparse spatial cells; hourly local incidents, daily cohort transitions, seasonal resource capacities | Preserve hunted named/notable animals and population; migration moves counts rather than duplicates; player witnesses consistent habitats. |
| Agriculture + hydrology | Soil moisture layers, irrigation networks, rainfall/runoff, drought propagation, crop rotation, irrigation disputes, erosion/flood risk | Prepared local tiles, watershed aggregates, regional moisture and reservoirs; bounded hourly/daily solve | Water transfers have explicit sources/sinks; adjacent regions agree; accurate harvest timing and persistent terrain edits. |
| Autonomous labor market | Skill/job matching, apprenticeship, daily plans, fatigue, scarcity-driven job switches, household needs and commuting | Named locals + aggregate distant occupations; due-actor schedules, hourly/daily demand | Jobs need actual station/materials; salaries paid once; rest, hunger and access constrain production; observed worker reaches work and home. |
| Regional economy | Multi-hop goods chains, specialized cities, inventories, demand/price cycles, warehouses, freight, stockpiling and capital investment | Sparse town×commodity ledgers; daily markets, scheduled deliveries | Nonnegative quantities and cash; no instant shipments; observed scarcity, market prices and work opportunities respond to genuine flows. |
| Demography and migration | Households form, people age, births/deaths, education, occupation changes, relocation, settlement growth and housing pressure | Named persistent records near player; coarse age/skill cohorts for unnamed distant people; daily/monthly/yearly transitions as appropriate | Births-deaths-migration reconcile; named characters never silently anonymized; homes/work have capacity; old memories and family ties persist. |
| Disease and disasters | Density-driven transmission, travel-linked outbreaks, health-care supply, recovery, resource shocks and rebuilding | Town cohorts + existing named infections; daily rates and travel events; sparse regional hazards | Distinct named and aggregate accounting; safe offline policy preserved, route transmission ordered, no double attribution; explicit recovery and historical events. |
| Politics and territorial history | Faction control, frontier trade/tolls, institutional capacity, growth/decline, cultural contact and diplomacy | Existing sparse graph and claim/settlement scores; daily/monthly event proposals | Stable territory anchors and lawful transitions; consequences connected to resources, policy, supply and actual named actors. |
| Long-horizon background history | Years of wars, market shocks, migration, ecological change and settlement founding during world preparation or distant simulation | Event-driven regional buckets; bounded simulation horizon, summaries and archives | Replayable seed/version, no infinite world pass, bounded memory, conservation and meaningful inspectable chronicles. |

Design the next feature in Python first or as a reference specification with pure test vectors, then implement an optional equivalent native kernel in areas of scale. No player-facing features should require the unstable backend. To prove complexity, construct controlled scarcity and recovery experiments, not only larger populations. Example chain: drought → poor harvest → higher flour prices → households seek alternative food/work → merchants reroute and imports arrive → some households migrate → local tax and labor base changes → new irrigation/warehouse investments. Each subsystem's own inputs and outputs are inspectable; outcomes derive from shared ledgers rather than scripted events or duplicated simulations.

### Proposed future scale targets (test envelopes, not measured capabilities)

| Load class | Named active / high fidelity | Remembered or scheduled named | Realized aggregate population / regions | Use |
|---|---:|---:|---|---|
| Baseline | Existing real fixture, e.g. 60 Tier A | 72 in Dev92 historical fixture | 607 and 6,177 historical population fixtures | Fresh comparator, not inferred current benchmark. |
| Stress A | 100–300 | 1k–10k | 25k aggregate residents / 100 towns | Local queues and daily candidate computation. |
| Stress B | 300–500 (separate visual and sim test) | 10k–50k dormant/scheduled | 100k aggregate residents / 500 towns | Long-horizon headless only until performance verified. |
| Research ceiling | Profile-derived active cap | 50k–100k remembered/scheduled only if save and memory budget supports | 1M aggregate population across bounded realized regions | Optional experiment; never one million individually ticking actors. |

Active counts are research fixtures, not commitments to render that number. Scale by tiers, spatial indexes, chunked structures, sparse region/commodity matrices and event queues. Materializing/unmaterializing regions must reconcile named identities and aggregate counts exactly, without turning render calls into simulation. Set realistic hard ceilings on batch size, active regions, per-tick work, history, cache memory and concurrent jobs.

## 11. Proposed file layout and engineering work

All new paths below are suggestions, not files already present. Keep code changes small and in owning layers.

```
native/blood/
  README.md                  # compiler pin, install/build notes, ABI rules
  toolchain.lock.json        # exact version, artifact digests, target/ISA
  package.blood              # ws_sim package and explicit FFI symbol manifest
  src/abi.blood             # version and small exported functions
  src/hydrology.blood
  src/ecology.blood
  src/pathfinding.blood      # later
  src/environment.blood     # later
  src/population.blood      # later
  src/economy.blood          # later
  tests/                    # release-matched Blood test files
  include/                  # verified generated header
worldseed/native_sim/
  __init__.py
  contracts.py               # dataclass requests, capacities, statuses, versions
  python_backend.py          # delegates to the extracted reference implementations
  worker_backend.py          # process supervisor, framing, timeout, circuit breaker
  ffi.py                    # explicit ctypes signatures, trusted path checks
  worker.py                 # isolated library host
  routing.py                # optional per-kernel dispatch, shadow comparison
  metrics.py                # bounded metrics; no state changes
tools/
  build_blood_sim.py         # opt-in native build and hash verification
  bench_blood_sim.py         # benchmark matrix, JSON outputs and parity hashes
  verify_blood_abi.py         # C/Python contract test
tests/
  test_blood_backend_contract.py
  test_blood_hydrology_parity.py
  test_blood_ecology_parity.py
  test_blood_fallback.py
  test_blood_worker_faults.py
  fixtures/blood/            # deterministic small inputs and expected outputs
docs/development/BLOOD_SIMULATION_CORE.md
.github/workflows/blood-experimental.yml
```

Begin with a minimal wrapper in HydrologyGenerator and EcologySystem (dependency injection or shared dispatch); avoid giant engine constructors changes for speculative modules. Existing Python reference functions must be callable directly in shadow/fallback without recursion into the dispatcher. Keep one behavioral source of truth for each existing kernel; make independent native port and differential tests rather than adding copied algorithms elsewhere in Python.

For the golden replay mechanism use existing `worldseed/core/rng.py` (BLAKE2b namespace encoding, PCG32 and RNG_PROTOCOL_VERSION=1), `core/canonical.py` and `tools/replay.py`. Precompute hash keys and random draws in Python where practical. If a hot RNG kernel needs a native port, preserve modulo, rejection sampling, negative coordinate encoding, unsigned wrap, draw order/namespace, version and exact fixtures. Select stable order independent of native thread scheduling; avoid floating changes in old algorithms (match Python floor division esp. negatives, integer ranges, rounding and tie order). No built-in Blood random replacement without exact equivalence.

### Save compatibility

`SAVE_SCHEMA_VERSION=3`, worldgen 9, hydrology 2, hydrology morphology 2, coast morphology 2, resourcegen 5, settlement plan 17, routegen 4, territory 1, RNG protocol 1 as reviewed in config. Existing different versions remain pinned to saved metadata. Do not bump versions for equivalent optimization. Python continues checkpoint_snapshot, SQLite transactions, versioned generation caches and revision-aware dirty tile acknowledgement. Never store native pointers, worker handles, temporary indexes/cache state or runtime metrics in saves. Existing saves load with no Blood; Python↔Blood equivalent backend switching must preserve same geometry, content, discovery, NPCs, ledgers, jobs, dialogue links, ownership and history. Full new rules require explicit opt-in/version state and reversible migration design; do not force an older save to regenerate geography. Backup copies and test old-schema/old-generator fixtures separately.

## 12. Verification, measurements, and promotion gates

### Benchmark matrix

| Test | Existing tool / test family | Measures |
|---|---|---|
| Cold and cached geography | tools/bench_worldgen.py, bench_hydrology.py, bench_pregeneration.py; test_rc14_hydrology, test_rc13_pregeneration, test_worldgen_v8_* | Domain/region time, generation/pack/cache time, seam hashes, old geography. |
| Local route and motion | tools/bench_movement.py, bench_market.py; test_dev74_navigation, test_active_npc_movement, test_regional_transport_phase2/3 | Cost queries, path count/length, search and marshal time, wrong/stale routes, p95/p99 boundary times. |
| NPC decision/work | run_npc_job_lab.py; test_npc_job_lab, test_npc_production_economy, test_npc_living_routines, test_dev75_employment, test_dev75_npc_metabolism | Work completions, leases, queue length, wage/food/cargo, stalling reasons. |
| Ecology and climate | test_living_world, test_rc14_environment, test_dev74_growth, test_dev92_wildlife, test_worldgen_v8_climate_weather | Cohort/population balances, growth, crop and habitat consistency. |
| Economy & civil life | tools/audit_connected_villages.py, audit_village_life.py, bench_market.py; test_household_economy, test_economy_routines_transactions, test_dev80_freight, test_dev75_exchange | 33-day outcomes, transfers exactly once, household hunger, jobs and settlement evolution. |
| Long runs | tools/soak_world.py, soak_matrix.py, replay.py; test_replay, test_living_world | Canonical state hash, safe vs full offline policies, invariant errors, memory, throughput, bounded history. |
| Persistence | tools/save_capture_probe.py, verify_save.py; test_save_capture_snapshot, test_save_retry, test_persistence, test_gpu_saved_world_load | Legacy and new saves, snapshot detachment, retry safety, cache compatibility. |
| Native UX | tools/bench_market.py, reference_scenes.py; test_gpu_main_game, test_profiling_integration, existing native Windows playtest | 720/1080p frame percentile and long stalls, first entry, dense crowd, weather and autosave; separate CPU from rendering. |

### Suggested acceptance thresholds

These are proposed gates to tune after fresh profiling, not observed results. Use median of at least 5 independent runs where practical (warm-up excluded; cold separate), enough events for p95/p99 to be meaningful; otherwise report individual times. Performance thresholds live in dedicated hardware-controlled experiments, not noisy ordinary CI.

| Gate | Proposed requirement |
|---|---|
| Correctness | Exact integer arrays, canonical state hash or same documented deterministic outcome for every parity test; 0 unexplained mismatches, 0 invariant violations, no new save or geography version. |
| Bridge | Wrong version/malformed/oversize/timeout/crash tests all safe in worker mode, fallback same prestate/result, no duplicate commits. |
| Kernel speed | At least 2× native compute improvement for representative large kernels, measured separately; if not, no automatic adoption. |
| End-to-end value | At least 25% p95 improvement on the targeted hot operation including snapshot, IPC, validation and commit, OR 2× workload at same latency/memory budget. No material regression (>5% median after repeated same-machine runs) on normal small workloads; route small calls to Python if necessary. |
| Live frame pacing | Strive for 16.67 ms p95 at 60 FPS on declared target hardware (33.33 ms at 30 FPS fallback); specifically report >50ms and >100ms stalls. Separate native frame tests from synthetic unpaced renderer tests; these are goals not guaranteed by native compute. |
| Gameplay | Normal play pause, 1/4/8 pace slots, exact minute advancement, long action completion, safe/full catch-up unchanged; no work at all in tier E. |
| Stability | At least 100,000 bounded request round trips in a controlled stress run; repeated start/kill/recover cycles, 33-day linked runs and multi-seed one-year safe/full offline tests. No unbounded worker queue, memory growth or process leaks. |
| Persistence | Old save → Python → worker → Python round-trip parity; checkpoint retry and dirty-tile semantics unchanged; packaged game works offline with no compiler installed. |
| Shipping | Fresh signed Windows package on clean test account; missing/corrupt library handled before game proceeds; native machine and Steam Deck Proton smoke pass; default remains Python until explicit decision. |

Time complexity and measurement: record throughput (cells/second, cohorts/second, paths/second, towns per simulated day), phase latencies, bytes copied, peak RSS, CPU%, event checksum, cold/warm cache hits, fallback counts, tail stalls, and saved-state size. User-facing diagnostics could expose active tier counts, backlog, last batch duration, native vs Python selection, parity status and disable reason. Diagnostic reads must not materialize new entities or alter state.

## 13. Distribution and CI

- Add opt-in `blood-experimental.yml` on manual dispatch and native-path changes on an experimental branch. Do not broaden the ordinary fast gate to depend on the new compiler. Existing Python-only CI must succeed without binaries. Linux and Windows build with a pinned, verified archive; no automatic downloads at runtime. Keep private keys and tokens out of source and logs.
- Compile/test Blood using its version-matched skill and release documentation, then generate and compile the C ABI probe, run Python bridge/parity tests, and package a manifest with OS, architecture, required ISA, ABI, compiler version and hashes. Ensure the binary matches the target CPU (verify generic target support or disable the backend on unsupported CPUs). Test loading only a resolved packaged absolute path, not current directory or arbitrary PATH search.
- Inspect `tools/package_gpu_playtest.py:39–52` — PyInstaller --onedir, _internal, collect-submodules. Modify only an opt-in build command to include tested native artifacts (e.g. --add-binary and correct relative destination with path handling). Validate the package manifest from `validate_bundle`; use existing Windows `tools/windows_setup.py` and `packaging/windows/WORLDSEED.iss`. Exclude compiler and developer debris from player distribution. A built binary is not automatically safe; package canary and incompatible/missing library tests are required.
- Windows standalone installer and Steam depot strategy already documented in docs/development/PUBLISHING.md. Use password-protected Steam test branch for opt-in build. Keep previous working BuildID; validate save compatibility on rollback. Preserve launcher signing and Python cryptography dependency. Blood's unaudited crypto/TLS is explicitly outside scope.
- Supply chain: retain Blood MIT license and required third-party notices for bundled binary components after inventory; scan dependencies, review release notes, rebuild and repeat ABI/parity gates for every compiler update. Recovery: kill isolated worker and re-run original kernel; disable per kernel or entire feature via config. No fallback can recover an in-process native memory corruption; worker mode remains safest while upstream is pre-alpha.

## 14. Implementation backlog and estimated sequencing

Effort bands are suggested engineering time for planning, not a delivery promise; complexity depends on the team, compiler bugs, toolchain and hardware. Keep each stage independently reviewable.

| Milestone | Work items / deliverable | Depends on | Rough effort |
|---|---|---|---|
| BSC-00 Baseline | Pin branch, current perf report, profiler stages, test baseline | none | 2–4 days |
| BSC-01 ABI | Toolchain pin, minimal C/Python proof, native smoke tests | 00 | 2–5 days |
| BSC-02 Worker | Protocol, capacities, process supervisor, parity and fault tests | 01 | 3–6 days |
| BSC-03 Hydrology | Reference seam, native flood/accumulation, both domain paths, parity | 02 | 4–8 days |
| BSC-04 Ecology | Cohort kernel and cell batching, 30-day comparisons | 02, 03 gate | 3–6 days |
| BSC-05 Navigation | Cost snapshots, native search, invalidation, benchmarks | 03/04 | 1–3 weeks |
| BSC-06 Environment | Crops/soil, environment arithmetic; versioned hydrology expansion later | 04 | 1–3 weeks |
| BSC-07 NPC scaling | Due indexes, needs/utility scoring, lab expansions | 05 | 2–4 weeks |
| BSC-08 Economy | Regional proposal kernels, stock/labor/logistics parity | 07 | 2–5 weeks |
| BSC-09 Deep simulation | New versioned ecology, demographics, institutions, history; each with independent design/tests | validated domain kernels | ongoing |
| BSC-10 Shipping | Windows canary, rollback, Steam test branch, compatibility audit | passed selected kernels | 1–2 weeks |

**Stop/go policy:** If Blood can't compile reliably on target platforms, doesn't beat the existing optimized Python path end-to-end, or won't preserve determinism, keep the architectural seam and Python implementation. Apply useful data-oriented optimizations in Python now. Do not spend months on a language rewrite before the bridge and at least one valuable recurring kernel are proven.

### First implementation ticket (ready for Codex)

Create an experimental branch and **only** execute BSC-00 through BSC-03, with existing Python behavior as baseline. Read project documentation, the relevant source/test files and pinned Blood documentation and agent skill. Recheck current main before branch. Produce fresh profiling artifacts, implement a versioned worker ABI and bounded fault-safe fallback, implement reference-equivalent flood/accumulate kernels, compare exact arrays/domain fingerprints across multiple seeds and versions, and update tests and experimental CI. Keep default Python, no source or save migration, no renderer changes, no dependency in regular release builds, no blanket simulation rewrite. Report actual end-to-end measurements, toolchain findings and any failed gates, with explicit next recommendation. If a gate cannot pass, stop and preserve working Python. Do not ship or merge without reviewing the measured result.

## 15. Evidence register / source links

Repository review was a read-only inspection of main at the commit above using GitHub metadata, recursive directory listings, and targeted source/document reads, not an exhaustive line-by-line audit. Repository links below are pinned to that commit so implementation can verify the baseline.

- [Simulation construction and time advancement](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/sim/engine.py#L1039-L1215)
- [Runtime config / geography / tick constants](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/config.py)
- [LOD tiers](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/lod.py)
- [State serialization](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/state.py#L1463-L1556) and [database](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/persistence/database.py)
- [Hydrology solver](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/world/hydrology.py#L345-L604) and [hydrology tests](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/tests/test_rc14_hydrology.py)
- [Cohort ecology](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/ecology.py#L48-L134)
- [NPC decision and route ownership](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/ai.py#L239-L524) and [local pathfinding](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/pathfinding.py#L11-L75)
- [Environment](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/environment.py#L144-L295) and [Economy](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/economy.py#L496-L554)
- [Territory current materialization](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/worldseed/systems/territory.py#L72-L138)
- [Dev92 market baseline](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/handoffs/ENGINE_BASELINE.md), [runtime profiling](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/development/RUNTIME_PROFILING.md), [NPC job lab](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/development/NPC_JOB_LAB.md), [Dev75 living connected regions](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/handoffs/DEV75_CONNECTED_WORLD.md)
- [GPU packaging code](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/tools/package_gpu_playtest.py), [publishing](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/docs/development/PUBLISHING.md), [Fast Gate](https://github.com/ReleMai/WORLDSEED/blob/2282102b4193efbdec8e88fc47ca9a48111c2e89/.github/workflows/fast-gate.yml)
- [Blood official repository](https://github.com/anomalyco/blood), [releases](https://github.com/anomalyco/blood/releases), [FFI](https://github.com/anomalyco/blood/blob/dev/docs/guide/ffi.md), [Windows build](https://github.com/anomalyco/blood/blob/dev/docs/windows-bootstrap.md), [targets](https://github.com/anomalyco/blood/blob/dev/docs/targets.md), [Python ctypes](https://docs.python.org/3.12/library/ctypes.html)

**Bottom line:** Blood is an experimental compute acceleration option within a good existing architecture. Leverage it to grow WORLDSEED's living world responsibly, while retaining its deterministic simulation, rich gameplay ownership, save compatibility and fallback. Real performance gains require measurements and parity, not a new language by itself.
