# Blood simulation rewrite

This handoff records the earlier preview at `28fc891`. See [pathfinding and rendering](BLOOD_PATH_RENDER.md) for the current measurements and [the inventory](BLOOD_INVENTORY.md) for current ownership.

## Try the preview

Launch [RUN_WORLDSEED_BLOOD_PREVIEW.bat](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) with the [current Windows DLL](BLOOD_TERRAIN.md#reproduce-on-windows). Rebuild older DLLs to get the five new exports. Choose a new wilderness character for accelerated generation and play, or a capital for a populated starting area with Python creation. Look for **Blood gameplay** when entering the world. The ordinary game remains Python. The preview keeps its own settings and saves under `.blood-preview/`.

The [preview](../../tools/blood_terrain/preview.py) transfers one worker from the threaded loader to the [live session](../../tools/blood_terrain/play.py) only when the simulation instance matches. Resuming a compatible save starts a fresh worker. Only one unmodded game with worldgen 9 and settlement plans 17 can run at once under these temporary hooks. Returning to the menu or leaving the launcher releases the worker.

## What runs where

| System | Blood implementation | Python authority |
|---|---|---|
| [Decisions](../../tools/blood_terrain/decisions.blood) | Score ten goals, resolve conflicts, preserve goal hysteresis and rank individual jobs by priority, demand and stable ties | Needs, schedule preferences, supply availability, physical labor checks, task construction, reservations and effects |
| [Outdoor movement](../../tools/blood_terrain/outdoor.blood) | Compute terrain cost table and predict the ordered bounded A* search using an 81×81 rolling cost estimate | Query actual weather, occupancy, locks, hazards and crossings in reference order. Correct the search on a changed cost and perform movement |
| [Resource searches](../../tools/blood_terrain/extraction.blood) | Generate logging search rings with claims removed, exclude blocked harvest cells and reuse native terrain sampling for sparse reads and logging access | Consult real trees and plots, preserve early stops and exact chunk access, deplete resources and transfer goods |
| [Scheduling](../../tools/blood_terrain/schedule.blood) | Merge hourly and fixed tick boundaries, split and merge daily timetable intervals across midnight | Set the clock, evaluate current leisure needs, execute hourly effects before coincident local ticks and retain existing long-wait rules |
| [Resident data](../../tools/blood_terrain/window.blood) | Keep up to 4,096 actor coordinate triples, apply full or changed rows and return four distance tiers per word | Own actor identities and order, spatial buckets, eligibility and the [worker](../../tools/blood_terrain/worker.py) lifetime |

The host also caches up to 128 event streams, 64 daily templates and 4,096 routine identities. The native clock projection covers up to 30 days at once. Unsupported cases use Python. Worker failures fall back before committing an affected calculation. No player command is replayed. New buffers and caches are disposable. There are no changes to saves, generation versions, RNG namespaces, UI controls or the regional plan authority.

## New wilderness worlds

Windows, i7-14700K, RTX 4060 Ti, Python 3.14.2, Blood 0.0.27 release build. Each seed used four alternating Python and preview pairs plus one separate verification start. The [benchmark](../../tools/bench_blood_engine.py) includes starting the worker and returning the game context. Menus, GPU setup, compilation, verification and entering live play are outside the timer.

| Seed | Python median | Preview median | Time saved |
|---|---:|---:|---:|
| worldseed | 25.251 s | 5.736 s | 77.3% |
| spawn-parity | 17.932 s | 5.007 s | 72.1% |
| benchmark-seed | 13.283 s | 4.329 s | 67.4% |
| Sum of medians | 56.466 s | 15.072 s | 73.3% |

All 27 starts matched their per-seed reference. The three output records also matched those from the [first live preview](BLOOD_ENGINE.md). Its corresponding medians totaled 15.083 s, so the new live work leaves generation essentially unchanged.

## Gameplay

The [replay](../../tools/bench_blood_play.py) starts every trial on a private copy of the same save for that scene. It runs ten warmup frames, 240 measured movement frames at a fixed input cadence of 30 Hz and a separate command to wait 60 game minutes. Worker setup and loading are excluded. Three rounds rotate Python, the first live preview's indoor paths and actor selection, and the current preview. This compares the previous feature set on the same checkout. Four additional pairs alternate Python and the current preview with GPU presentation. Figures are medians across trials in milliseconds.

| Market, 69 active NPCs | Python | Previous | Current | Saved vs Python | Saved vs previous |
|---|---:|---:|---:|---:|---:|
| Mean simulation frame | 3.460 | 2.823 | 2.607 | 24.7% | 7.7% |
| Simulation p95 | 2.741 | 2.747 | 2.641 | 3.6% | 3.9% |
| Simulation p99 | 27.30 | 18.81 | 18.15 | 33.5% | 3.5% |
| Worst simulation frame | 505.48 | 425.29 | 376.20 | 25.6% | 11.5% |
| One-hour wait | 1,766.80 | 1,610.41 | 1,421.49 | 19.5% | 11.7% |

The market replay moved on 235 frames and crossed 16 tiles. The wilderness control had 102 distant NPCs and none active. Mean frame cost there was 0.261 ms in Python, 0.132 ms in the previous preview and 0.132 ms now. The wait cost 28.53, 14.03 and 13.73 ms respectively. This lightly loaded scene mostly benefits from the existing actor window.

| Market at 1920×1080 | Python | Current | Saved vs Python |
|---|---:|---:|---:|
| Mean frame | 19.41 | 18.79 | 3.2% |
| p95 | 20.85 | 20.93 | −0.4% |
| p99 | 44.27 | 35.69 | 19.4% |
| Worst frame | 538.93 | 409.98 | 23.9% |

All four pairs improved the mean and p99. The p95 result split two each way. The current preview averaged 2.84 ms in simulation and 15.91 ms in presentation, including driver waits. Between 69 and 112 of 240 frames exceeded 16.7 ms. This still misses steady 60 FPS. The worst frame was always frame 34. The current NPC tick alone took 382 ms there, including 47 ms for the single newly generated chunk.

## Where the time went

Separate cProfile runs used the same market checkpoint. Treat these as cumulative costs within instrumented runs. The stage timings overlap.

- During movement, five NPC ticks took 2.04 s in Python and 1.32 s in the preview. Planning 66 goals and tasks took 1.23 s and 0.78 s. One logging plan cost about half a second in Python.
- During the wait, 60 NPC ticks took 5.54 s and 4.04 s. Outdoor planning for 159 walks took 3.51 s and 2.64 s. In both versions, the game checked 84,138 live step costs. These still took 2.29 s in the preview.
- Across play and the wait, Blood proposed 244 outdoor routes. For 28 searches every estimate was exact. For 216 a changed live cost required the Python adapter to finish A* using the observations already made. All 89,375 ordered probes matched the reference, including the corrected searches. The speedup combines native calculations, Python indexing and caching.
- Actor transfers used 73,326 bytes for 60 full windows and 97 updates, compared with 145,569 bytes under the previous protocol. Outdoor requests and replies used 437,860 bytes. Always sending the entire grid and maximum reply would require 11,295,736 bytes. Both figures count protocol fields, excluding OS framing. The outdoor comparison is a calculated full-buffer baseline.

The next simulation priority is a bounded live cost projection for pathfinding that respects occupancy, doors, crossings and changing hazards. Recheck the exact probe order and the slow tick before promoting it. Presentation is a separate constraint on ordinary frames.

## Verification

Both scenes matched exactly across all 30 gameplay replays including the eight rendered runs. Each scene also matched the previous build's recorded movement results before the longer wait. The [replay comparison](../../tools/market_trace.py) covers the save projection excluding the offline wall timestamp, turn, clock, player position, inventory, vitals, visibility and dirty tiles. It checks the movement trajectory, path and generated-chunk counts, and end state. The rendered runs compare display configuration and visible counts per frame. Pixel equality is outside this test.

Each separate untimed comparison checks 70 points per scene, comprising 65 local ticks, one hourly NPC update and the contents of the surface, resource, plan delta and tile delta tables. Market verification covered 114 goal choices, 613 offers across 16 occupation selections, 4,740 routine reads, six event streams, 375 activation queries, 349 indoor searches and all outdoor searches. Both logging searches, 489 sparse terrain reads and one access chunk matched. Farm exclusions ran in focused tests because this replay requested no harvest fields. There were no worker errors or unsupported-case fallbacks in either replay.

The [threaded loader and save check](../../tools/check_blood_preview.py) matched initial state, physical projection, nine generated and delta tables, a later hydrology sample, movement, a ten-minute wait, a stock Python reload and continued play. Both disposable saves passed verification. Setting up live hooks with the retained worker took 0.32 ms in that check. The headless market benchmark, which loads an existing save, took a median 499 ms to start and set up a fresh worker. A separate 1280×720 GPU smoke test checked the worker process identity across creation and play, closed to a checkpoint, resumed, rendered and confirmed cleanup on both exits.

An additional full-day check used two fresh market copies starting at minute 480, one in Python and one with `live_simulation(sim, verify=True)`. It called `sim._advance_time(60)` 24 times on each copy to isolate scheduling from player commands. The state digest and [invariants](../../tools/soak_matrix.py) matched at every hour through minute 1,920. There were 1,440 ticks, 115,501 routine reads, 3,512 goal choices, 1,861 indoor routes and 2,680 outdoor searches. Blood predicted 1,442 searches exactly. Python corrected 1,238, and the reference replay confirmed all 1,474,459 ordered probes.

A separate command replay used 13 successive 60-minute waits on fresh market copies. Both versions entered combat at minute 1,200. The thirteenth wait consumed one combat tick and ended at minute 1,201. All 13 state, combat and invariant checks matched.

Blood check and all 44 Blood tests passed. Python compilation, 139 hybrid tests with local libraries and 239 existing simulation and integration tests passed. Simulating absent DLLs gave 91 passes and 48 native-only skips. The new [decision](../../tests/test_blood_decisions.py), [outdoor](../../tests/test_blood_outdoor.py), [resource](../../tests/test_blood_extraction.py), [schedule and window](../../tests/test_blood_schedule.py) and [launcher](../../tests/test_blood_preview.py) tests exercise ties, live changes, failure handling and cleanup. The stock Python one-year smoke soak also passed with no invariant errors over 120 days and 605 boundaries.

## Reproduce

Build from the checkout using the [Windows steps](BLOOD_TERRAIN.md#reproduce-on-windows). The tested x86-64 DLL had SHA-256 `ca8062a7397ff484d3be855ef07f8542f4d4bca66bb81de775e280c78a216471`. The DLL, private saves and local benchmark outputs are excluded from Git.

```powershell
foreach ($seed in 'worldseed','spawn-parity','benchmark-seed') {
    python -u tools/run_ci_check.py --name "migration-$seed" --timeout 385 -- python -u tools/bench_blood_engine.py --seed $seed --paired --rounds 4 --verify --output "logs/blood-migration-$seed.json"
    if ($LASTEXITCODE) { throw 'Generation check failed' }
}
python -u tools/run_ci_check.py --name play-market --timeout 300 -- python -u tools/bench_blood_play.py --scene market --rounds 3 --frames 240 --wait 60 --gpu 1920x1080 --profile-dir logs/migration-profiles --output logs/blood-runtime-market.json
python -u tools/run_ci_check.py --name play-wilderness --timeout 150 -- python -u tools/bench_blood_play.py --scene wilderness --rounds 3 --frames 240 --wait 60 --output logs/blood-runtime-wilderness.json
python -u tools/run_ci_check.py --name preview-roundtrip --timeout 150 -- python -u tools/check_blood_preview.py --seed worldseed
python -u tools/run_ci_check.py --name hybrid-native --timeout 160 -- python -u -m unittest discover -s tests -p "test_blood_*.py" -v
```

The optional `--profile-dir` repeats both headless implementations after timing and writes separate play and wait profiles. The benchmark fails if these extra runs diverge from the timed replays. Run native comparisons locally and publish the group once. Hosted Fast Gate runs the DLL-free tests. Release packaging and long-duration certification remain separate.
