# Dev72 · Household budgets, weather and the world map

Run `python run_worldseed_gpu.py`. Open **M** for the map. The new **Ground** reading shows outdoor conditions. **Wet** or **Soaked** on the HUD refers to your character. Hover for drying advice. Rest & Recovery shows cover, warmth and chill. A roof, a dry interior or a working fire can help. Watch for an exposed hearth going cold in driving rain.

## Village observations

[Full comparison by settlement, household and worker](../evidence/dev72/villages.json)

| Generated start | Town | Days with a household food shortage, Dev71 → Dev72 | What happened |
| --- | --- | ---: | --- |
| forest-village | Greenmarch | 19 → 2 | The healer and cook shared 73 copper at the start. They ended with 52 instead of 2. They ate 43 and 48 times, up from 21 and 25. |
| mill-road | Mistbrook | 9 → 1 | The healer ate 42 times, up from 32. The guard and healer ended with 1 copper. There was a cabbage at home and one in transit. |
| rainford | Froststead | 30 → 6 | The healer made 27 batches. A separate lumberjack and priest family finished with 3 copper, below the 4-copper staple. Both were at 100 hunger. |

Three copies of matching Village starts with empty player packs ran on both Dev71 (`2d1a860`) and the Dev72 work in progress. An automated observer stayed in the settlement to keep local residents physically active. Each town had four named workers in two households. No tasks, goods or payments were scripted. The game ran 30 days per village, with four save/reload boundaries per run. This is an active-village test. It does not cover leaving the region, spending at the market as a player, or long-term equilibrium.

- Across 90 village-days, days with a shortage fell from **58 to 9**. A day counts once if any household reported a shortage at midnight. The first midnight follows 16 hours of observation. Market food was unavailable at 9 of the old morning samples and 0 of the new ones. Supplies can still run out between samples.
- Meals rose from **306 to 545**. Resident-days with no meal fell from **163 to 14** out of 360. These windows run from 08:00 to 08:00. Deliveries alone never count as meals.
- Named residents felled 42 trees, harvested 11 times, irrigated 27 times, deposited goods 141 times, completed 323 household deliveries and made 134 sales. Sale proceeds totaled 4,726 copper. The 87 workshop batches had 2,002 copper of combined quoted spread and no negative spread at completion. Spread measures the local bid for outputs less replacement cost of materials. It excludes wages and unsold stock risk. Receipts can include older goods. Never add quoted spread to receipts.
- Greenmarch's cook completed 5 grain, 7 bean and 2 root orders through day 17. Sales brought in 541 copper. An hourly replay of days 25–30 found kitchen service every day, deliveries and no new oven batches despite wheat and timber at the market. Those shifts earn wages. The next investigation should log the rejected orders, stock targets and daily labor choices. The replay matched all six daily records and events for Greenmarch and Froststead.
- Three additional days per town tested the month boundary separately. All three healers and the cook ate each day. Froststead's lumberjack ate once daily but still reached 100 hunger each morning. Timber was plentiful, and logging was assigned on just one of the last six observed afternoons of the month. Check alternate paid work when a trade loses demand. Recheck a return from distant simulation before extending these results to inactive towns.

### Reproduce

Create a fresh outdoor village save for each seed above. Use an unmodified copy of the same start on both builds and the same observer script. For each run, give the first segment the opening database and subsequent segments the previous output's `village.db`. Each output folder must be new.

```text
python -u tools/run_ci_check.py --name village-1 --timeout 180 -- python -u tools/audit_village_life.py start.db --days 6 --output logs/segment1
python -u tools/run_ci_check.py --name village-2 --timeout 180 -- python -u tools/audit_village_life.py logs/segment1/village.db --days 6 --output logs/segment2
```

Continue through segment 5 and run `python tools/verify_save.py logs/segment5/village.db`. Each segment covers six 24-hour days. The observer runs six free-motion updates per game minute, collects transfers hourly and checks the saved database. All 24 joins matched. Cash reconciled after civic payments, rent and taxes. The trials included the movement fixes, so the comparison combines changes. The final solo-worker budget fix has separate test coverage. The villages all had two-person households.

