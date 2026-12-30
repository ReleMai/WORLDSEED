# Forester HUD and quick equipment

## Field controls

The GPU and software windows share the PixelLab frame, player portrait, four numbered meters, time and location. Hover for the meter names and controls. The two tabs switch between recent events and combat. The lower strip opens the existing menus, including Enter for actions and Tab for the World Console. Icon-only stances select normal, sneak or aggressive. On narrow windows the menu captions give way to tooltips. Target selection uses Confirm and Cancel.

- Press 1–8 or click a slot to equip a carried tool or weapon. Select it again to lower it. The existing hand commands cost one game minute and enforce offhand restrictions.
- Right-click a slot to pin an item or choose Automatic. Esc cancels. Pinning takes no game time. A gold diamond marks a pin. Missing gear stays crossed out until it returns or the player changes the assignment.
- Automatic slots list the other carried implements in stable item ID order. Right-click to select from the whole pack when more than eight are available.

## Implementation

`ui/layout.py` defines the shared viewport. `ui/forester_hud.py` and `ui/field_controls.py` draw the frame and register hit targets for both field and interior views. The artwork comes from the approved PixelLab study. The scaled piece cache is capped at 128 entries. The bar scans only carried stock. No new world queries, clock changes from hovering, or RNG namespaces are required.

`ui/router.py`, `app.py` and `ui/quick_equipment.py` route clicks and shortcuts through existing commands and the menu stack. `BindQuickSlotCommand` updates only the bindings. `systems/quick_equipment.py` resolves shortcuts without creating stock. The optional `player_quick_slots` field maps up to eight number strings to unique item IDs. Old saves start with automatic slots. The existing readied weapon and held tool fields still own hand state. No save schema or geography version change.

Combat, harvesting, mining, tilling, crafting, processing, salvage, fishing with a hand implement, locks and forced entry now check the equipped item. Bare hands still work for eligible actions. Ammunition, bait, line and stationary fishing gear retain their supply rules. Lines and lures stay out of quick slots. Equip the rod and carry its line. NPC profession logic is unchanged.

## Verification and limits

The targeted Windows runs covered both renderers, indoor and outdoor controls, narrow layouts, menu navigation, equipment restrictions, combat, field work, storage and save compatibility. See `tests/test_ui_rc2.py` and `tests/test_quick_equipment.py` for the new contracts. A native OpenGL scene exercised real mouse switches from a pick to an axe. A disposable save with a pinned axe passed the save verifier. The storage regression now checks that dismantling removes exactly the selected chest while leaving nearby caches intact.

Follow-up checks cover fishing method selection, queue and project resumption, salvage protection and worker speed with packed versus equipped tools. The GPU input test checks that Enter, Tab and quick slot intents reach the UI without issuing a second simulation command. The expanded local runs passed 944 distinct tests. One optional EGL raster check was unavailable on Windows. Full campaign testing, packaging and release hardening remain for the release gate.


## Menu toggles, field dressing and pickup sound

The live renderer retains the current frame’s eleven menu hit areas and eight equipment slots. Clicking the active menu closes it without queuing a second open or sending the click into the world. Window sizing leaves the menu row visible. The proposed detached hotbar and visual menu redesign are still in the external Fieldbook preview.

Press I or use Pack from field dressing, a carcass review or a conscious combat turn. The pack remains a child of the current route. Esc, I or the Inventory button closes it. Uncovered quick slots are also clickable during those prompts. Number keys still select rows in numbered menus. The parent rechecks the target and available actions after the existing equipment command. It never retries butchering automatically. The selection and processing code share `ProcessingSystem.dressing_quality`, including the existing feather and bone-tool perks.

Ordinary hand gathering and pure inventory gains no longer trigger the generic gathering and pack sounds. This also quiets other additions such as receiving loot. Removing or exchanging items retains the pack cue. Chopping, mining and level changes still have distinct cues. The sound observer compares carried counts only at a turn boundary. The menu stores a fixed number of screen rectangles and introduces no saved fields, RNG changes, world generation or new clock rules.

Verification covered 324 distinct targeted checks, including field dressing, combat results, modal input, narrow layouts, crafting, indoor controls, native rendering and local sound. A Windows OpenGL run at 1280 × 720 clicked all eleven menu buttons open and closed, then a separate run used the pack from a blocked deer butchering prompt and confirmed the meat yield. A combined run exceeded its deadline and a commission test encountered a transient Python 3.14 iterator error in settlement setup. The split groups and the isolated commission suite passed unchanged. Full release testing remains separate.
