# Dev86 settlement interiors

## Player experience

Prepared settlement shells in settlement plan v14 or newer support a larger indoor layout. A typical rectangular house gains 20% on each indoor axis, with a 32,000-unit ceiling. Chamfered and L-shaped houses also recover usable side rooms. Exterior cells, entrances, locks, NPC home and workplace IDs stay fixed. The player can walk into a side room and use its actual furnishings through the existing context menu.

Tables sit near walls with chairs grouped around them. Furniture placement reserves the middle of the room, door approaches, stair landings and walkways. A side room can receive a productive station already assigned to that building. Storage bays use existing shelves and chests. New containers start empty and follow property access rules.

## Implementation and compatibility

- `interior_expansion.py` derives the core, bays, sealed corners and front landing from the prepared footprint and door. `floor_voids(plan)` describes the street corners excluded by collision, placement, sight and presentation. Upper floors follow the same outline.
- `interiors.py`, `ground_floor.py`, `interior_floors.py` and `interior_furnishing.py` apply the layout on preparation. The existing furnishing catalog adds an annex slot set. The original stable room, fixture and storage IDs remain authoritative. Production, housing capacity and RNG namespaces stay unchanged.
- `interior_access.py` proves routes from the entrance through strips between expanded obstacles. The sweep runs during refit and new v5 storage binding, capped at 128 solid obstacles. It avoids repeated corner-graph searches for each room when placing storage.
- Interior plan version 5 uses existing persisted fields. The verifier accepts v5 and checks side room anchors and the 4,096-cell memory limit. No save schema, settlement version or exterior plan migration.
- `interior_refit.py` proposes a detached upgrade only on player entry into an unoccupied, unedited, single-floor v4 settlement property. It rejects player-owned or player-occupied properties, piles, stairs, unknown placements, inaccessible landings and failed fits. It retains all original fixture IDs, art, sizes and container bindings. Previously seen floor patches transfer conservatively within matching rooms. Changed wall and furniture positions must be seen again. Occupied properties may qualify on a later entry. Existing player builds, older layouts, modified rooms, multi-floor saves and unsupported footprints retain their original geometry.

## Verification

- `tests/test_dev86_rooms.py` covers deterministic generation, collision and sight at missing corners, functional bays, grouped seats, upper floors, owner and occupant protection, unchanged inventory, malformed anchors and persistence.
- A disposable copy of an existing outskirt camp expanded from 13,000 × 13,500 to 23,800 × 16,200 units. Four original inventory bindings retained their exact goods. Three new storage pieces started empty. All 15 fixtures and five room centres were reachable. The checkpoint passed `tools/verify_save.py`.
- A bounded projection of 140 saved building footprints covered 232 floors, 72 bays, 4,049 fixtures and 166 ordinary dining tables. Checks included source retention, usable approaches, door landings, wing contents and table seating. This projection exercises building fixtures and domestic additions. The separate checkpoint test covers actual property storage.
- Compilation, 148 targeted tests, the bounded footprint audit and a live OpenGL walkthrough passed. No release soak or exhaustive seed audit.
