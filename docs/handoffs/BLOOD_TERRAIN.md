# Python–Blood terrain and climate prototype

**Generating 100 surface chunks took 56% less time. Creating a new wilderness world took 4.1% and 17.4% less time on the two tested seeds.** The Windows prototype replaces the arithmetic inside bounded sampling grids. Everything runs under `tools/`. The game has no new dependency, backend switch, save fields, version changes, RNG namespaces or UI changes.

## Generation timings

Windows 11 x64, Intel Core i7-14700K, Python 3.14.2, Blood 0.0.27 release build for x86-64. WORLDSEED baseline `f109f948c32ff91616f55761490a490a079e2aa6`, worldgen 9 and hydrology 2. Flow assignment stayed in Python on both sides to isolate the new sampler.

| Workload | Python | Hybrid | Speedup | Time saved |
|---|---:|---:|---:|---:|
| Sample 80×80 grid and compute runoff | 212.49 ms | 18.99 ms | 11.19× | 91.1% |
| Complete standalone domain | 242.61 ms | 48.43 ms | 5.01× | 80.0% |
| Sample 144×144 grid and compute runoff | 716.16 ms | 53.21 ms | 13.46× | 92.6% |
| Prepare four adjoining domains | 835.33 ms | 164.33 ms | 5.08× | 80.3% |
| Prepare those domains and generate four surface chunks | 1,401.44 ms | 612.05 ms | 2.29× | 56.3% |
| Generate the standard 100 surface chunks | 7,455.95 ms | 3,279.91 ms | 2.27× | 56.0% |

The first two rows overlap, as do the next three. The sampler includes Python seed tables, packing, transfer, native calculation, field reads and the original Python runoff loop. Each total includes only its own workload. For example, the four-domain solve is included in the 612.05 ms regional total.

[The generation benchmark](../../tools/bench_blood_terrain.py) created fresh generators for each trial, alternated order and took medians of six paired runs after an untimed field comparison and a warm-up pair. The hybrid was faster in all 18 measured comparisons. These timings exclude generator construction, audit work, persistence and one 145.79 ms worker launch.

- **Domain and region.** Seed `worldseed`, domain (0, 0) or a joint window from (−1, −1) through (0, 0). The region uses that same prepared drainage for four 32×32 chunks at the shared corner. The 68×68 dense batch includes a two-cell shoreline margin.
- **Standard chunk workload.** The [existing benchmark](../../tools/bench_worldgen.py) provides the seed `benchmark-seed` and 100 scattered chunk keys. It has no attached hydrology. One 36×36 batch per chunk covers the shoreline margin. All 102,400 final terrain entries matched. Their combined SHA-256 was `9a2c42cdea1b5f53a03ec74ec39809cbf0ebd6ea89787d2637331ae78cd905ac`.
- **Field comparison.** Across the three workloads the untimed pass compared 161,360 grid samples, including repeated coordinates and margins. Every landform, province, climate and world field matched the independent Python generator. Timed trials compare the entire generated domain and chunk objects. The hydrology domain and seam audits passed. The standalone fingerprint stayed `d6c5e1a5775fc81b06a0acb75fcce33e60650ec5`.

## New-world startup

[The startup benchmark](../../tools/bench_blood_startup.py) calls the game's normal `_load_context` with a new wilderness character and temporary SQLite database each time. Timing starts before the worker starts and stops when the game context is ready. This includes loading definitions, spawn selection, hydrology, terrain and resource preparation, persistence and simulation initialization. It excludes application launch, the UI, rendering, post-run comparisons and shutdown. Each hybrid trial starts a fresh worker. Trial order alternates within the same Python process.

| Seed | Python median | Hybrid median | Time saved | Median within-pair saving |
|---|---:|---:|---:|---:|
| `worldseed` | 25.92 s | 24.86 s | 4.1% | 2.18 s |
| `benchmark-seed` | 14.71 s | 12.15 s | 17.4% | 2.59 s |

Each row compares four pairs. Time saved is computed from the two independent medians. The last column takes the median of the four pairwise differences, which can differ when the spread is large. On `worldseed` the four differences were 2.36, 2.00, 0.06 and 5.10 seconds. On `benchmark-seed` they were 5.35, 2.62, 2.55 and 2.57 seconds. All eight pairs favored the hybrid, with a median saving of 2.56 seconds across pairs. These small samples cannot predict other seeds or hardware.

All 16 starts matched their seed's spawn, generated rows including binary payloads, and [gameplay-state digest](../../tools/market_trace.py). The digest covers serialized simulation state, player, clock, visibility and pending edits. It excludes the wall-clock timestamp set at open.

| Seed | Spawn | Drainage domains | Surface chunks | Resource chunks | Regional plans | Settlement plans | Route plans |
|---|---|---:|---:|---:|---:|---:|---:|
| `worldseed` | (5, 5, 0) | 4 | 87 | 49 | 10 | 1 | 1 |
| `benchmark-seed` | (192, 384, 0) | 2 | 68 | 49 | 9 | 0 | 0 |

