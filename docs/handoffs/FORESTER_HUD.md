# Forester HUD and quick equipment

## Field controls

The GPU and software windows share the PixelLab frame, player portrait, four numbered meters, time and location. Hover for the meter names and controls. The two tabs switch between recent events and combat. The lower strip opens the existing menus, including Enter for actions and Tab for the World Console. Icon-only stances select normal, sneak or aggressive. On narrow windows the menu captions give way to tooltips. Target selection uses Confirm and Cancel.

- Press 1–8 or click a slot to equip a carried tool or weapon. Select it again to lower it. The existing hand commands cost one game minute and enforce offhand restrictions.
- Right-click a slot to pin an item or choose Automatic. Esc cancels. Pinning takes no game time. A gold diamond marks a pin. Missing gear stays crossed out until it returns or the player changes the assignment.
- Automatic slots list the other carried implements in stable item ID order. Right-click to select from the whole pack when more than eight are available.

## Fieldbook screens and hotbar

The 24 views share the existing gameplay commands, `NavigationStack` and data sources. The intro uses the game's own landscape and scenario choices. The atlas shows actual discovery and the market uses the current town and carried stock. Clicking the opposite pane switches between buying and selling, focuses the chosen stack and leaves quantity selection to the usual route.

| Where | Views | Main presentation modules in `worldseed/ui` |
| --- | --- | --- |
| Field and navigation | HUD, Action Hub, World Console, Options, quick equipment | `forester_hud`, `field_controls`, `fieldbook_routes` |
| Character | Pack, worn gear, health, attributes, skills | `item_browser`, `leatherwork`, `character_sheet`, `attribute_sheet`, `skill_pages` |
| Work and records | Crafting, construction, journal, map | `crafting_browser`, `build_draw`, `skill_binding`, `atlas_sidebar` |
| Interactions | Field dressing, combat, dialogue, trade, storage | `combat_result`, `encounter_panel`, `chat_window`, `town_windows`, `pygame_terminal` |
| Start | Home, load, new world, appearance, training | `title_art`, `title_theme`, `scenario_art` |

In Options, choose **Right edge** or **Above menus**. The arrow toggles visibility while the field is active or a window leaves it exposed. Number keys 1–8 still work in the field. A right-click opens the slot picker, where players can change the destination before choosing an item. The HUD reads two optional local preferences from `display.json` through `startup_options`. They default to `hotbar="Right edge"` and `hotbar_visible=true`. Existing worlds and bindings require no migration.

The renderer clips moving hit targets to visible pixels. A 180 ms transition uses presentation time and respects Reduced motion. A hidden bar skips the inventory lookup. `live_panels` refreshes the backdrop through a drawing callback without stepping or saving the world. Small windows prioritize the active panel and menu buttons when every HUD element cannot fit. Options also exposes visibility when the arrow is covered.

### Fieldbook validation

Compilation and 584 distinct targeted tests passed in bounded groups. Three optional EGL cases skipped on Windows. The new regression cases in `test_ui_rc2` cover both orientations, five viewport sizes, clipping, persistence, paused windows and simulation invariance. `test_dev74_inventory` covers market pane selection and cancellation. `test_dev90_workshop` now equips the starter knife through a quick slot before the first carpenter and fisherman recipes. The style checks cover the new clipped button corners.

The wider checks identified two presentation regressions in the first publication. Floating panels again have a highlighted active outline and use the standard title font for NPC identities. The original homestead and conversation assertions pass unchanged. Extended renderer tests also caught an uninitialized idle timer flag and a missing JPEG decoder during repeated SDL initialization. Waiting between hotbar frames now uses the same flag as redrawing. If the JPEG decoder is unavailable, the atlas retains the discovered terrain colors and skips further loads of the unavailable texture for that atlas. `test_dev72_atlas` covers the fallback.

