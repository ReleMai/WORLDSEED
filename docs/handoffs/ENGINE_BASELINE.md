# Dev92 · Market performance baseline

**The largest stall occurred at the first midnight after adding 24 distant towns.** Route synchronization prepared new territorial claims and generated 14 terrain chunks. A separate hourly stall came from a lumberjack seeking trees. Profile those preparation paths before changing simulation cadence.

## Reproduce

From the repository root, with the GPU dependencies installed, choose fresh report filenames. These commands open native game windows. Leave their size unchanged. Closing a window cancels the trace.

```sh
python -u tools/run_ci_check.py --name market-1080 --timeout 360 -- python -u tools/bench_market.py --boundaries --output logs/market-1080.json
python -u tools/run_ci_check.py --name market-1392 --timeout 360 -- python -u tools/bench_market.py --resolution 2560x1392 --boundaries --output logs/market-1392.json
```

Without a native display, select `--resolution simulation`. That measures simulation alone. For a short functional check use `--load local --warmup 12 --frames 48 --repeats 1`. The cap is 1,024 frames each for warm-up and measurement, three repeats per load. Omit `--boundaries` to skip the separate time advances. No player save is accepted. Only temporary copies of one new capital checkpoint are opened, with offline catch-up suppressed.

## Measured workload

The [machine-readable summary](../evidence/dev92-market.json) records per-run totals, controls, hardware, versions and boundary samples. The CLI also emits full phase distributions, counter ranges and the slowest frame breakdown. Timings include nested work. Do not sum percentiles.

- Dev92 base `9b75e0b9eee0643db7dda386faaa5c761dae207a` plus this instrumentation, no mods. Windows 11, i7-14700K, 32 GB, WD Blue SN580 SSD, High performance power plan, RTX 4060 Ti driver 617.14, native SDL Windows OpenGL, dummy audio. Zoom 28, limiter 120 Hz, vsync unrequested. Driver override and GPU execution time are unknown. Flip measures time inside the call. Windows thread CPU samples have coarse 15.625 ms steps.
- Seed `worldseed-market-0`, minute 480, tile (−1095, 633, 0). Select a clear eastbound pair on a planned street within eight cells of a market, favoring residents in sight at both ends. Use the full free-movement and NPC simulation, switching east/west every 15 inputs at a scripted 1/30 s per frame. Pump the realtime driver at 1×. This fixes game time across runs while leaving presentation on wall time. Live wall-clock debt and input-to-photon latency remain unmeasured.
- Both loads have four households and 72 named NPCs, 60 in Tier A. The base has 607 residents in three settlements. The distant fixture uses the existing hinterland generator to add 5,570 Tier D residents in 24 towns. Total residents increase 10.18×. Distant population starts at zero, so the roadmap's exact 10× distant-only comparison is still open. No additional named actors, households or traffic were staged.

## Results

Each row summarizes three runs of 120 warm-up and 600 measured frames. Values in ms are medians of run percentiles, with the single worst measured frame and total missed budgets over 1,800 frames. The player is counted separately from the 3–6 visible people. Visibility means at least one actor quad survives clipping before overdraw. These scenes cannot establish the 300-person target.

| Window | Towns | Median | p95 | p99 | Worst | Frames over 16.7 / 33.3 / 50 / 100 ms |
|---|---:|---:|---:|---:|---:|---|
| 1920 × 1080 | 3 | 16.14 | 21.01 | 33.82 | 73.78 | 477 / 20 / 4 / 0 |
| 1920 × 1080 | 27 | 15.82 | 20.74 | 34.57 | 72.42 | 358 / 21 / 3 / 0 |
| 2560 × 1392 | 3 | 17.75 | 22.79 | 35.51 | 78.22 | 1,790 / 25 / 4 / 0 |
| 2560 × 1392 | 27 | 18.00 | 23.18 | 36.50 | 75.94 | 1,798 / 25 / 4 / 0 |

The camera used 30 and 41 pixels per tile respectively. All 12 runs matched their controls. Each measured trace crossed 40 tiles and advanced 14 minutes with 53 NPC path requests and 8,472 candidate cost queries. No chunks were generated during measured movement and no database rows changed during replay. Across six pairs, adding distant towns changed ordinary p95 by −1.65% to +2.45% when excluding the 14 frames that advanced game minutes. This small range may reflect desktop variability.

At 1080p new-world setup took 36.5 s including street selection. First frames took 61–91 ms. Warm command preparation was the largest measured presentation phase (6.08–6.24 ms median), followed by scene capture and world submission (about 2 ms each). Median simulation cost was 0.74–0.76 ms. Each run's slowest frame occurred on the same NPC tick at measured frame 554 (zero-based).

Controls replay the same inputs without display or profiling. The comparison covers the full state projection including discovery, current sight, player components, pending tile edits, world revision, turn, clock, position trace and database change count. Only `last_offline_wall_time` is removed because loading stamps it with wall time. A mismatch stops the benchmark and leaves the incomplete report. Paired comparisons also require matching Tier A identities at the start, after warm-up and at the end, identical display settings and matching per-frame visible counts.

### Scheduled work

One simulation-only sample per load after the last 1080p replay. These are individual timings, not estimates of p95. The first 60 minutes use live single-minute advances and a fresh 40-turn checkpoint interval. A committed wait then uses the game's action progress hook to time the final minute of each targeted crossing. Lead-ins can use coarse ticks. This sequence differs from continuous minute-by-minute play.

| Probe | 3 towns | 27 towns | Observation |
|---|---:|---:|---|
| Routine save at minute 536 | 34.33 ms | 34.88 ms | Snapshot capture alone took over 20 ms. No rotating backup. |
| Hour at 540 | 683 ms | 689 ms | Seven chunks generated. Lumberjack tree search took 604–606 ms. |
| Arrival at 1320 | 18.13 ms | 24.28 ms | One trip due at 1285 completed on the next hourly processing tick. |
| First midnight at 1440 | 193 ms | 6,604 ms | New towns entered the strategic graph here. Route synchronization took 6,346 ms including 5,541 ms for claim sites. |

The distant fixture starts with the original trade network. The midnight spike measures the cost of connecting the added settlements. A recurring daily cost needs a separate test with the network already prepared. A separate CPU profile traced the claim-site work to `TerritorySystem._physical_cell` checking passability on cold terrain.

## Handoff

`tools/bench_market.py` coordinates the fixture, trace, GPU counts and boundary probes in `tools/market_*.py`. The only game change is opt-in timing around atmosphere, flip and frame limiting in `GpuTerminal`. No save, geography, RNG, gameplay, actor limit, controls or dependency changes. Dev92 retains schema 3 and worldgen 9. Skills and Attributes have separate HUD routes.

Compilation and 66 targeted tests passed, including the four market test modules, native GPU main game, prepared reads, GPU input, runtime profiler and profiling integration. Shared tests check behavior without hardware speed thresholds. Dense crowds, battles, long-world growth and full release validation remain open.

**Next unit** — measure and bound claim-site terrain preparation during strategic route refresh. Compare first and repeated refreshes with identical plans, monument IDs, legal cells, hydrology, damage and discovery. Preserve the existing simulation order and avoid shifting generation to movement or rendering.
