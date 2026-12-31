# Public furnishings and pier art

## Scope

Five PixelLab sheets supply 20 fitted sprites. The bench, high-backed chair, padded chair, stool, small table, pantry cupboard, ironbound coffer, canopy bed, linen cot, washbasin and lamp stand keep their existing identities and collision sizes. Procedural furnishings share richer joinery, brass hardware, upholstery seams, linens, glazed kitchenware and table settings.

The nine new fixtures use stable room slots during ordinary floor preparation.

| Location | Fittings | Behavior |
| --- | --- | --- |
| Tavern common room | Brass-tapped counter, feast table, dice table | The keeper prefers a reachable counter and can still serve from a small table. Visitors can use existing table approaches. A separate jug table and bench can fit in larger taprooms. |
| Tavern stores | Keg cradle | Uses the inn barrel profile for real provisions and drinks. |
| Shipyard and fishery | Buoy and net rack | Uses existing supply storage. |
| Shipyard | Rope winch | Solid fitting with a clear standing apron. |
| Barn animal stall | Hay manger | Uses grain storage. |
| Shrine sanctuary | Votive altar | Uses tabletop storage for offerings. |
| Prison and stockade | Straw pallet in each cell | Solid cot without adding housing or rentable beds. |

The counter and feast table also use tabletop storage. The six storage bindings all use the existing property inventory, access and provisioning rules. A pictured meal, candle or tool is part of the illustration. It cannot grant loot, light, labor or crafting capacity on its own.

Generated dock walks now use full timber decking, edge beams and mooring pins at exposed corners. Player piers have refreshed planking, cargo storage, a winched lift net and a drying rack. Deck art reads the existing road connectivity mask without surveying more terrain. Walkability and the underlying pier plan remain unchanged.

## Implementation and compatibility

- `worldseed/data/{settlement_pieces,interior_furnishing,furniture_storage}.json` and `systems/interior_furnishing.py` define physical footprints and named positions. Existing circulation, stairs, doors, collision and occupancy checks apply. Crowded interiors can omit optional pieces. The floor budget remains 24 additions.
- `systems/inn_staff.py` uses the existing fixture target and navigation rules. No public API, random namespace, geography, save schema or simulation cadence changed.
- Existing prepared floors retain their saved furniture, coordinates, locks and inventory. Their shared sprites update immediately. The nine extra fixture types appear on newly furnished floors. Existing saves receive no forced room rearrangement.
- `assets/visuals.json`, `presentation/furniture_art.py`, `presentation/visuals.py` and `presentation/road_edges.py` supply the existing software and GPU paths. The shared cutout cache holds up to 96 entries. The dock edge cache holds 16 cardinal masks.
- The five original 184 px sheets live under `tools/art/furniture/`. Run `python tools/export_furnishings.py` and then `python tools/draw_pier_art.py` to rebuild the packaged assets locally. No new generation credits are needed.

## Verification

The targeted 176-test run covered furnishings, room slots, art, software interiors, GPU art sources, storage, settlement presentation, door traffic, homes, taverns, frontier sites, harbors, player piers, workshop labor and village livelihoods. The four checks in `tests/test_public_furnishings.py` passed again after adding inventory reload coverage.

Seven temporary SQLite saves containing furnished inns, fisheries, shipyards, barns, shrines, prisons and stockades passed state validation, database verification, close and reopen equality, and `tools/verify_save.py`. Six headless software captures checked prepared plans at 1600 by 900. A real-time GPU walkthrough of crowded rooms and the full release suite remain separate checks.
