# Skydive playthrough 2 · Town life and performance

[Visual gallery](../evidence/skydive2/Playtest.md) · [Rooms and civic work](SECOND_ROOMS.md) · [Costumes, prison searches and monster alarms](SECOND_COSTUMES.md) · [Stories, directions and regions](SECOND_STORIES.md) · [Measurements](../evidence/blood/skydive2.json)

## How to play

Run `RUN_WORLDSEED_BLOOD_PREVIEW.bat` from the development checkout. The local preview DLL has been rebuilt. Start a fresh world to see settlement plan v25. Existing worlds retain their recorded plan version, geography and saved rooms. New room layouts apply when the game furnishes a fresh floor. A misplaced legacy inn bunk waits for the room to clear and a valid bed site before moving.

- Ask an introduced resident for directions. Choose a local destination to get a bearing and a map pin. Try the work board, bounty board, bakery or farm. The bearing points straight toward the destination. Buildings and obstructions still matter.
- Rent an inn room downstairs and check the number on your door. Check the Brass-tapped tavern bar for brown ale, hop beer, red wine and rye whiskey. It has its own storage panel art. Recipes and stock now include all four drinks.
- Visit the market during a shift. Staff can offer goods from an actual consignment, and an empty counter explains the shortage. An out-of-stock merchant can still have nothing to sell.
- Watch a guard drill beside the dummy. Look for the mayor at the writing desk. Mayors count money and can request supplies through the town's existing trade routes.
- The prison watch can challenge a sneaking visitor and search for stolen property. Taking a keeper's key displays skill-dependent odds. Civilians who see a hostile beast can flee, call the watch or fight. Distance, health, equipment and sight affect the response.

## What changed

**Appearance.** The start and scenario screens use different four-layer PixelLab landscapes. Reduced motion holds them still. The two character builds gained directional hair, fitted clothing and training and office actions. The town linen and dune mail have all eight facing directions and walking phases. Other cuts still use some existing layers. Work gestures have specific facings. See the [animation scope](SECOND_COSTUMES.md).

**Rooms and goods.** Layouts reserve approaches to doors and stairs, group seats with tables, and space lamps. Closed solid doors stop sight. Guest locks, pews, ovens, hearths, cabinets and room thresholds have dedicated placement or art. A single PixelLab sheet supplies distinct grain sacks, baskets, pantry crates, bread racks and smith racks. Twenty-nine storage definitions describe intended supplies. Open surfaces and sacks have no lock. A legacy paper-only bar keeps the parchment when the drinks are added once. One copied town produced 11 goods at Alden's desk and 10 at Rowan's.

**Regions.** Dune Court, Pine March and Reed Coast each draw from a sheet with residential, workplace and civic facades and a stall. Real entrances and signs still follow the plan. Smaller outside collision margins make corners easier to pass. Dry farms favor sheep and chickens and new residential yards omit redundant water barrels. Founding stock substitutions use existing goods, including barley, copper ore, pine boughs, trout and cod where appropriate. Regional faith, faction titles, guards, wildlife habitat, road company equipment and three paid orders share this geography. The underlying species catalog and some specialized building shapes remain shared.

**Conversation.** The authored Ink source exports to local game data. It covers 35 rewritten books, 14 destinations and five ways to respond to needs. Questions name the topic, helpful choices show the relationship effect and fluency conveys the corresponding vocabulary. The exporter and repeat check run outside the game. No hosted writing service receives a save.

## 1080p gameplay

One late-evening Ironshore market on a GeForce RTX 4060 Ti, Windows WGL and the Blood preview. The old run used 240 swaps per pace. The updated runs used 30 seconds per pace after 32 warm-up frames. These are hidden-window swap intervals, including weather and animation frames between simulation snapshots. The two durations differ and the evolving town encounters different clock boundaries. A separate held-key walk reverses direction every 1.25 seconds. Walking returns to 1× by design.

| Activity | Earlier FPS | Updated FPS | 95th percentile | Worst frame | Over 16.67 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Market 1× | 45.3 | 94.99 | 12.35 ms | 37.60 ms | 19 / 2,850 |
| Market 4× | 39.5 | 86.16 | 18.34 ms | 103.95 ms | 287 / 2,585 |
| Market 8× | 35.8 | 82.83 | 20.05 ms | 95.36 ms | 372 / 2,487 |
| Walking 1× | — | 61.20 | 19.73 ms | 57.81 ms | 410 / 1,836 |

**Sustained 60 FPS remains open.** The next performance work is to reduce scene rebuilds at walking cell boundaries and spread the cost of expensive simulation boundaries without changing their ordering. A visible desktop run and physical keyboard play are still needed to judge frame pacing and the original sight-edge bounce.

## Engineering and verification

- The GPU retains one remembered ground pass and a bounded, padded walking surface. Disjoint static tiles can be reused. Current sight, neighbor masks, terrain, scale, camera and appearance invalidate cached work. Movers entering or leaving sight still request redraws. Hidden residents still walk. A sampled stationary frame matched the uncached scene exactly. Two walking samples had maximum color differences of 5 and 8 on a 255-point scale when rasterized through the padded viewport.
- The Blood town worker handles monster responses through operation 11. It batches resident metabolism and reuses crop calculations. A four-hour copy trial cut resident worker requests from 140 to four. Median simulation time at 12 hourly boundaries fell from 16.22 to 14.25 ms. The small isolated kernel bundle still costs more with worker messaging than direct Python.
- Simulation dictionaries matched Python after each of 1×, 4× and 8× on copies of Ironshore and Highshore in both native and verification modes. Only the real-world offline timestamp was excluded. Verified town batches were 9/9 and 25/25 with zero fallbacks. The separate eight-batch kernel checks passed on both.
- Save schema and world geography stay pinned. Old records default missing fields for room facing, inspection, region and company jobs. Stable IDs, existing offer inventories, bounded witness memory and existing notes remain authoritative. Beast damage uses `town-beast-defence` keyed by attacker, creature and turn.
- Targeted development checks included 134 movement and art tests, 132 room and integration tests, 79 Blood tests, 71 UI routing tests and the linked subsystem suites. Counts overlap. Three optional EGL tests in a separate graphics run were skipped on Windows. Native WGL rendering ran on the GPU. The room sweep covered 65 buildings, 84 floors and 102 seat approaches. All eight sampled door exits landed correctly. Compilation, content and visual audits, save verification and the one-seed, one-year full-policy simulation smoke passed. Full release validation remains outstanding.

### Reproduce with a local save

Use a rebuilt preview worker. The benchmarks back up the selected SQLite file into a temporary directory before running.

```powershell
$save = ".blood-preview/saves/Ironshore.db"
python -u tools/run_ci_check.py --name parity --timeout 120 -- python -u -m tools.bench_skydive $save
python -u tools/run_ci_check.py --name market --timeout 150 -- python -u -m tools.bench_town_frames $save --seconds 30
python -u tools/run_ci_check.py --name walk --timeout 90 -- python -u -m tools.bench_town_frames $save --seconds 30 --walk
```
