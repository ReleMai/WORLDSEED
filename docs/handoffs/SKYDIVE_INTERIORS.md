# Skydive playthrough 1 · Rooms and work surfaces

## What the player can try

- Visit a mill for bulk grain, flour and the millstone. A bakehouse separates kneading, the oven line and flour storage. A butcher uses a cutting surface, hooks and smoke room. The weavery separates spinning, loom work and cloth storage.
- Inns use a shared taproom, kitchen, ale store and upstairs lodging. Tavern visits prefer one clear approach per seat. The guest's visible feet move to the chair edge when seated while the original path endpoint remains clear. This does not add a new seated character animation.
- Barracks have a downstairs mess hearth, office, secure locker, weapon and armour displays. Extra bunks consume spare lodging capacity in pairs without increasing the ledger. Watchhouses separate the patrol desk, records and equipment. Prisons use slate, fieldstone, two cells, a watch desk and an evidence store.
- Right-click a settee or straw pallet to rest for 30 minutes to eight hours. Cancel returns one level. Washing checks reach, storage access and both soap and clean water before consuming them from a basin or backpack. It applies soap care to an eligible wound or eases one point of pain.
- In the market, the service counter, stock and till are distinct objects. The stock room uses the stock container lock, so picking it affects both access paths. It never blocks departure. The till has a separate lock. NPC staff retain their normal door navigation. The market counter service handles consignments and sales.
- Open timber thresholds follow actual jambs. Only secured areas receive lock checks. Furniture uses 22 PixelLab sheets with south, west, north and east frames, trimmed against alpha and fitted by footprint in the GPU and software views.

## Contracts and limits

`trade_interiors.json` describes nine plans. `trade_interiors.placement_scores` is the deterministic Python reference for the Blood town batch adapter. Placement first checks fit on a half-metre grid, respects entry routes and stairs, and validates useful approaches before accepting a candidate. Source furniture takes precedence. Small, occupied or irregular rooms can omit optional furniture. Only preparation creates objects. Inspection does not prepare missing plans.

The existing furnishing version advances to 3 for prepared NPC workplaces. Existing layouts, room identities, property owners and bound inventories stay in place. Saved markets and prisons can adopt missing secured storage if the footprint permits. Fresh interiors show the full new geometry. The normal property storage binding preserves inventory identity. Household effects exclude the cashbox, consignment and evidence containers. A newly created market stock fixture triggers the first stock transfer. No schema, geography, settlement capacity or RNG domain change.

`workroom_doors` owns player passage checks. `trade_art` and `room_thresholds` only draw. The two renderers read the same placement and facing. `washbasin.wash` runs from the furniture command. Rest uses the existing time advance and effects. Fixture supplies do not refill when the room is revisited.

## Checks

- 275 passing tests in three bounded groups. Coverage included furnishing and floor generation, household and trade storage, interior activity and navigation, workshops, taverns, illumination, sight, UI, GPU projection and sprite rendering.
- Six cases in `tests/test_trade_interiors.py` check deterministic layout, save round trips, access, overlap, light at room centres, trade fixtures, four active frames per sheet, locked storage, guest positioning, consumable accounting and cancellation.
- On one CPU running Python 3.14, seven warmed repetitions of the public furnishings test's 7 × 5 shell for all nine functions, including materializing containers, took 72.05 ms median per nine-building batch. Individual medians ranged from 2.95 ms for a butcher to 19.68 ms for a two-floor inn. This measures isolated Python preparation. It does not measure live frame times or the Blood speedup.
- Manual follow-up should include a saved furnished market with crowded approaches, fully staffed tavern evenings, and a visual inspection of the largest irregular shells. No interactive client tour or exhaustive seed sweep was performed for this component.