### How jobs work

The population binder repairs a cook's invalid barrel assignment using existing workplaces. A real station, materials and a paying buyer gate new kitchen orders. The process registry's `named_only` flag excludes these batches from aggregate production. Healers and cooks can pool existing household purses for inputs, reserving a meal per person when food is available. Purchases recheck affordability on arrival. A completed clinic or kitchen shift can earn a treasury-funded wage in the absence of an order. Active wages respond to staple price and hours. When supplies fall below four days, existing agricultural capacity can draw on available general labor. No new land or crops are created.

The water planner rejects standing cells blocked by trees. Local movement uses reachable destinations within its existing search window and finishes interrupted last steps. A two-day replay from the old stalled Froststead save recorded meals for all four residents each day.

## Weather and exposure

| A damped campfire in rain | Morning fog and firelight |
| --- | --- |
| ![Rain on the river](../evidence/dev72/rain.png) | ![Fog at dawn](../evidence/dev72/fog.png) |

These native GPU samples use a disposable riverside save with a test campfire at sampled minutes 67,275 and 72,315. The clock was set for each shot. [The exposure screen](../evidence/dev72/exposure.png) comes from actual movement and a two-hour wait in changing weather on a copy. The player went from dry to 12% wet, saved and reloaded at 12%.

- The v8 weather sampler uses the existing precipitation and climate. Two-hour slots track seasonal and daily temperature, snow phase, humidity, wind, morning fog and moisture retained from the current and previous four slots. Ground wetness is a regional estimate. There is no saved puddle grid or accumulating snowpack.
- Player wetness updates on ten-minute boundaries. Wet clothing reduces insulation and wind increases chill. Hourly thermal stress affects exposure and severity during actual airborne disease outbreaks. Rain alone cannot create an infection.
- Roofs shelter fires. Rain consumes exposed fire fuel and intensity. Wet surfaces suppress spread and wind biases its direction. Built cooking stations can lose their usable flame and recover when conditions improve. Art, light, warmth and cooking follow that state.
- Wet highlights, splash rings, falling snow, wind-driven foliage and layered fog use the detached scene and the existing precipitation mask. A shared sky tint covers remembered ground. Local animation follows the sight mask. Wall time drives only visual motion. Software art uses `weather-art:mist` and `weather-art:snow`. No new simulation random stream.
- `Vitals.wetness` is a validated 0–100 integer, defaulting to dry in older saves. Save schema and geography versions are unchanged.

## World map

| Terrain with weather | Topographic survey |
| --- | --- |
| ![Regional weather on terrain](../evidence/dev72/weather.png) | ![Relative elevation and contours](../evidence/dev72/topo.png) |

The river comparison uses expanded discovery on a disposable copy to show a larger landscape. [Mistbrook in ordinary play](../evidence/dev72/mistbrook.png) shows the discovery boundary.

Drag or use arrows to pan, use the wheel over the map to zoom at the pointer, or use Page Up and Page Down. **Home** centers the player. Click a known location to inspect, right-click to pin, then use **Find pin** for distance and direction. Pins last for the session. Scroll the known places list to page it. Select a discovered town to open its settlement plan.

The atlas reads discovered tiles and prepared elevation only. Contours use relative survey units above or below sea level. Weather reads at most 81 regional observations per view with the player prioritized. Conditions at other points represent their sampled block. Hover does not generate terrain or advance time.

## Checks and handoff

Targeted development validation passed. Checks included 123 economy, movement and job tests, 148 rendering tests, 19 map and transition tests, survival, fire, illness, persistence, HUD, navigation and native-window checks. Some groups overlap. Large UI suites were split to keep each run bounded. The camera regression now tests which cell a real center click selects at each zoom because the continuous camera includes off-screen overscan. Windows used native standalone OpenGL for raster tests in place of EGL and CPU affinity for simulation runs.

Compilation, content and visual audits, GPU launcher self-check, all three trial save verifiers, a separate wet save round trip and a one-seed, one-year aggregate smoke run passed. Full release validation and packaged Windows builds were outside this development pass.
