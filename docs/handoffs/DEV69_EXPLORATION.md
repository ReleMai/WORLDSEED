# Dev69 — Walking, wilderness starts and interiors

Run `python run_worldseed_gpu.py` from this checkout. The changes apply to the persistent GPU game. New placement applies only when creating a wilderness character. All measurements used separate test databases.

## What changed on screen

| Same save at the river | |
| --- | --- |
| ![Dev68 with the player ring](../evidence/dev69/river-before.png) | ![Dev69 continuous explored terrain](../evidence/dev69/river-after.png) |
| [Dev68 at 1280 × 720](../evidence/dev69/river-before.png) | [Dev69 at 1280 × 720](../evidence/dev69/river-after.png) |

The shader and Alt overlay no longer draw a circle at the sight limit. Live ground and last-seen ground share an ambient palette. Animated weather fades inward. Only the unexplored frontier fades to black, so a fresh character can still have a roughly round patch of explored land. Sight, closed rooms, target checks and the roof and tree cutouts remain in effect. Water depth transitions blend across admitted water cells while collision still uses actual depth.

### Bundled art

The GPU samples three [Poly Haven CC0](https://polyhaven.com/license) diffuse maps in world coordinates. The game decodes the bundled 1K JPEGs to bounded 320 × 320 detail layers once per material cache. Their texture combines with the terrain catalog's palette. No network is needed to play. The files in `worldseed/assets/ground/` match the publisher's download checksums.

| Source and artist | File | Publisher MD5 |
| --- | --- | --- |
| [Leafy Grass](https://polyhaven.com/a/leafy_grass) · Charlotte Baglioni | `leafy_grass_diff_1k.jpg` | `0dbc071e91d6905edfcfbe8eb785a1ab` |
| [Forest Ground 01](https://polyhaven.com/a/forrest_ground_01) · Rob Tuytel | `forrest_ground_01_diff_1k.jpg` | `236e7d928f5e357a194fd92de189cbe4` |
| [Coast Sand 01](https://polyhaven.com/a/coast_sand_01) · Rob Tuytel | `coast_sand_01_diff_1k.jpg` | `a1e243fc8635806381505c7dc44b192a` |

## Walking and entering buildings

Windows, Core i7-14700K, RTX 4060 Ti, Python 3.14.2, pygame-ce 2.5.8. Baseline `e2dc097`. Timings below are milliseconds. Lower is better.

| Measured action | Dev68 median | Dev69 median | Dev68 → Dev69 p95 |
| --- | ---: | ---: | ---: |
| River at 1280 × 720, move and present | 41.47 | 8.61 | 45.54 → 15.28 |
| Foraging area at 1920 × 1080, move and present | 74.74 | 15.90 | 86.44 → 27.40 |
| Mistbrook, first entry through first visible frame | 208.30 | 52.95 | — |
| Same doorway, repeat entry through first visible frame | 48.90 | 15.27 | — |
| Inside, walk and present | 70.51 | 20.17 | 79.14 → 22.88 |

Outdoor runs used copies of the Dev68 `first-light` campaign at (-82, -5) and (-92, -42). After five warm frames, 72 updates alternated horizontal direction every 12 frames at a fixed simulation delta of 1/30 second. This exercises two cells, normal presentation and the frame limiter. It excludes real-time world ticks and does not force a GPU finish. The river view went from 493 to 161 draw calls and the larger view from 480 to 208. These are short samples, insufficient to establish a sustained frame rate.

Indoor runs used the same reduced-preparation `mill-road` save at (-1390, 274), approached the [Outskirt Camp](../evidence/dev69/entry.png) at (-1386, 271) and synchronized the GPU after presentation. Three fresh processes per version alternated, with 40 indoor steps per run. The table shows medians across the three runs, including the median of their p95s. A final repeat after the outdoor shader changes took 50.29 ms on entry and 19.99 ms per step.

The first redraw spent most of its time decoding and scaling large paintings, recomputing wall visibility and lighting, and issuing many small draws. The runtime pack contains 87 scaled versions of the originals. Rebuild it with `python -m tools.pack_interior_textures` after changing indoor sources. Missing or stale entries use the source PNG. Floor patches share materials and reuse visibility work while retaining occlusion. Idle indoor frames stop resubmitting unchanged scenery when fades finish.

Outdoor rendering keeps one detached ground viewport, updates it on terrain or sight changes, and shifts it for fractional movement. The renderer projects scenery after assembling all objects and uploads the retained RGBA interface directly when its byte layout matches. Simulation reuses bounded sight ray geometry, local creature queries, prepared resources and static landform calculations. Sight blockers remain live.

## New characters and world continuity

The climate search in `world/start_sites.py` yields the same ranked candidates lazily. Both tested seeds needed nine coarse samples instead of 4,225. The preliminary search fell from 8.23 to 6.14 seconds for `first-light` and 8.53 to 6.20 for `cliffside-test-7`. The final placement in `systems/wilderness_start.py` checks the prepared shoreline, terrain, occupancy, reachable items and threats within a bounded local search. It adds no supplies.

* [First Light](../evidence/dev69/wilderness.png) started at (-92, -16) with an empty inventory. Stone and edible plants were within five walking steps, previously 29 and 32. After reload, gathering and crafting unlocked an axe and yielded six wood and one bark by 09:36. Two complete starts matched across 313 surface chunks, 289 resource chunks, four hydrology domains, nine regional plans and discovery. The offline timestamp differed. Preparation still took 147–152 seconds on the restricted test process.
* The cliffside test used a smaller 25-chunk preparation window. It started at (5, -89), with fresh water ten steps away. The wolf was 23 steps away, previously 11. Neither seed guarantees safe drinking water or an easy route on other seeds.

The existing save schema, world generation versions, RNG namespaces and village entrance placements are unchanged. The optional `Simulation(new_wilderness=True)` argument is set by new wilderness creation only. Existing saves keep their position. No persistent fields were added.

## Remaining delays and next check

On a test process restricted to logical CPUs 16–23, a 42-step wilderness route fell from 10.73 to 5.45 ms per attempted step, excluding rendering. Sight and discovery matched. A prepared wilderness border without a relevant route or settlement now keeps the prior region window briefly. Local ecology still advances. The first tick across x=0 fell from 38.78 seconds to 91 ms.

Farther west at (-65, -72), first activation still took **19.97 seconds** versus 39.04. About 18 seconds went into settlement materialization. The 12 region, two settlement and one route plans matched the baseline. Next, stage the work ahead of arrival through the existing preparation path and verify the same IDs, deltas, doors and access after reload. Keep all generation out of draw, hover and movement queries. Intermittent native failures in unrestricted local world creation remain unresolved.

## Validation and engine choice

Targeted checks covered rendering, UI, interior transitions, wilderness starts, movement, terrain compatibility, persistence and packaging. Windows ran 12 game-window tests and 57 raster and related tests with its native standalone OpenGL context in place of the unavailable EGL backend. The latter include the tests skipped in normal Windows discovery. All 87 packed textures matched their scaled RGBA originals. Comparisons matched 65,000 wall queries, 130 visible floor sets, 260 paths and 18,769 landform samples. Compilation, content and visual audits, both save verifications and a one-seed, one-year smoke soak passed. Full release testing remains separate.

An Unreal prototype could draw these sprites with [Paper 2D](https://dev.epicgames.com/documentation/unreal-engine/paper-2d-overview-in-unreal-engine?application_version=5.9). Epic's [Python integration](https://dev.epicgames.com/documentation/en-us/unreal-engine/scripting-the-unreal-editor-using-python) runs in the editor. A playable port would need a runtime bridge or a rewrite of the simulation and input layer. If pursued, measure one saved doorway and one new region with the same visibility, actions and saves before committing to a migration. Changing the renderer alone leaves synchronous world preparation in place.