**Next investigation.** Profile simulation initialization on worlds with settlements. Time to the start of simulation initialization fell from 13.86 to 11.66 seconds on `worldseed` and from 12.85 to 10.32 seconds on `benchmark-seed`. The remaining median interval to world ready on Python was 12.13 seconds on the first seed and 1.88 seconds on the second. Progress timestamps give approximate boundaries. They do not isolate individual systems or establish which one caused the difference.

## Implementation boundary

The [table builder](../../tools/blood_terrain/tables.py) asks the existing Python generators for seeded lattice values, range segments and prevailing wind. Basin and valley geometry is constructed inline in the game, so the experimental packer mirrors those two calculations using the same seeded feature hashes. Keep the differential tests if those algorithms change. All inputs include the far climate interpolation corner and 576-cell upwind margin.

The [Blood sampler](../../tools/blood_terrain/sample.blood) calculates integer landforms, climate nodes, interpolation and fertility. Signed division rounds down for negative coordinates and offsets. Its `ws_sample_v1` export writes 21 signed 32-bit values per cell, including the two signed wind components. The [Python adapter](../../tools/blood_terrain/generation.py) retains only the latest grid and uses ordinary Python sampling outside it. Terrain rules, cave placement, runoff, rivers, sites and resources remain in Python.

The two experiments share [child-process supervision](../../tools/blood_worker.py). The DLL loads in the benchmark child. The terrain protocol accepts worldgen 8 or 9, dimensions 1–256, spacing 1 or 16 and origins within ±1 billion cells. Scratch storage covers at most 45×45 climate nodes. The worker checks native status and trap codes. Invalid replies or mismatches stop the experiment. Run with the outer deadline below. Production recovery, distribution, other platforms and live gameplay frame rates remain untested.

**Development checks.** Blood check, two Blood tests, the release DLL build and Python compilation passed. All 69 targeted Python tests passed across both prototypes, v8 landforms, climate, topography and promotion, v9 surface and compatibility, hydrology and pregeneration. [New regression cases](../../tests/test_blood_terrain.py) include all seven geological provinces, signed winds, negative belt boundaries, overlapping grid order, the maximum grid, unsupported versions and materialization with prepared hydrology. With both DLL paths pointed at missing files, the six Python-only prototype checks passed and the six native tests skipped. Full release validation was outside this experiment.

## Reproduce on Windows

Use the [same verified Blood archive and build prerequisites](BLOOD_FLOW.md#reproduce-on-windows) as the flow experiment. No flow DLL is required for terrain. Run from the repository root in PowerShell and build the experimental DLL from source. The measured DLL had SHA-256 `c42f4c14142e39574bb86b7d5baadb85c43cd6c4ed41207add1ed1a9fbc8fe3b`.

```powershell
$blood = (Resolve-Path .task-work\blood-0.0.27\bin\blood.exe).Path
$runner = (Resolve-Path tools\run_ci_check.py).Path
$env:BLOOD_OFFLINE = '1'
$env:BLOOD_CPU = 'x86-64'
$out = (New-Item -Force -ItemType Directory build\blood-terrain).FullName
Copy-Item tools\blood_terrain\*.blood -Destination $out
Push-Location -LiteralPath $out
try {
    python -u $runner --name terrain-check --timeout 60 -- $blood check
    if ($LASTEXITCODE) { throw 'Blood check failed' }
    python -u $runner --name terrain-test --timeout 60 -- $blood test
    if ($LASTEXITCODE) { throw 'Blood tests failed' }
    python -u $runner --name terrain-build --timeout 60 -- $blood build ws_terrain --release --emit cdylib --emit-header ws_terrain.h -o ws_terrain.dll
    if ($LASTEXITCODE) { throw 'Blood build failed' }
} finally {
    Pop-Location
}
python -u tools/run_ci_check.py --name terrain-tests --timeout 180 -- python -u -m unittest -v tests.test_blood_terrain tests.test_blood_flow
python -u tools/run_ci_check.py --name terrain-benchmark --timeout 240 -- python -u tools/bench_blood_terrain.py --pairs 6 --output logs/blood-terrain.json
python -u tools/run_ci_check.py --name terrain-startup --timeout 300 -- python -u tools/bench_blood_startup.py --pairs 4 --output logs/blood-startup.json
python -u tools/run_ci_check.py --name terrain-startup-alt --timeout 300 -- python -u tools/bench_blood_startup.py --seed benchmark-seed --pairs 4 --output logs/blood-startup-alt.json
```

Use `--case domain`, `--case region` or `--case chunks` to isolate one generation workload. The JSON files include individual timings and output checks. Compiler files, built artifacts and raw run logs stay local.
