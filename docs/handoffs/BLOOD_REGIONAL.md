# Python–Blood regional planning and natural resources

**Full world generation took 44.9% less time on `worldseed` and 42.7% less on `benchmark-seed` compared with Python.** This pass saved another 3.63 s and 3.10 s respectively over the previous terrain and living-world prototype. The biggest gain came from preparing natural resources.

The prototype stays under `tools/`. The playable game, dependencies, worldgen and resource versions, RNG namespaces, save fields, UI and cache formats are unchanged.

## Results

Each entry is the median in seconds of six fresh starts. The two three-round sets rotated the order so each configuration occupied each position twice. The new hybrid beat both controls on both stages and on full startup in every round. All 36 timed starts and both additional verification starts matched their seed's Python control.

| Seed and workload | Python | Previous hybrid | New hybrid | Saved vs Python | Saved vs previous |
|---|---:|---:|---:|---:|---:|
| `worldseed` full start | 25.339 | 17.586 | 13.955 | 44.9% | 20.7% |
| `worldseed` resources | 5.508 | 4.870 | 1.840 | 66.6% | 62.2% |
| `worldseed` regional plans | 1.162 | 1.157 | 0.695 | 40.2% | 39.9% |
| `worldseed` initialization | 11.864 | 6.456 | 5.954 | 49.8% | 7.8% |
| `benchmark-seed` full start | 13.371 | 10.767 | 7.667 | 42.7% | 28.8% |
| `benchmark-seed` resources | 4.704 | 4.247 | 1.449 | 69.2% | 65.9% |
| `benchmark-seed` regional plans | 0.697 | 0.688 | 0.425 | 39.0% | 38.2% |
| `benchmark-seed` initialization | 1.700 | 1.346 | 1.082 | 36.3% | 19.6% |

These are gains for the whole prototype. It combines early filtering, fewer Python lookups and draws, terrain batching for newly requested chunks, and native arithmetic. The verification passes isolated the filter on the same precomputed rolls and climate data. Across 49 chunks the Python filter took 93.7 ms and 99.0 ms respectively. The Blood calls including transport took 9.4 ms and 9.3 ms. These single-pass diagnostics exclude the cost of preparing inputs, selecting species, checking neighbors and storing results.

Across both verification starts all 100,352 pairs of eligibility masks, 100,352 resource placements including empty cells, and 77,870 sparse terrain samples matched exactly. The sparse requests covered 49,629 points in 74 batches on `worldseed` and 28,241 in 59 on `benchmark-seed`.

| Seed | Spawn | Terrain chunks | Resource chunks | Regional plans | Settlement plans | Route plans | Local paths | Projected cells |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | (5, 5, 0) | 87 | 49 | 10 | 1 | 1 | 1 | 12,455 |
| `benchmark-seed` | (192, 384, 0) | 68 | 49 | 9 | 0 | 0 | 0 | 0 |

### Individual full starts in seconds

| Seed | Setup | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---:|---:|---:|---:|---:|---:|
| `worldseed` | Python | 25.345 | 25.346 | 25.637 | 25.333 | 25.013 | 25.173 |
| `worldseed` | Previous | 17.427 | 18.033 | 17.749 | 17.408 | 17.343 | 17.745 |
| `worldseed` | New | 13.921 | 13.988 | 14.148 | 14.020 | 13.835 | 13.862 |
| `benchmark-seed` | Python | 13.439 | 13.303 | 13.204 | 13.684 | 13.481 | 13.203 |
| `benchmark-seed` | Previous | 10.696 | 10.650 | 10.580 | 10.847 | 10.964 | 10.839 |
| `benchmark-seed` | New | 7.658 | 7.607 | 7.591 | 7.814 | 7.760 | 7.675 |

Use the freshly timed controls here when comparing the prototypes. Absolute times differed from earlier sessions. For each seed, the reported medians pool the two JSON files' six samples, excluding the separate verification run.

## What the profiles showed

