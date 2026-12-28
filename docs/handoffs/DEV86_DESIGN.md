# Dev86 • Modular homes and furnishing

## How to play

- Open Build outdoors. Pick an exterior, choose **Design house** and attach bedrooms, workshops, storerooms or living rooms at the open sockets. The main hall and its front approach stay fixed. Review the costs, place the preview on clear surveyed ground and rotate with R. Single cabin skips the room editor.
- Bring materials to the site in batches. The construction order owns deposits until spent. A finished modular home offers **Extend house** through its entrance inspection. Cancelling a pending extension only refunds its deposits. The existing home remains intact.
- Open Build inside your home to furnish it. Select furniture or a workshop, preview its footprint, turn and install. Existing furniture actions handle rearrangement. Walk to a station to unlock its nearby recipes or open furniture storage to use the actual container.

## Contracts

- `systems/home_design.py` derives one continuous floor plan from rotated 3 × 3 tile modules and the original entrance. The hall is implicit at (0, 0). Paid extras are connected integer offsets plus a room type. Every bedroom, storeroom and workshop pays for its supplied fixture. Adjacent rooms share open passages. A protected middle lane leaves space for future openings.
- `systems/homestead_blueprints.py` owns projects, stock and the cell index. `PlaceBlueprintCommand` accepts optional rooms. `ExtendHouseCommand` stages an addition at the existing home. Placement and construction recheck occupancy and the physical footprint. House size has no room-count ceiling. Surveyed suitable land and supply costs constrain it. Indexing and layout construction scale with placed modules. Passage checks use a local room for modular homes.
- `systems/home_furnishings.py` implements `FurnishHomeCommand` with ownership, material, collision, pile and exit checks. The twelve domestic pieces and thirteen workstations use existing piece identities, artwork and storage or workshop bindings. Costs for stations come from the structure registry. Storage contents remain with the same container when the house expands.
- Graphical editors live in `ui/home_designer.py` and `ui/furnish_designer.py`. Previews are observational. Menus return through the navigation stack. The build menu, doorway and roof inspection share the existing command routes.
- Save schema and generation versions are unchanged. Optional `rooms` and `extension` live on the existing homestead record. Missing rooms preserve the original cabin layout and prevent extensions that would replace it. Legacy owners can still furnish their homes. Modular interiors use plan v4 and layout `core:modular_home`. Expanding toward a new origin translates furniture, piles and remembered floor coordinates. Validation checks optional records. No new random domains.

## Verification

`tests/test_dev86_design.py` covers rotated plans and v14 floor alignment, invalid connections, a 140-room footprint, real deposits and cancellation, accessible storage and workstations, expansion conservation, SQLite reload, 800 × 520 simulated input, both inspection routes and furnishing art. Targeted homestead, interior, GPU and UI integration checks passed. The disposable home save passed the save verifier. Native GPU previews used a copied world and a furnished test home. Full release testing remains separate.
