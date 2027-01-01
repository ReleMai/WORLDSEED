# Skydive playthrough 1 · The working town

[Playtest dictation](../Skydive%20dictations/Skydive%20dictation%20playthrough%201.md) · [House screenshot](../Pasted%20image%2020261231220436.png) · [Rooms and work surfaces](SKYDIVE_INTERIORS.md) · [Fields and streets](SKYDIVE_LANDSCAPE.md) · [Inns and justice](SKYDIVE_JUSTICE.md) · [Measurements](../evidence/blood/skydive.json)

## Playing this build

Run `RUN_WORLDSEED_BLOOD_PREVIEW.bat` from the project root on the development PC. The local preview DLL has been rebuilt. Use a new settlement for the divided practice field and fresh room layouts. Saved rooms keep their geometry. Existing markets and prisons only adopt secure storage where there is space. The stored world generation and river versions stay pinned. The trials used read-only SQLite backups of Highshore. No test altered the original.

1. Find a staffed market hall. Introduce yourself at the desk, browse actual stock, choose quantity and add up to eight different items. Click a line to remove it. **Buy order** sends the merchant to the shelf. You receive a receipt and pay on return. Two staged Highshore traders completed both legs in 60 movement steps each. Orders cost 60 and 30 copper. The test placed the participants at the desk and supplied test money. A blocked delivery, heavier load or changed quote leaves a recoverable order. Delivery runs synchronously. The coffer holds separate treasury funds. A sale pays the merchant, it does not put the same money in both places.
2. Try the mill, bakery, inn, barracks, prison, watchhouse, butcher or weavery. Ask a friendly guard about the captive. Check a night handover, prisoner effects and the lock on the evidence door. The watchhouse remains a planned service post near the defense quarter. Staff availability matters during closing rounds.
3. Right-click a plant and drag over several with **Weed all plants** or **Harvest all plants**. The player walks between reachable plants. An interrupted job preserves completed work. Hollowfield had 398 plants on 1,303 cells, seed in reserve and six farmers. A partial crop alone does not diagnose a seed shortage. Investigate the time to finish sowing over a full season.
4. Try the new outdoor practice actions at a dummy or target. Dry technique practice spends 10 minutes and 8 stamina without firing a projectile. During daylight, watch assignments rotate to physical practice equipment. An adjacent guard completing duty earns matching profession experience. Test the timing with an active shift, as an emergency or a different assignment can take priority.
5. Try to save from a fight. Manual saves display a warning, ordinary autosaves and milestones wait, and the low-level checkpoint also refuses. On death, an old checkpoint already in combat returns to the title so it cannot repeatedly resume the same fatal fight. This does not repair an existing unsafe checkpoint.

## What the evidence supports

Hale Reedwater was occupied by a household delivery. On the copied save the new inn handover produced two paid NPC bookings. Nessa Wolffield was queued to sell bone meal, moved within 15 minutes and continued with other tasks. A permanent freeze was not reproduced. The market test did not reproduce an all-day stall by the counting-room worker. The original 33-copper incident, lost guard sighting and exact injury sequence remain unconfirmed. See the watch note for the tested warrant, recovery, vision and nighttime rules.

Weather and current vision remain governed by the physical simulation. Spring snow is possible in a cold area. Accumulation still comes from the existing weather simulation. Outdoor animation now follows the selected time rate and freezes while paused. Waiting for a world tick, idle weather formerly had a 50 ms redraw threshold. The new outdoor target interval is 16 ms. Neither interval guarantees that a frame can finish in time. The standing test below is short and does not establish seasonal snow continuity or performance under sustained movement.

## Blood, persistence and presentation

The release-mode x64 Blood library adds operations 7–10 to `ws_industry_v1` in `tools/blood_terrain/skydive.blood`. Live play uses them for room clearance scores, crop route ordering, watch and inn phases, and order affordability. Python remains the reference and owns state mutation, collision, transactions, permission checks and interface orchestration. Four bounded 1,440-entry duty tables amortize worker calls. The preview falls back to Python on a worker error. Rebuild from the Blood sources on other machines. The DLL is local build output.

