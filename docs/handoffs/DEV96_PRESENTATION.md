# Dev96 · Town frontages, uniforms and field atlas

## What changed

The twelve frontier sites use the normal modular facade renderer. The sites share its eaves, timber framing, masonry, shop signs and door anchors. Three shelters use canvas seams with animated flaps. The horizontal and vertical palisades, each corner, gate, cage, fire, midden, sleeping tent and bounty board draw from their physical piece IDs. `tools/render_frontier_assets.py` refreshes the twelve catalog previews, their normalized door rectangles and twenty character previews. Live actors use the same posed rig as townspeople.

`presentation.uniforms.outfit` reads clothes and the livery on the worn coat. `presentation.portraits.npc_portrait(sim, npc)` adds role tailoring to the existing saved facial identity. NPC portrait consumers should use it. Rig, equipment plate, portrait and atlas contacts share the same source.

`presentation.road_edges` builds eight neighbor and four material-transition bits from admitted public paving, remembered paving and observed thresholds. A visible or remembered facade's painted primary entrance also joins the edge of an existing adjacent path when the camera cannot see the door tile. This reads no lock or door state. Secondary doors still need their own sight records. Both clients use the same bounded caches of edge masks and paving. The blend exposes the underlying ground at worn margins and joins. It creates no new roads. Service paths and approach cells are owned by the physical plan. The existing continuous biome shading remains in force.

## Atlas

The parchment toolbar and side index retain terrain, relief, weather, claims, travel, pins and zoom. Influence tints admitted survey cells in faction livery. The legend and selected-cell description read route and monument control in `state.territory_control`. Known claims or a visited settlement can supply colors if there is no control record. The political survey uses the existing region scale. It does not estimate a finer border from distance.

`world.atlas_frontier` admits a camp after a location report, membership or exploration of the camp anchor. Search rings use the reported point and radius from `systems.bounty_board.circles` while the warrant is open. The view never requests a target's current coordinates. The Places filter also hides the rings. The atlas stores only transient view data. No new save fields, generation inputs or random domains were added by these presentation changes.

## Checks

- 209 targeted tests passed in four bounded processes covering visual alignment, exterior memory, GPU snapshots, uniforms, character models, portraits, terrain, HUD and atlas. A combined Windows process had exited with code -1 during a GPU fixture. The same modules finished in separate runs.
- Added regression coverage in `test_frontier_visuals`, `test_frontier_lanes` and `test_dev72_atlas`. The asset audit covered 69 facades and 2,484 geometry cases. Preview exports use the generic smooth scaler to prevent platform-specific rounding differences.
- Captured an actual WGL frame on a GeForce RTX 4060 Ti for the camp, town sites, title, parchment atlas, warrant radius and influence filter. Staged the camera and a warrant on a disposable campaign copy. Verified software road pixels against GPU source pixels. This was targeted development validation. Full release and multi-platform checks remain separate.
