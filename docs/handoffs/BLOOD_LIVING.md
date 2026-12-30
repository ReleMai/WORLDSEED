# Python–Blood living-world initialization

**The combined prototype saved 11.99 seconds on `worldseed` and 3.05 seconds on `benchmark-seed` compared with Python.** The additional initialization work made the biggest difference when the game built a settlement. This experiment runs only under `tools/`. The playable game, simulation ordering, RNG namespaces, generated cache formats, save schema, UI and dependencies are unchanged.

## Results

Times are medians in seconds for three fresh starts per configuration. Negative savings indicate a longer elapsed time.

| Seed and workload | Python | Terrain only | Terrain + living | Saved vs Python | Saved vs terrain |
|---|---:|---:|---:|---:|---:|
| `worldseed` full start | 36.990 | 31.041 | 25.005 | 32.4% | 19.4% |
| `worldseed` initialization | 17.062 | 16.238 | 9.414 | 44.8% | 42.0% |
| `worldseed` settlement and roads | 11.482 | 10.631 | 4.480 | 61.0% | 57.9% |
| `worldseed` wildlife activation | 3.831 | 3.901 | 2.951 | 23.0% | 24.4% |
| `worldseed` regional plans | 1.635 | 1.465 | 1.736 | -6.2% | -18.5% |
| `benchmark-seed` full start | 17.478 | 13.897 | 14.426 | 17.5% | -3.8% |
| `benchmark-seed` initialization | 2.093 | 1.970 | 1.649 | 21.2% | 16.3% |
| `benchmark-seed` wildlife activation | 1.163 | 1.087 | 0.727 | 37.5% | 33.1% |
| `benchmark-seed` regional plans | 0.849 | 0.806 | 0.885 | -4.3% | -9.9% |

On `worldseed`, settlement construction and road planning accounted for most of the improvement. Blood handled 57,322 of 63,587 planning reads across 23 blocks. Their median batch cost including packing and transport was 94 ms, with 69 ms inside the DLL. The other 6,265 reads followed Python's original path. The new prototype beat both controls in all three rounds.

On `benchmark-seed`, no settlement needed planning. Only the eight extra wildlife chunks used the new adapter. Initialization improved in every round, but the full start took 0.53 s longer at the median than terrain alone. Median time before initialization was 12.81 s for the combined prototype and 11.94 s for terrain alone. Both used the same code in that interval. With three runs, the smaller initialization saving cannot establish a full-start benefit over terrain alone for this seed.

Full-start seconds by round follow. P is Python, T is terrain only and L is terrain plus living. Use the controls measured here for comparison. Absolute timings differed from the previous terrain experiment, which reused the parent process.

| Seed and run order | Python | Terrain only | Terrain + living |
|---|---:|---:|---:|
| `worldseed` P → T → L | 35.687 | 31.041 | 22.703 |
| `worldseed` T → L → P | 36.990 | 31.162 | 25.518 |
| `worldseed` L → P → T | 37.252 | 30.972 | 25.005 |
| `benchmark-seed` P → T → L | 19.395 | 13.897 | 14.426 |
| `benchmark-seed` T → L → P | 16.923 | 14.685 | 13.661 |
| `benchmark-seed` L → P → T | 17.478 | 13.290 | 14.925 |

## Where initialization spends time

Two separate Python profiles covered only the constructor called by [the normal startup path](../../worldseed/app.py). Profiled durations include substantial instrumentation overhead. The timings above come from separate runs with profiling disabled.

- On `worldseed` the constructor made 99.8 million calls. Building one active settlement involved 15 road searches and 434,499 road-cost checks. A local route search made 22,092 more cost checks. During initialization Python derived 65,432 environmental samples. Each needs the center and eight neighboring elevations, plus the prepared water surface. Wildlife placement requested another 22 surface chunks.
- On `benchmark-seed` the constructor made 15.4 million calls. There was no active settlement or local route to build. Python derived 708 environmental samples, and wildlife placement requested eight chunks. In both profiles almost all the time under wildlife placement went into generating missed chunks.

## How the prototype works

The [initialization adapter](../../tools/blood_terrain/living.py) batches environmental reads while the settlement system builds its local projection, including approach roads. Python sends the existing seeded terrain tables, floodplain strength and fill depth for 8×8 prepared drainage nodes, and the actual primary channels, braids, bank margins and oxbow bounds. No read requests a new drainage plan.

The [worker](../../tools/blood_terrain/worker.py) runs the earlier terrain sampler over a 128×128 grid. Its 32-cell margin supplies all slope and relief neighbors for a 64×64 output. [Blood water sampling](../../tools/blood_terrain/potential.blood) uses integer interpolation and marks possible channel, bank, oxbow and uncertain lake-edge cells for Python. [Blood environmental scoring](../../tools/blood_terrain/environment.blood) returns 12 integers per cell, including soil, farmland, resource opportunities and open water. The worker checks native status and trap codes. Failure stops the experiment.