The native OpenGL checks used disposable worlds and preferences. All eleven HUD buttons opened and closed their menus at 960 × 540 and 1280 × 720. The checks switched layouts, hid and revealed the bar beside Options, used a hidden shortcut, changed a pin, returned from the pack to field dressing and verified the meat drop. All 24 views were captured using game renderers, including staged save entries and local encounter fixtures. A combined test process crashed in terrain setup and an initial navigation run hit an iterator error. Both groups passed in smaller runs. Full release hardening and extended campaign play remain separate.

## Implementation

`ui/layout.py` defines the shared viewport. `ui/forester_hud.py` and `ui/field_controls.py` draw the frame and register hit targets for both field and interior views. The artwork comes from the approved PixelLab study. The scaled piece cache is capped at 128 entries. The bar scans only carried stock. No new world queries, clock changes from hovering, or RNG namespaces are required.

`ui/router.py`, `app.py` and `ui/quick_equipment.py` route clicks and shortcuts through existing commands and the menu stack. `BindQuickSlotCommand` updates only the bindings. `systems/quick_equipment.py` resolves shortcuts without creating stock. The optional `player_quick_slots` field maps up to eight number strings to unique item IDs. Old saves start with automatic slots. The existing readied weapon and held tool fields still own hand state. No save schema or geography version change.

Combat, harvesting, mining, tilling, crafting, processing, salvage, fishing with a hand implement, locks and forced entry now check the equipped item. Bare hands still work for eligible actions. Ammunition, bait, line and stationary fishing gear retain their supply rules. Lines and lures stay out of quick slots. Equip the rod and carry its line. NPC profession logic is unchanged.

## Verification and limits

The targeted Windows runs covered both renderers, indoor and outdoor controls, narrow layouts, menu navigation, equipment restrictions, combat, field work, storage and save compatibility. See `tests/test_ui_rc2.py` and `tests/test_quick_equipment.py` for the new contracts. A native OpenGL scene exercised real mouse switches from a pick to an axe. A disposable save with a pinned axe passed the save verifier. The storage regression now checks that dismantling removes exactly the selected chest while leaving nearby caches intact.

Follow-up checks cover fishing method selection, queue and project resumption, salvage protection and worker speed with packed versus equipped tools. The GPU input test checks that Enter, Tab and quick slot intents reach the UI without issuing a second simulation command. The expanded local runs passed 944 distinct tests. One optional EGL raster check was unavailable on Windows. Full campaign testing, packaging and release hardening remain for the release gate.


## Menu toggles, field dressing and pickup sound

The live renderer retains the current frame’s eleven menu hit areas and eight equipment slots. Clicking the active menu closes it without queuing a second open or sending the click into the world. Window sizing leaves the menu row visible. The Fieldbook layout separates the hotbar from the menu buttons.

Press I or use Pack from field dressing, a carcass review or a conscious combat turn. The pack remains a child of the current route. Esc, I or the Inventory button closes it. Uncovered quick slots are also clickable during those prompts. Number keys still select rows in numbered menus. The parent rechecks the target and available actions after the existing equipment command. It never retries butchering automatically. The selection and processing code share `ProcessingSystem.dressing_quality`, including the existing feather and bone-tool perks.

Ordinary hand gathering and pure inventory gains no longer trigger the generic gathering and pack sounds. This also quiets other additions such as receiving loot. Removing or exchanging items retains the pack cue. Chopping, mining and level changes still have distinct cues. The sound observer compares carried counts only at a turn boundary. The menu stores a fixed number of screen rectangles and introduces no saved fields, RNG changes, world generation or new clock rules.

Verification covered 324 distinct targeted checks, including field dressing, combat results, modal input, narrow layouts, crafting, indoor controls, native rendering and local sound. A Windows OpenGL run at 1280 × 720 clicked all eleven menu buttons open and closed, then a separate run used the pack from a blocked deer butchering prompt and confirmed the meat yield. A combined run exceeded its deadline and a commission test encountered a transient Python 3.14 iterator error in settlement setup. The split groups and the isolated commission suite passed unchanged. Full release testing remains separate.
