# Pending 1080p gameplay tests

**Deferred at the player's request.** No rendered result for settlement plans 19 or 20 has been recorded. The development desktop still reported 98% GPU utilization when the test was deferred. Leave the other game and its saves alone. Start these measurements only on an idle desktop. Do not compare a simulated tick rate with displayed FPS.

Record the process affinity and run the [standalone correctness check](PROCESSOR_ISOLATION.md) before relying on this machine. Include indoor pickups, the exit through the actual shop door, the lodge at shift change and the path to its stock chest. Retain the older plan 19 comparison as a separate workload.

[Current changes](../handoffs/PROFESSION_HOUSES.md) · [Prior reports and raw data](BLOOD_RESEARCH.md) · [Fault isolation](PYTHON_CRASHES.md)

## What to measure next

| Load | What must happen | What to record |
| --- | --- | --- |
| Silverhaven, capital gates | Start a fresh plan 20 capital by the market. Establish plot count, active walkers and visible actors. Walk back and forth across the street through all first departures. | First ten minute ticks, route searches, labor preparation, display flip, simulation time and missed frames in each backend. Include cold start. |
| Midnight and season change | Advance only a private copy to the last three minutes of spring. Record surviving plots and additional test sowing separately. Walk continuously through midnight, rain, labor allocation and the first household purchases. | The precise boundary frame and adjacent ticks. Identify actual cost of crop sampling, field growth, indoor motion and daily labor. Verify the minute advanced across the boundary. |
| Dense farm and market | Return to Mistfield at harvest, follow a farmer from a field to a store, then a counter. Inspect the stall before and after a caravan visit. | Separately time walking, field rendering, actions and open menus. Record wet fields and the number of distinct active plots. The automatic street trace alone cannot establish this. |
| Busy route and winter | Enter a merchant district across an active crossing. Include a loaded wagon, indoor transitions, a snowfall hour and a saved game with multiple towns. | Report presentation, uploads, stock and door checks. Record peak pause and cold versus warm frames. Compare one identical copy per backend. This requires a separate capture. |

A 60 Hz trace specifies input cadence. The game must still render to a real 1920 × 1080 surface. A 60 FPS deadline is **16.67 ms**. For each trial record actual resolution, GPU, driver, refresh, effective sync, visible counts, frame count, mean frame time, p95, p99, maximum, missed frames and longest sequence of late frames. Report worst observed frame times as well as medians. A rate above 60 on average with gaps is insufficient evidence of sustained 60. If any deadlines are missed, report the count and conditions. Include an uninterrupted five-minute run in normal play before a sustained claim.

## Reproduce the two automated scenes

Build the [current release DLL](../handoffs/BLOOD_TERRAIN.md#reproduce-on-windows) using Blood 0.0.27. Use Windows Python with the project's GPU dependencies. Run from the repository root. Files below are disposable. Keep the first fixture closed, as each replay takes a private copy. The runner rejects output paths that already exist. The three rounds alternate launch order between Python and Blood. A 60-second input trace samples 3,600 frames per arm per round.

```powershell
$env:PYTHONHASHSEED = "42"
$run = "logs/freight-" + (Get-Date -Format "yyyyMMdd-HHmmss")
New-Item -ItemType Directory -Path $run -ErrorAction Stop
$base = "$run/market.db"
python -u tools/run_ci_check.py --name market-fixture --timeout 180 -- python -c "from pathlib import Path; import sys; from tools.bench_market import _prepare; print(_prepare(Path(sys.argv[1]).resolve()))" $base
if ($LASTEXITCODE) { throw "Fixture failed" }
python -u tools/run_ci_check.py --name market-display --timeout 840 -- python tools/bench_blood_frames.py --base $base --display 1920x1080 --hz 60 --seconds 60 --rounds 3 --verify --output "$run/market.json"
if ($LASTEXITCODE) { throw "Market trace failed" }
python -u tools/run_ci_check.py --name season-display --timeout 840 -- python tools/bench_blood_frames.py --base $base --display 1920x1080 --hz 60 --seconds 60 --rounds 3 --season-end --verify --output "$run/season.json"
if ($LASTEXITCODE) { throw "Season trace failed" }
```

The per-arm timeout is 120 seconds. If it trips, examine the last output and contention before rerunning. Use the same arguments with `--display simulation` and new output names for a CPU comparison when benchmarking resumes. To check correctness without any display or timed trials, use `--verify-only --base $base --seconds 16` and add `--season-end` for the season case. Save the JSON and a short interpretation under the [evidence directory](../evidence/blood/) after reviewing for local identifiers.

## Historical context

| Saved run | Python | Blood preview | Interpretation |
| --- | ---: | ---: | --- |
| Earlier 1080p long walk, 3,600 frames | 12.37 ms p95, 513.48 ms peak | 12.25 ms p95, 151.35 ms peak | 96 and 88 missed deadlines. [full-long.json](../evidence/blood/frame-time.json) |
| Plan 18, market, CPU only | 549.48 ms peak | 165.05 ms peak | 37 and 11 misses. [ward-final-market.json](../evidence/blood/market-wards.json) |
| Plan 18, spring boundary, CPU only | 379.42 ms peak | 150.91 ms peak | Five and four misses. [ward-finish-season.json](../evidence/blood/market-wards.json) |
| Contended plan 18, real 1080p | 4,104.16 ms peak | 14,876.57 ms peak | Unusable for an idle GPU comparison. [ward-wharf-play.json](../evidence/blood/market-wards.json) |

Each linked JSON archive uses the indicated filename as a top-level key. Workloads, plan versions and contention differ across rows. Use the paired runs within a row for comparisons.