Separate Python profiles covered [resource preparation](../../worldseed/systems/resources.py) and [new regional plans](../../worldseed/world/region_blocks.py). Instrumentation distorts elapsed time, so the benchmark uses fresh unprofiled starts. The profile counts below include repeated queries.

| Python work | `worldseed` | `benchmark-seed` |
|---|---:|---:|
| Resource cells in 49 chunks | 50,176 | 50,176 |
| Habitat eligibility checks | 85,904 | 86,610 |
| Rarity hashes inside those checks | 1,003,368 | 935,544 |
| Extra terrain chunks loaded during spacing | 16 | 11 |
| Regional plans generated | 10 | 9 |
| Settlement site scores | 2,151 | 1,917 |
| Landform calls in regional planning | 34,857 | 18,753 |

Resource selection screened the same species during both initial eligibility and structural candidate selection. Rarity checks accounted for most of the seeded hash calls. Structural spacing also checked neighbors outside the initial 7×7 window, triggering whole terrain chunks. In regional planning, evaluating prospective settlement sites and water exits repeatedly sampled geology, climate and slope around scattered coordinates.

The paired hybrid profiles matched the Python outputs. Rarity checks fell to **48,147** and **49,398**, respectively, including checks for neighbors outside the prepared area. The weighted species selector still made exactly 88,244 and 97,936 hash calls respectively. Total calls to the game's hash function directly from resource code fell from 1,208,432 to 232,776 on `worldseed` and from 1,146,241 to 250,163 on `benchmark-seed`. These counts exclude calls from other systems such as terrain generation.

## What changed

**Resources.** The [Python adapter](../../tools/blood_terrain/resources.py) packs sorted seasonal definitions, existing terrain and climate, and the original seeded placement rolls. A 6×6 patch shares one roll within a chunk. [Blood](../../tools/blood_terrain/resources.blood) applies biome budgets and temperature and moisture limits in one pass per 32×32 chunk. Two 63-bit masks per cell identify candidates for structures and ground resources. Python checks rarity only for candidates that can still win, then uses the game's original weighted selection and spacing. Moving an independent draw later preserves its key and cannot advance an RNG stream.

Spacing reads happen in their original order. Only actual terrain cache misses request a temporary 36×36 field grid. The game owns terrain deltas, persistence, depletion, regrowth, shoreline reeds and suppression under buildings. Legacy resource versions, incomplete grids, oversized habitat definitions and nearly full candidate caches use the existing Python builder.

**Regions.** The [regional adapter](../../tools/blood_terrain/regional.py) predicts terrain queries around settlement sites, possible foundations, road footings and water exits. [Blood](../../tools/blood_terrain/sparse.blood) calculates the same 21 terrain, climate and fertility fields at up to 2,048 coordinates per request. It computes only the climate corners needed by the request. Points include speculative probes and repeated coordinates across batches. Temporary grids are restored on exit. Unpredicted points still use the Python sampler. No query prepares a missing drainage domain or realizes a distant town.

The Python planner still scores, ranks and refines sites, handles river and ocean currents, and owns settlement presence, roads, crossings and plan fingerprints. Both kernels run in the existing [isolated worker](../../tools/blood_terrain/worker.py). There is no separate Blood world model.

## How to interpret the comparison

[The benchmark](../../tools/bench_blood_living.py) compares the regular game, the [previous hybrid](BLOOD_LIVING.md) and that hybrid with both additions. All three use Python flow assignment. Each trial starts a fresh Python process and a new wilderness character with a disposable database. The timer runs from before worker launch through the game's normal `_load_context` return. It includes opening the world, spawn selection, terrain, resource preparation, persistence and simulation initialization. It excludes interpreter launch, rendering, comparisons and shutdown.

Resource time covers the whole `ResourceSystem.pre_generate` call including Python packing, spacing, additional terrain, writes and commit. Regional time is the engine's `region_plans` stage for the initial 3×3 area. The profiles and sparse request counts also cover any later plan built during initialization. Regional time is already included in initialization and full startup. Compute savings from each configuration's median. Component medians need not add up.

