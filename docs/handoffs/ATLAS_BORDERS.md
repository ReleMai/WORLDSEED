# Atlas land claims and weather

## Player changes

Open the Atlas and toggle **Influence**. The key, settlement badges and land use the same faction colours as the local livery. Green wilderness marks a confirmed absence of control. Gold lines separate adjoining claims and amber hatching identifies contested land. Hover or inspect a surveyed tile for its recorded authority. When Weather is off, the sidebar also shows the strength of that claim.

**Weather** uses the shared six-symbol PixelLab sheet in the key, map readings and local conditions. Weather symbols drift with the existing visual clock. The temperature, precipitation and wind come from the existing survey. Weather and Influence can stay open together. The claim key then takes precedence and the side panel keeps the weather reading.

## Authority and limits

- `worldseed/world/atlas_frontier.py` reads the existing control ledger, local reports and visited town knowledge. Unknown rulers remain undisclosed. Missing intelligence alone cannot establish wilderness.
- `worldseed/ui/atlas_borders.py` applies the claim to surveyed dry cells only. The travel grid is visible at every Influence zoom. Hexes spanning two regions split at the simulation boundary so each cell agrees with inspection. A gold front requires surveyed land on both sides. A rim in the local coat colour marks the edge of the available survey.
- The authority remains regional. A new map layer does not grant territory or move a frontier. The chart can show a single claimant for an entire journey inside one region. Narrow keys can shorten names. Full names remain available in pageable inspection.
- `atlas_map.py` maps the old `ATLAS:claims` token onto `ATLAS:influence`. `atlas_panel.py`, `atlas_relief.py` and `atlas_sidebar.py` share one detached survey. `atlas_symbols.py` and `atlas_weather.py` reuse the shared guild art. There is no additional nested route, input binding, save migration, generation version or RNG stream.
- The political pass runs when rebuilding the chart raster. It walks visible discovered cells and clips the border strokes and hex grid to the viewport. Hover, layer toggles and animation never generate terrain or request more weather. Temporary image masks are discarded after compositing. The visible key is stored only with the current view.

## Validation

The bounded Python 3.14 run under dummy SDL passed 37 tests across `test_atlas_borders`, `test_dev22_atlas`, `test_dev72_atlas`, `test_atlas_travel`, `test_settlement_atlas_ui`, `test_frontier_lanes`, `test_dev88_scenes.Weather` and `test_ui_rc2.AtlasTravelNavigationTests`. The five new regressions cover discovery gates, unclaimed control, seams through negative coordinates, water and fog masks, visible keys, label placement and observational layer switching.

A disposable checkpoint copy exercised the default, weather, claims and combined views. A controlled multi-claim fixture exercised borders, contested land, wilderness, inspection and the compact key. The captures covered 800 × 540, 960 × 640, 1600 × 900 and 2560 × 1440 layouts. These were targeted software-rendered checks. A hardware playthrough across a live changing frontier remains outside this check.