Plan v24 gives the two kinds of practice separate lanes. Existing v23 and earlier plans retain their version. Training post indexes rebuild with active settlement bindings. Rotation uses the existing ward-patrol namespace. Existing saves keep the current database schema. Interior furnishing version 3 and evidence handling are described in the linked component notes. No separate crop, trading or prisoner inventory was introduced.

PixelLab usage moved from 5,000 to 4,754 subscription generations available. The integration uses 12 sheets at 512 × 128 and 10 at 384 × 96. Each has four square views ordered south, west, north and east. The terrain strip contains four 64 × 64 tiles. The order strip contains three 32 × 32 icons. A 32 × 48 handheld torch follows the patrol sprite's directional grip. The new art supplements existing animations. There is no new seated character animation.

## Measured speed

A bounded one-core Python 3.14 replay on Windows used three fresh copies of the same save, one each for Python, Blood and Blood with comparison enabled. Each pace received six seconds of synthetic input at 125 ms intervals. The unverified columns below are elapsed CPU-side wall times for the simulation including worker communication. They exclude startup and rendering.

| Pace | Game minutes | NPCs changing tile | Python | Blood |
| --- | ---: | ---: | ---: | ---: |
| 1× | 4 | 29 | 79.92 ms | 60.26 ms |
| 4× | 16 | 33 | 209.09 ms | 150.96 ms |
| 8× | 32 | 42 | 504.78 ms | 315.37 ms |

Total simulation time fell from 793.79 to 526.59 ms, a 33.7% reduction in this run. This compares the whole hybrid preview to Python. It cannot attribute that saving to the four new operations. The new microbenchmark alone took 444.5 µs in Python versus 940.9 µs through the worker (25 warm repetitions, medians). Packing and communication dominate small batches. Revisit batching before moving more fine-grained calls. Run `python -m tools.bench_skydive path/to/copy.db` under the bounded runner. All 7 reference batches and all 27 live town batches matched. Final `LivingWorldState.to_dict()` matched after excluding the real-time offline timestamp. This comparison does not cover all seeds, saves or rendered pixels.

The hidden 1920 × 1080 OpenGL window on an RTX 4060 Ti exercised the normal event loop, forced focused, with a stationary player for 240 frames per pace. This is a developer smoke test. A separate forced full redraw stress averaged 27.9, 25.8 and 24.2 FPS. The normal loop measured the following results.

| Pace | Average FPS | Median frame | p95 frame | Worst |
| --- | ---: | ---: | ---: | ---: |
| 1× | 40.3 | 16.55 ms | 43.57 ms | 70.52 ms |
| 4× | 34.6 | 37.60 ms | 47.35 ms | 73.07 ms |
| 8× | 30.7 | 39.34 ms | 50.84 ms | 132.38 ms |

Sustained 60 FPS failed. The final frame submitted 1,848 sprites, 477 draw calls and 2,384 scissor regions. Prioritize measuring snapshot rebuild, overlay upload and composition separately on moving frames. Uncapped reuse of a resident scene was much cheaper, but it cannot stand in for gameplay.

## Validation and handoff

Compilation passed. The Blood package executed 109 tests. Targeted groups passed with 70 UI tests, 61 interaction and runtime tests, 44 checkpoint, market, home and property tests, and 31 planning and preview tests. Groups overlap. Separate component runs are recorded in the linked notes. A 970-person trading fixture now tests a protected daily reserve of 324 portions, a surplus of 210 and settlement of the final trip at its actual arrival time. The ship and port occupations now have physical work kits. The lock regression checks every door including the always-open inn. A checkpoint after the GPU run verified without database faults. Full release hardening and a long multi-season playtest are outstanding.
