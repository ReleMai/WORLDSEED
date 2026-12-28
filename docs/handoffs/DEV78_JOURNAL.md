# Dev78 · Lore journal and world map

## Player controls

Open **Tab → Map, places & lore journal → Lore journal**. The right-hand tabs cover Journey, Quests, Places, People, Lore, History, Wildlife, Notes and Bookmarks. Use a tab or the left and right arrow keys to change sections. The left page is the index. The right page holds the selected passage. Each side has its own page controls. Esc returns to the previous screen.

Choose **Bookmark** on a passage, then **Bookmarks → Go to page** to revisit its section. **Write note** accepts 480 characters, including the movement letters. Enter saves the draft. Esc discards the draft. Deletion requires a separate confirmation.

Choose **Attach** on a passage or note, select an explored surface cell and choose **Attach here**. An attached passage becomes an independent journal note. **Map** opens the chart on the note, **Move pin** changes the location, and deleting the note removes its marker. Temporary right-click waypoints remain separate.

Use **M**, the HUD map button or the World Console to open the movable, resizable chart. Roads, entrances, building edges, fences, crops and other observed structures appear on the normal layer. **Detailed** adds green trees, diamonds for other resources and animal paw prints. Hover or inspect an animal symbol to see its recorded time. The map does not track an animal after it leaves sight. Surface charts do not disclose unseen cells or fill the interiors of remembered shells.

## Ownership and compatibility

- `worldseed/ui/lore_entries.py` builds a detached reading list on opening, using learned identities, firsthand visits, testimony, recorded history, quest instructions and established knowledge filters. `lore_book.py` lays out the spread, and `lore_journal.py` owns the routes. Journal, editor, deletion, atlas and settlement plans share the retained navigation stack. The terminal backend keeps its existing report and includes saved notes.
- `worldseed/world/atlas.py` and `atlas_features.py` read prepared, admitted terrain and existing exterior memory. No new geographic authority was added. Terrain overlays use a per-view cell index and a cached raster. The renderer in `ui/atlas_ink.py` clips each feature to its own cell. Other people's camp structures update on sight. Player-owned camp markers retain the existing ownership contract.
- `Simulation._discover` records the last outdoor sighting of a recognized animal in the current visible set on uncovered ground. The journal keeps a copied species, surface coordinate and minute for up to 256 animals. Oldest observations leave first, with stable ID tie breaking. Map inspection performs no live creature lookup.
- `LivingWorldState.field_journal` is an optional schema-3 field. Absent fields load empty, with no change to world generation, saved geography or RNG domains. `systems/field_journal.py` handles detached serialization and bounds. `persistence/validation.py` checks types, coordinates, IDs, duplicate bookmarks and limits. The 96-note and 96-bookmark limits require explicit removal to make room. A copied passage may hold up to 4,096 characters. Older source records can expire from their normal histories. An expired bookmark remains removable. Attach a copy to preserve the text.
- The journal and chart use the same floating panel and background refresh paths as the other gameplay windows. A journal reading list remains the snapshot from when it opened. Reopen for newly learned lore. Older saves gain wildlife pins only through subsequent discovery.

## Live target selection

In the hunting cursor, **T** steadies aim and **A** moves the cursor left. The earlier steady prompt used the left movement key, making the action unreachable. In `app.py`, world context checks the selected person or animal again after input. The hunting, melee and shield cursors require the selected animal to remain visible at the chosen cell before dispatch. A successful steady action can follow that animal only while it is still in view and within range.

`ui/combat_range.py` uses the local creature index, prepared terrain, current sight and roof checks. A remembered animal pin never supplies a live target. No additional save fields or simulation rules are involved.

## Validation

- Added journal and atlas tests in `tests/test_dev78_journal.py` and a retained-route check in `tests/test_ui_rc2.py`. The bounded groups cover save defaults and verification, hidden motion, foreign camps, exact remembered structures, resources, paging, text entry, route restoration, pin confirmation and deletion.
- Checked the atlas, prepared settlement view, known testimony, exterior memory, compact discovery, weather and commission regressions in separate bounded processes. A combined Windows pygame process aborted after several display lifecycles. All affected groups passed when run separately.
- Captured the WGL journey, bookmarked lore page, editor, detailed chart and reopened note on a disposable copy of the supplied village. Saved that copy, ran `tools/verify_save.py` and confirmed the stored bookmark and map note after reloading. No user save was edited.
- This is targeted development validation. Packaging and release-wide gates belong to the integrating work unit.
- All 50 tests passed across `test_dev78_targeting`, `test_combat_hunting_phase`, `test_world_context_actions` and `test_phase2_context`. Coverage includes hidden motion while the old cell stays visible, target replacement, removed NPCs, covered cells, steady aim and valid single-shot dispatch.
