# Dev88 field kit and injury illustrations

## Player-facing changes

Inventory and Gear now use a stitched leather satchel and matching dark green equipment roll. Their surfaces own the handles, tabs, close button, resize grips, brass fittings and pockets. The journal also drops the rectangular host frame. Existing drag, resize, keyboard, pointer, Back, Esc and command routes remain in place. Gear shows all eighteen fittings, pressed impressions on empty pockets, a live equipped figure and a comparison with carried alternatives. Compact windows use a single line per fitting and show the complete fitting in the comparison area.

Health shows local bruising, broken skin, bleeding, scars, treatment wraps, bone and organ damage from existing records. The selected injury gets a detail view. Gear uses the same wounded figure beneath clothing. A body region determines the illustrated location within a limb. The game does not record exact impact coordinates.

## Ownership and reproduction

- `ui/leatherwork.py`, the shell hook in `pygame_terminal.py`, `item_browser.py`, `gear_browser.py` and `character_sheet.py` own presentation. The inventory, equipment, readied weapon and wound records remain authoritative. No changes to persistence, geography, time, RNG, combat or command validation.
- `ui/body_chart.py`, `health_chart.py` and `presentation/injury_marks.py` share the treatment-aware wound layers. `presentation/equipment_plate.py` and `character_attire.py` attach the new held items.
- `python tools/draw_field_gear.py` validates the original drawings. Pass `--write` only to regenerate the 147 native 64px RGBA equipment, apparel, jewelry, tool, weapon and ammunition sprites and update their source manifest. The drawing routines under `tools/field_gear` use stable item IDs to choose grain and trim. Related variants share construction with distinct materials and detailing. Item IDs and sprite tags are unchanged. Check with `python tools/import_generated_item_icons.py --verify --require-complete`.
- Each terminal keeps one independent fitted image keyed by viewport, appearance, equipment, weapon and wound state. Unchanged Gear redraws skip the 540 × 1080 illustration and resampling. Leather backgrounds are bounded to two variants, and slot impressions have a bounded cache. No world scans or simulation mutations.

## Validation and incident notes

Windows recorded a native access violation in python313.dll, with no Python traceback, after Gear was opened. A later session opened Gear cleanly. The copied save had progressed since the incident. Replays restored the reported head condition of 83, crush severity 59 and age four hours, with nothing equipped. The original fault did not reproduce in 75 baseline OpenGL refreshes. After the changes, two hidden native GPU replays with Python's debug allocator passed 450 and 350 refreshes, alternating Gear directly and from the pack. Additional checks covered a populated outfit, synthetic injuries, pack switching and 800 × 520 software rendering. These results support reduced allocation pressure and successful stress tests. They do not establish a cause for the original fault. Capture a native dump if it recurs.

Bounded focused checks passed 91 tests across `test_dev88_gear`, inventory browser, item widgets, Dev74 inventory, Dev79 gear, Dev83 character, Dev85 illustration, Dev87 rendering and item catalog suites. The new tests cover observational windows, all slot targets, retained controls, live plate invalidation, injury layers and authored sprite reproduction. Catalog verification passed for all 667 items. These are targeted checks only. No live save changes were required.
