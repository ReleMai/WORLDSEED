# Player motion and the forester set

See [Wanderer sprites](WANDERER_SPRITES.md) for the current animation catalog, fitted clothing, sprint sheets and direct PixelLab links. [Field art](FIELD_ART.md) covers residents, gear layers, cache sizes and held tools. The notes below describe the original walk implementation.

The world, inventory and character previews use the player branch of `model_surface`. The CPU renderer and GPU character textures share it. The `CharacterLook.player` flag separates players from NPCs in the render cache. NPCs retain their original rig. No new controls, item IDs, simulation effects, saves, migrations or RNG namespaces are involved.

## Artwork

The approved PixelLab male and female bases and the individual equipment exports from PixelLab's dress animation workflow live in `worldseed/assets/sprites/player_motion/`. Each 768 × 864 transparent PNG uses 96 × 96 cells. Columns run S, SE, E, NE, N, NW, W, SW. Row zero is standing, then eight walking frames driven by distance. Keep the soles on the bottom edge and use the same registration for every layer. The older catalog images are independent of these frames.

`player_sprites.py` maps the existing equipment slots to plates, applied over the body in this order.

| Plate | Slot | Item |
| --- | --- | --- |
| bottoms | legs | core:leather_leggings |
| shoes | left_foot and right_foot independently | core:walking_boot |
| top | body | core:leather_vest |
| waist | abdomen | core:leather_sash |
| arms | hands | core:leather_bracers |
| head | head | core:bark_lined_forester_hood |

Skin, hair and linen masks preserve tint choices. The renderer derives grip and boot positions from the moving plates. Single boots use projected foot order and a split between the feet, so crossing silhouettes are approximate. Sheets, tinted cells and joint positions are cached with limits of 20, 256 and 144 respectively.

## Action coverage and limits

`player_rig.py` composes idle and walking plates. Other garments reuse fitted shapes, dyes and item-specific details. Alternate haircuts and other headgear can use the existing custom head renderer. Weapons and shields use the game's grip attachments.

Sprint, crouch, stalk, combat, duels and the 28 cycles in `work_motion.CYCLES` use the articulated rig with player head and clothing treatments. Related commands share gestures. Sleep, downed and dead are held poses. The GPU strike advances through eight phases over the existing attack window. These actions do not each have a separate PixelLab sheet. For additional bespoke sets, export aligned transparent plates for each body and verify the new slot mapping across the full stride.

## Verification

Compilation and the visual audit passed. The bounded targeted run covered 237 tests, with 236 passes and one optional EGL raster check skipped locally. Five new tests in `tests/test_player_motion.py` cover layer removal across all directions and frames, mixed gear, equip and unequip commands, state reload, CPU/GPU source agreement, animation phases and live strike timing. No full release suite or extended manual campaign was run. Review overlapping weapons, shields and boots in motion during playtesting.