The end-to-end check compares spawn, the [gameplay state digest](../../tools/market_trace.py), projected cells, route segments and all nine sorted table digests, including binary payloads. The state comparison excludes the wall timestamp set on every open. The tables cover hydrology, terrain, resource chunks, regional, settlement and route plans, local paths, physical deltas and tile deltas.

The extra `--verify` starts compare each sparse field with an independent Python generator. They compare both masks on the same packed rolls and every final resource ID, including empty cells, with Python placement on the same prepared world. The independent Python starts provide a separate control for the generated terrain and all persisted outputs.

## Development checks

The Blood compiler check, seven native tests, release build, Python compilation and 172 targeted Python tests passed. The [regional tests](../../tests/test_blood_regional.py) compare a complete regional plan, signed coordinates, reversed requests and duplicate slots. The [resource tests](../../tests/test_blood_resources.py) compare all four seasons across adjacent chunks in reverse order, and cover legacy versions, incomplete grids, full scratch caches, invalid buffers and oversized definitions. With the DLL path absent, ten Python checks passed and ten native cases skipped across the four terrain-related test modules. The older terrain-only DLL still served the original grid requests.

## Reproduction

The benchmark used main at `da0f5b2197565470a768460c6ed88dbbc8dbf6ad`, worldgen 9, hydrology 2, resourcegen 5 and settlement plan 17. The machine ran Windows x64 on an Intel Core i7-14700K with Python 3.14.2 and Blood 0.0.27. Follow the [Windows build instructions](BLOOD_TERRAIN.md#reproduce-on-windows) through the release build with **all current Blood sources**. The measured DLL included `ws_sparse_v1` and `ws_resources_v1` and had SHA-256 `0121136b66c9ea812207850956b00e6040aacda1d7a2946c22a8569aa417795f`.

Run from the repository root with no other heavy workloads during the timing runs. The profile option writes separate Python and hybrid files. The JSON reports contain the detailed timings, matching digests and native request counts. Profiles, logs and binaries stay local.

```powershell
python -u tools/run_ci_check.py --name regional-tests --timeout 120 -- python -u -m unittest -v tests.test_blood_regional tests.test_blood_resources tests.test_blood_living tests.test_blood_terrain
foreach ($seed in 'worldseed', 'benchmark-seed') {
    python -u tools/run_ci_check.py --name "profile-$seed" --timeout 165 -- python -u tools/bench_blood_living.py --regional --seed $seed --profile "logs/planning-$seed.prof"
    if ($LASTEXITCODE) { throw 'Profile failed' }
}
python -c "import pstats; pstats.Stats('logs/planning-worldseed.prof').strip_dirs().sort_stats('cumulative').print_stats(30)"
python -c "import pstats; pstats.Stats('logs/planning-worldseed-hybrid.prof').strip_dirs().sort_stats('cumulative').print_stats(30)"
python -u tools/run_ci_check.py --name regional-worldseed --timeout 420 -- python -u tools/bench_blood_living.py --regional --rounds 3 --verify --output logs/blood-regional.json
python -u tools/run_ci_check.py --name regional-alt --timeout 300 -- python -u tools/bench_blood_living.py --regional --rounds 3 --verify --seed benchmark-seed --output logs/blood-regional-alt.json
python -u tools/run_ci_check.py --name regional-repeat-worldseed --timeout 420 -- python -u tools/bench_blood_living.py --regional --rounds 3 --output logs/blood-regional-repeat.json
python -u tools/run_ci_check.py --name regional-repeat-alt --timeout 300 -- python -u tools/bench_blood_living.py --regional --rounds 3 --seed benchmark-seed --output logs/blood-regional-repeat-alt.json
```

**Scope and next step.** The experiment covers two new wilderness starts on one Windows machine. It does not establish performance for save reloads, other origins, mods or gameplay frames. Before considering runtime integration, test a wider set of climates, settlement densities and hardware, then profile the remaining surface generation and spawn search. Release packaging and full hardening are separate work.