The adapter also defers prepared coastal mouths, incompatible versions and missing plans to Python. Up to 32 blocks keyed by drainage fingerprint and world coordinates retain 6 MiB of packed scores during initialization. For each new surface chunk requested by the constructor the adapter temporarily supplies a 36×36 terrain grid with a two-cell shoreline margin. Python still controls road search and tie breaks, plans, movement, actual placement, discovery and persistence. All hooks are removed on exit.

## Measurement and equivalence

[The benchmark](../../tools/bench_blood_living.py) uses a new Python process, character and temporary SQLite database per trial. Each seed runs three rounds with the order rotated so each configuration occupies each slot once. Python uses the unmodified game. Terrain uses the [earlier sampling prototype](BLOOD_TERRAIN.md). Living adds both changes above. All three keep flow assignment in Python.

Total time includes worker launch for each hybrid, definition loading, spawn search, drainage, terrain, resources, database writes and the simulation constructor. The timer stops when the game context is ready. It excludes interpreter launch, UI, rendering, comparison and shutdown. The initialization timer wraps just the constructor and its temporary adapters. Stage times come from the game's normal session log. Each percentage compares independent medians. Stage medians need not sum to a total median.

The benchmark checks spawn and the [gameplay digest](../../tools/market_trace.py) covering serialized simulation state, clock, visibility, player, inventory, vitals, world revision and pending edits. It excludes the wall time set on open. It also checks counts and SHA-256 digests of sorted SQLite rows including binary payloads, projected settlement cells and local road geometry. The tables cover hydrology, surface, resources, regional plans, settlement plans, route plans, local paths, physical deltas and tile deltas.

The extra `--verify` start compares each native environmental result against the Python formula and regenerates every extra surface chunk with the prior grid restored. This second check shares a generator and its caches. The independent Python process supplies the separate end-to-end comparison.

All 18 timed starts and both extra verification starts matched their respective controls. The additional passes also matched all 57,322 native field reads and 30 extra chunks. Both seeds had empty physical and tile delta tables.

| Seed | Spawn | Domains | Surface chunks | Resource chunks | Regional plans | Settlement plans | Route plans | Local paths | Projected cells | Route segments |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `worldseed` | (5, 5, 0) | 4 | 87 | 49 | 10 | 1 | 1 | 1 | 12,455 | 1 |
| `benchmark-seed` | (192, 384, 0) | 2 | 68 | 49 | 9 | 0 | 0 | 0 | 0 | 0 |

**Development checks.** Blood check, five native tests, release compilation, Python compilation and 105 targeted Python tests passed. The [new tests](../../tests/test_blood_living.py) cover block order, negative boundaries, changed drainage, lake thresholds, channels, mouths, missing plans, malformed input and cleanup on failure. The previous terrain DLL still served ordinary grids. Without a DLL the six Python-only checks across the two terrain-related modules passed and six native cases skipped.

**Limits and next step.** This measures two new wilderness worlds on one Windows machine. It covers neither frame rate nor save loading, and full release validation remains outstanding. Before considering runtime integration, repeat on more settlement densities, port and river starts, and machines. Profile regional plans separately because this prototype leaves sparse planning reads in Python.

## Reproduce on Windows

Baseline `bdd9fe4a1da3a03be34e5fe4dfa88e74dce22fbb`, worldgen 9, hydrology and coast morphology 2. Tests ran on Windows x64 with an Intel Core i7-14700K, Python 3.14.2 and Blood 0.0.27. Follow the [terrain build steps](BLOOD_TERRAIN.md#reproduce-on-windows) through the release build, including copying **all** current Blood files. Rebuild the DLL to include `ws_potential_v1`. The measured x86-64 DLL had SHA-256 `4f7e65caa262324fc3cbd9990dc4cf189ee43768611ccb45b825c75e1db43176`.

```powershell
python -u tools/run_ci_check.py --name living-tests --timeout 90 -- python -u -m unittest -v tests.test_blood_living tests.test_blood_terrain tests.test_rc14_environment
python -u tools/run_ci_check.py --name profile-init --timeout 150 -- python -u tools/bench_blood_living.py --profile logs/init-worldseed.prof
python -u tools/run_ci_check.py --name profile-alt --timeout 150 -- python -u tools/bench_blood_living.py --seed benchmark-seed --profile logs/init-benchmark-seed.prof
python -c "import pstats; pstats.Stats('logs/init-worldseed.prof').strip_dirs().sort_stats('cumulative').print_stats(35)"
python -u tools/run_ci_check.py --name worldseed-living --timeout 420 -- python -u tools/bench_blood_living.py --rounds 3 --verify --output logs/blood-living.json
python -u tools/run_ci_check.py --name alternate-living --timeout 300 -- python -u tools/bench_blood_living.py --rounds 3 --verify --seed benchmark-seed --output logs/blood-living-alt.json
```

Profiles, detailed per-run JSON and compiled binaries stay local.
