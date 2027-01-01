# WorldSeed graphics dimensions and PixelLab handoff

> Open [Wanderer sprites](../handoffs/WANDERER_SPRITES.md) for the current PixelLab characters, fitted export commands, animation catalog and GIFs. [Player motion](../handoffs/PLAYER_MOTION.md) maps the original forester kit. The measurements and production advice below describe the earlier renderer.

Measured against the player renderer and item catalog in c6e5ce8. All dimensions are in pixels, width first. The [equipment inventory](PLAYER_EQUIPMENT_DIMENSIONS.csv) lists every fitted item, damaging weapon, tool and measured role, plus ammunition and two worker props.

## Which artwork to make

| Surface | Current source or draw space | How to use it |
| --- | --- | --- |
| Male and female live characters | 96 × 96 transparent RGBA | Keep one common canvas per pose. Align the feet at bottom center. |
| Male and female player PNG sets | 160 × 256 each, 10 per sex | Existing images in `worldseed/assets/sprites/characters/player/{male,female}`. The live renderer builds its own model. |
| Older player PNGs | 32 × 48 | Legacy files under `worldseed/assets/sprites/player`. |
| Character creation | 128 × 192 | A framing pass over the live model, with allowances for long weapons. |
| Character sheet | Responsive | Crops to the model's visible bounds and fits the panel. |
| Inventory art | 64 × 64 transparent PNG | All 704 files measured. Keep the unique basename from the item catalog. The normal icon helper fits inside 92% of the destination by default. |
| Body examination and equipment illustration | 180 × 360 logical, 540 × 1080 at 3× | Separate drawing path. Held props may reuse icons here. |

Sources include [model and creation](../../worldseed/presentation/character_models.py), [articulated figure](../../worldseed/presentation/character_rig.py), [software drawing](../../worldseed/presentation/screen_actors.py), [GPU geometry](../../worldseed/presentation/worldspace_adapter.py), [sheet](../../worldseed/ui/character_sheet.py), [plate](../../worldseed/presentation/anatomy_plate.py), [equipment illustration](../../worldseed/presentation/equipment_plate.py), [item list](../../worldseed/data/items.json) and [icon layout](../../worldseed/ui/pygame_terminal.py).

## Player measurements

In the front-facing idle pose with appearance preset 0 and empty equipment, the visible male silhouette starts at (26,2) and covers 44 × 94. The female starts at (29,2) and covers 38 × 94. The figure projects its joints around (48,93) and seats the lowest painted pixel on the final row. Hair, facing, held objects, action, and clothing change the bounds.

| Tile scale | Draw canvas in software | Male visible bounds | Female visible bounds |
| --- | --- | --- | --- |
| 28 | 43 × 43 | 21 × 43 | 19 × 43 |
| 40 | 62 × 62 | 30 × 61 | 26 × 61 |
| 56 | 87 × 87 | 41 × 86 | 35 × 86 |

The player fills a 1.55 × 1.55 tile rectangle before camera and display scaling. The software path rounds to integer pixels. Visible measurements include partially transparent edge pixels.

## Equipment and held art

The catalog covers 56 wearables including 10 shields, 38 damaging weapons and 99 tools including items with tool qualities. Twenty-one items count as both weapons and tools. That gives 172 unique pieces, plus two ammunition icons and two additional worker props. A tool entry alone does not grant a player equip action.

| Example | Inventory canvas | Male / female front-facing changed area | Drawing rule |
| --- | --- | --- | --- |
| Iron helmet | 64 × 64 | 22 × 23 / 22 × 23 | Head fitting |
| Leather vest | 64 × 64 | 27 × 36 / 21 × 37 | Body follows torso |
| Canvas trousers | 64 × 64 | 27 × 37 / 25 × 37 | Paired legs |
| Bone ring | 64 × 64 | 4 × 4 / 4 × 4 | Follows hand |
| Steel tower shield | 64 × 64 | 27 × 42 / 27 × 42 | Shield face narrows with viewing angle |
| Stone axe | 64 × 64 | 23 × 30 / 23 × 30 | Grip to tip 24 |
| Iron sword | 64 × 64 | 18 × 36 / 18 × 36 | Grip to tip 30 |

The CSV uses `x,y WxH` with a top-left origin. `ink` measures the source icon's nontransparent area. `male_south` and `female_south` measure the rectangle of all changed pixels after applying that item alone. `all_idle` is the union of those changes across eight headings. Changes can include arm movement, occlusion and repositioning of the figure. These measurements describe visual impact. Use the full rig canvas for aligned clothing overlays.

For the measurements, each item was rendered through `model_surface` at native size with `custom_look` and `default_appearance(0)`. Slotted gear uses its declared slot. Other tools were previewed in the hand even when used only by workers or actions. Ammunition has no separate fitting. The catalog distinguishes [paired and alternate slots](../../worldseed/systems/gear_slots.py), [small fittings](../../worldseed/presentation/character_fittings.py), [weapons](../../worldseed/presentation/character_weapons.py), [shields](../../worldseed/presentation/character_shields.py) and [icon fallbacks](../../worldseed/presentation/character_attire.py).

## Suggested production order

1. Repaint inventory icons at 64 × 64 RGBA. Start with a few weapons, tools and body pieces. Compare their silhouettes at inventory thumbnail scale. Keep long icon weapons pointed up-right because the held fallback rotates them by 56 degrees.
2. Capture both live base models in eight directions. Keep 96 × 96 canvases and a fixed foot anchor, then test one outfit, one shield, and a long weapon at 28 and 56 pixels per tile. Review the hand pivot, shoulder width, front/back overlap and clipping.
3. Plan the rendering change before producing full animation sets. The existing renderer draws clothing on joints and builds weapons from grips. Replacing its inventory icons or old player portraits alone will leave much of the worn art unchanged. The current pose system uses eight stride phases and separate work and combat poses. [Work animations](../../worldseed/presentation/work_motion.py) temporarily set aside held gear and draw action-specific implements.
4. Keep appearance choices, paired equipment and worker activities testable during any migration. Export separate layers for the far arm, body, near arm and held props where overlap changes. Do a walking, mining, archery and shield test before committing to a larger PixelLab batch.
