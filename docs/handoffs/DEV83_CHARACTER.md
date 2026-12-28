# Dev83 • Equipment, Health and Pack

## Player paths

Gear and Health have separate HUD controls. Inventory opens a pageable Pack grid, including empty cells. Its Gear tab and the Gear control use the same fitted avatar and 18 slots. Choose a slot, cycle compatible carried items, then equip, ready, remove or lower one. The pack retains its selection on return. Crafting remains under Actions and the existing C shortcut.

Health opens on the external body chart. Internal shows the skeleton and highlights fractures and organ injuries. Both views show the same twelve regional condition scores. Hover the drawing or a label to see its health. Select a region for inline wounds and treatment supplies. Cycle multiple injuries with the arrows or wheel. Escape closes the detail before the window. Nutrition, illness, meal history and the full record remain available. Terminal users retain the existing text routes.

Secondary clicks over a live world context popup repick the covered viewport through the normal world dispatcher after a redraw. Primary clicks still activate the popup. Other windows retain their own context rules.

## Ownership and compatibility

- `systems/gear_slots.py` matches items to compatible sides. `EquipCommand(actor,item_id,slot='')` accepts a preferred slot or chooses the first free matching side. Existing hands and legs pairs occupy two display cells but are still one physical item. Replacements return each displaced unit exactly once. Main hand uses the existing ready-weapon state.
- The original save dictionaries carry new keys. No schema or geography change. Validation rejects a pair occupying the same cells as individual pieces, and duplicate worn artifact references. Existing aggregate armor keeps its original coverage. New single-piece protection and wear follow the specific limb.
- Nine new items and matching recipes have individual inventory icons and posed overlays. Jewelry is ornamental. The dressed avatar reuses live character art. The medical view is a simplified front-facing diagram using the player's coloring and clinical records.
- `ui/character_sheet.py`, `gear_browser.py`, `health_chart.py` and `body_chart.py` read the existing player state. Only explicit choices issue commands. Care rechecks wound identity before use. Work is bounded by the player pack, slots and capped wound list. No new persistent collections, generation, RNG domains or simulation cadence.

## Verification

Bounded checks covered `test_dev83_character`, `test_dev74_trauma`, `test_dev79_gear`, `test_dev74_inventory`, `test_gpu_control_art`, `test_gpu_hud`, `test_item_asset_catalog`, `test_ui_rc2.FieldInterfaceTests`, `test_dev78_windows`, `test_dev53_interior_ui` and `test_dev21_mouse_ui`. Tests exercise small-window mouse routing, observational browsing, side-specific mitigation, pair conservation, stale wound selection, save round trips, recipe catalog assets, HUD dispatch and context repicking.

A disposable copy of an existing save passed `tools/verify_save.py`. Native OpenGL captures at 1600 × 1000 used sample equipment and a staged arm injury to exercise both views, the Pack and the Gear tab. These are development checks. Full release and long-running campaign validation remain separate.


## Equipment catalog correction

The Dev83 source sheet in `worldseed/assets/source_items/dev64/dev83_equipment.png` retains nine 128 × 128 Pygame drawings from commit `16a65ea995ab6c3cef354cf51a3ded02992f05a2` with 8 pixels of transparent padding per side. Its manifest records the source method, original file hashes, exact crop rectangles and published PNG and pixel hashes. The importer produces the standard 64 × 64 inventory canvases. The separate HUD control stays 128 × 128.

Rebuilt the runtime atlas, index, readable catalog and labeled preview with `tools/build_sprite_atlases.py --items-only`. All 52 tests in the Fast Gate diagnostics and assets group passed. `tools/import_generated_item_icons.py --verify --require-complete` reproduced all 667 unique icons from 24 sources. The nine original image hashes and decoded pixels also matched the pinned commit.
