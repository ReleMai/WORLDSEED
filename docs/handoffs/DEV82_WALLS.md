# Dev82 settlement walls

## Generation and compatibility

New settlements use plan v14. Stored versions 1–13 retain their original generators. Missing version metadata still means v10. Growth accepts v14 plans. Hydrology, world generation, route generation and the save schema are unchanged.

During planning, `settlement_walls.survey` shapes a closed perimeter around the common using the district profile and extents. It retreats from water, cliffs, flood risk and production reserves. A one-cell verge on both sides leaves room to divert streets. Larger farms first seek a more distant site, then try the previous distance. Clipped livestock pens keep the first step inside the gate clear.

The survey places up to four entrances on actual approaches. City gates have three lanes, smaller gates have two. Each lane has a road cell on either side. Two solid towers flank each opening. `settlement_works` records the perimeter as one public defense parcel with `town_wall` and `town_gate` pieces, including `core:town_tower_stone` or `core:town_tower_wood`. Physicalization, guards, movement, sight and rendering use these same pieces. Towers are solid wall features without separate interiors.

Local street diversions retain route bindings and receive geometry-derived road IDs. Regional road projection avoids v14 solid defenses and fenced or built obstructions. Searches stay within the settlement envelope and its immediate verge. No new random stream or recurring simulation work is required. If a complete legal ring and connected road network cannot both fit, the settlement keeps its open street plan. Some constrained sites have less housing than their founding population.

## Verification

- 33 bounded unit and integration tests passed, including `tests.test_dev82_walls`, the v13 fingerprint, versions 1–13, coastal and cliff approaches, regional route diversion, workshop generation and growth.
- `tools/audit_settlement_layouts.py --version 14` passed all 25 cases. An additional 45-case scale matrix passed geometry and capacity checks. A 24-seed rough coastline exercise verified closed connected rings, aligned passable approaches, tower widths and street clearance.
- A fresh v14 survey on a disposable Greenrest copy produced 626 ramparts, eight towers and four three-lane openings. All 646 defense cells connected, all wall and street cells were dry, and no solid piece intersected a town road. Housing capacity was 559 for 523 residents after compact housing.
- These are targeted development checks. Rebuild test worlds when reviewing generated changes. Existing pinned towns do not change on load.
