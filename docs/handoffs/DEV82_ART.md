# Dev82 caravan art and stop placement

## What changed

Covered wagons show a draped hoop canopy, company pennant, loaded or empty bays, iron tires, rotating spokes, cargo, brass lanterns and rope. Draft oxen use articulated legs, fitted yokes, traces, halters and bells. Captains wear a plumed hat, gilt mantle and ledger. Escort and porter details carry the same company colors.

The captain can step to a clear shoulder when loading, unloading or held up. The placement checks current sight, prepared terrain, buildings, resources and nearby characters. At a bend the draft team faces its shafts and the speaker avoids standing behind the canopy. Without a safe shoulder, the existing road footprint remains available.

## Ownership and contracts

- `systems.caravan_routes.stop_formation` derives short-lived standing locations from an admitted shipment. `systems.caravan_trade.CaravanView` carries `stopped`, optional `leader_spot`, and `crew_spots` keyed by trail slot. Both targeting and reach use this same projection. The economic shipment remains on its original route.
- `presentation.caravan_art`, `draft_ox`, `wagon_art` and `merchant_art` serve the existing shared gameplay renderers. `leader_portrait(pg, view, size)` uses the shared transparent conversation bust and the captain's named identity. A captain keeps the same face and colors across different shipment IDs. Captains sharing an identical full name share their visual identity.
- No new save fields, world generation or simulation randomness. Variants use the existing `caravan-livery` namespace and pinned portrait catalog v2. Caches are bounded to 72 painted cart bodies, 64 scaled miniatures and 128 merchant descriptors, in addition to existing crew and pose bounds. Rotation reuses the painted body.
- Standing characters share the shipment's inventory and protection model. This pass adds no independent recruits, combatants or extra goods.

## Validation

Five tests in `tests.test_dev82_art` cover visible shoulder placement and interaction, obstructed stops, diagonal foot contacts, captain identity and loaded versus empty sprites in all eight directions. The bounded 109-test selection included dialogue, existing transport, targeting, movement, portraits, scene capture and context actions.

OpenGL spot checks used copies of the Riverbrook village and Ironmarch capital saves with staged observer positions, copper and clock samples. The conversation displayed the matching captain portrait. Purchases removed one bark for 14 copper and one hide for 56 copper from the actual shipments. Checked the resulting street scenes and the eight-direction art sheet. These checks sampled market stops and do not replay every route or replace release validation.
