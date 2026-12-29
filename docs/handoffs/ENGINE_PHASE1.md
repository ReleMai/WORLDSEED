# WORLDSEED Phase 1 · Route synchronization and lumberjack planning

**The first midnight with 27 towns fell from 6.60 seconds to 0.84–0.91 seconds.** Route sync stopped generating 14 remote terrain chunks. The first hourly update fell from about 690 ms to 215 ms. The market walk still misses the 60 FPS target and its p95 frame times increased.

## Scheduled work

Each timing is one simulation-only crossing after the last 27-town replay for that window size. Times are milliseconds. Treat these as individual observations. Timers overlap. For example, claim preparation runs inside route sync, which runs inside midnight.

| Probe | 1080p before | 1080p after | Change | 1392p before | 1392p after | Change |
|---|---:|---:|---:|---:|---:|---:|
| Prepare claim sites | 5,541.31 | 70.72 | -98.7% | 5,536.74 | 71.73 | -98.7% |
| Synchronize routes | 6,346.41 | 653.71 | -89.7% | 6,344.69 | 585.73 | -90.8% |
| Entire first midnight | 6,603.97 | 910.60 | -86.2% | 6,602.93 | 840.00 | -87.3% |
| Select a tree | 604.35 | 38.85 | -93.6% | 612.75 | 36.20 | -94.1% |
| Full logging plan | — | 132.18 | — | — | 130.42 | — |
| Entire first hour | 689.47 | 214.70 | -68.9% | 695.61 | 214.96 | -69.1% |
| Routine checkpoint | 34.88 | 36.65 | +5.1% | 35.54 | 36.95 | +4.0% |
| Arrival | 24.28 | 24.04 | -1.0% | 24.68 | 25.44 | +3.1% |

The lumberjack searched 3,276 cells without finding a suitable tree. The full plan includes the walking area around camp. It generated one chunk at roughly 92 ms, down from seven chunks during the previous search. Phase 0 timed only tree selection and the enclosing NPC update. No complete logging plan timing was available for that version.

With three towns, the hour went from 683 to 209 ms at 1080p and from 690 to 213 ms at 1392p. Midnight with the original routes stayed around 190–197 ms. In both loads one trip due at minute 1285 arrived at minute 1320 as before.

## Market movement

Windows 11, i7-14700K, RTX 4060 Ti driver 617.14, native OpenGL, same seed, scripted clock and camera as [Phase 0](ENGINE_BASELINE.md). Each row gives Phase 0 → Phase 1 in milliseconds. Figures are medians of three run percentiles and the single worst frame across 1,800 measured frames after warm-up.

| Resolution | Towns | p50 | p95 | Change in p95 | p99 | Worst |
|---|---:|---:|---:|---:|---:|---:|
| 1920 × 1080 | 3 | 16.14 → 16.50 | 21.01 → 21.39 | +1.8% | 33.82 → 33.58 | 73.78 → 78.76 |
| 1920 × 1080 | 27 | 15.82 → 16.72 | 20.74 → 21.44 | +3.4% | 34.57 → 34.99 | 72.42 → 75.66 |
| 2560 × 1392 | 3 | 17.75 → 19.18 | 22.79 → 24.26 | +6.5% | 35.51 → 37.81 | 78.22 → 82.25 |
| 2560 × 1392 | 27 | 18.00 → 19.17 | 23.18 → 24.15 | +4.2% | 36.50 → 36.85 | 75.94 → 79.25 |

All 12 final replays matched their uninstrumented controls. Comparing both versions, the camera, trajectory, visible counts, 40 tile crossings, 14 game minutes, 53 NPC path requests and 8,472 cost checks matched. No chunks were generated and no database rows changed during measured movement. Both loads had 72 named NPCs and 3–6 people visible. Residents increased from 607 to 6,177 through distant aggregates. This does not establish dense crowd or combat capacity.

At 2560 × 1392 with 27 towns, median simulation time was 0.76 → 0.75 ms and presentation was 17.20 → 18.37 ms. The benchmark does not separate driver, GPU and other desktop costs. Within Phase 1, adding 24 towns changed ordinary-frame p95 by −1.73% to +1.59% across pairs. The scripted walk ends before the scheduled spikes.

## Changes and compatibility

- **Territory.** Route sync ranks the same regions and issues the same IDs. Each spacing check uses nine set lookups at most. A distant claim participates in control, supply, damage and history immediately. Its coordinates are provisional until `TerritorySystem.materialize_region` checks the active, prepared watershed. It uses the existing hashed order across at most 625 cells. A completely blocked site stays pending for a later preparation pass. Returning from underground retries the active region. A bound site never moves.
- **Save and presentation.** The additive `ClaimMonumentState.placement_pending` flag defaults to false for existing saves. A reported region can still mention a claim. Its exact marker, physical inspection, discovery and guard destination require a bound cell. The save schema stays at version 3. Generation versions, controls, RNG namespaces and simulation cadence are unchanged.
- **Regional planning.** A missing watershed row is memoized only while generating one regional plan. Dry boundary cells skip current calculations. Rivers, lakes and sea edges retain their original ranking.
- **Forestry.** `World.surface_reader()` uses resident terrain, persisted deltas and versioned generated chunks, then the canonical point projection for missing cells. It retains up to 32 chunk lookups per planning pass. Prepared resource placements take priority. On uncached v3+ cells the existing structural roll rejects impossible trees before terrain evaluation. The planner checks mod tags, seasonal placement, terrain edits, clearing, depletion, competing claims and worker access. The camp apron and a reserved tree trip are prepared for the existing resident-only pathfinder. A successful trip can still load cold terrain.

## Verification

- [Phase 0](ENGINE_BASELINE.md) and [Phase 1 measurements](../evidence/dev92-market-phase1.json) use the same trace. Run the two commands in the baseline with fresh output names. Two additional nested timers cover the full logging plan and local claim placement. The benchmark still refuses an incomplete replay.
- A separate audit replayed an existing Phase 0 checkpoint under both loads. At the end of the trace, minutes 536, 540, 1320 and 1440, after waiting, after another network sync and in the saved state, comparisons excluded wall-clock metadata and the new flag. NPC tasks, positions, routes, claim records, discovery and overall state matched their corresponding Phase 0 snapshots. All 14 new claims resolved to the same passable cells when their terrain was prepared. An immediate second 27-town route sync took about 11 ms on this checkpoint. This isolates a warm refresh.
- Fresh local and distant worlds also reproduced both Phase 0 control hashes after removing only the additional claim flag from the standard comparison. A fresh 27-town world had 16 pending claims including the original two. All 16 bound at their original anchors in a separate materialization check. The save verifier passed on a 27-town checkpoint with 14 pending claims.
- Compilation, 198 targeted tests and a full-policy, one-seed 120-day smoke soak passed. Tests include legal site selection, unprepared watersheds, legacy saves, blocked cells, returning to the surface, read-only atlas markers, tree selection across resource versions 1–5, camp access and route and hydrology regressions. Updated a stale menu test to check both the tile and personal action pages introduced by Dev91 while retaining cancellation and layout checks.

**Next** — profile first-time regional route costs and camp terrain preparation. Compare presentation costs in interleaved runs on the same desktop. The remaining 0.84–0.91 second midnight and 215 ms hour are visible stalls. The benchmark did not measure the cost of a successful logging trip. Large battles, long-world growth and full release validation remain open.
