# Field art, equipment and release HUD

Use RUN_WORLDSEED.bat for the existing release interface with the portrait and four colored meters. It prefers the GPU entry point and retains a software fallback. The PixelLab UI study is external to the game.

## Art and motion

- PixelLab used the previous item sprites as references for 175 native transparent 64 × 64 icons. The Dev64 manifest identifies the source cells in pixellab_field_kit.png. Verify with tools/import_generated_item_icons.py. Previous equipment dimension reports describe the pre-refresh ink bounds.
- The [forester sheets](PLAYER_MOTION.md) and the new watch mail, pasture winter coat, iron helmet and plated mining gauntlets share both bodies and the same 96 × 96 registration. The new sheets contain 576 cells. Three incomplete southwest female gauntlet frames use mirrored southeast frames matched against the moving bracers.
- Equipment is composited by slot. For other pieces field_gear.py fits the item artwork, material dyes and trim to the pose. The rig controls flexing bows, small fittings, specialized implements and non-walk motions. Running, stealth, combat and work use existing skeleton timing. Work can put away the held item. Crossed limbs and long weapons at the frame edge remain approximate. Additional individually dressed cycles require further PixelLab exports.
- Character creation keeps saved skin, hair, dye, eyes, scars and facial hair. Chinstrap and handlebar are additional choices. The HUD and conversation compositor crop the same dressed player at rest. Named residents use their pinned portrait traits for model coloring, head details and proportions. NPC portrait illustrations retain their existing resolution and parts. Small map features approximate the portrait.
- Field textures replace noisy detail with six 48 × 48 materials in both renderers. Ground props use five variants each for cut and rotten stumps, hollow logs, fallen branches and rock crevices. Cache aliases keep their identity when opened. No terrain, discovery, harvest, loot or world generation changes. Bounded caches include 28 sprite sheets and 512 rotated grips. No additional population queries or RNG namespaces.

## Gameplay and persistence

Use Gear → Main hand or inventory Use to hold a pack tool. Existing commands handle the selection. The optional string player_held_tool defaults to empty on older saves. The verifier rejects malformed or simultaneous weapon and tool selections. Holding keeps the item in the pack, grants no weapon damage and leaves best-tool resolution with each task. Switching to a weapon, lowering the tool or losing the last copy clears the selection. No save schema change.

## Checks

Tests cover both models, gear visibility, directional plates, NPC identities, player portraits, tool selection, save compatibility, source pixels, materials and the release HUD. Run tests.test_field_art alongside tests.test_player_motion, tests.test_dev79_gear, tests.test_dev88_gear, tests.test_generated_item_icons and tests.test_ui_rc2. The native Windows OpenGL forest fixture used an equipped character, a separate verified save and a 1440 × 900 viewport. Full campaign and release hardening remain separate.

The two bounded unittest groups reported 368 tests (three optional EGL skips) and 86 tests, with the field interface class present in both. The three standalone appearance checks, visual audit, item source verification, compileall and save verification passed. One standalone stress run exited with Windows code 0xC0000409 inside native rendering. Two immediate full repeats each completed 152,392 renders with no anchor errors. The cause is unresolved. The matrix checks the 172 equippable or holdable items individually on both models across 47 actions, all headings for idle and walk and rotating headings for other actions. It does not establish visual correctness of every combination. If the crash recurs, capture a native stack and the active item, pose and phase before changing animation code.

Fast Gate identified a software-renderer cache regression after the initial publication. The field material now repeats inside the registered 16-cell forest atlas and reuses the existing phase cache. Distinct materials on shared legacy paths keep separate tiles, and cave mouths include the ground phase. All 77 targeted checks passed, including the unchanged forest test and a new shared-path regression in tests/test_terrain_performance.py.
