# Dev66 refinement baseline

26 December 2026 · [Starting commit](https://github.com/ReleMai/WORLDSEED/commit/11def7473edbbfccaf0e1670942ee16a53df5a8f) · [Roadmap](../ROADMAP.md)

The last gameplay change was [roof and canopy precipitation](DEV66_GPU_PRECIPITATION_COVER.md).
That revision passed [Fast Gate](https://github.com/ReleMai/WORLDSEED/actions/runs/40606125653),
[crafting and discovery](https://github.com/ReleMai/WORLDSEED/actions/runs/40606125760)
and [Windows GPU packaging](https://github.com/ReleMai/WORLDSEED/actions/runs/40606125651).
Those runs cover the starting commit. Use the commit introducing this file for
the roadmap and diagnostic repairs.

## Reproduced and repaired

- [The empty-start audit](../../tools/bootstrap_smoke.py) tried to harvest
  `tag:binding_material` during knife discovery. It now matches clue slots to
  real primitive samples and makes up production shortages using the crafting
  system's ingredient allocation and units per item. Experiments still consume
  real stock. This resolves the tool failure in the [v9 audit](../development/WORLDGEN_V9_NATURAL_LANDCOVER.md#development-validation).
- [Mouse regressions](../../tests/test_dev21_mouse_ui.py) expected three
  stances and no time buttons. The exact target check now includes all four
  stances and the four [time controls](DEV65_GPU_RECOVERY_2026-10-22.md).
  Each is clicked at both sidebar sizes. Another test still required the
  retired 24-image NPC roster. It now loads all 40 separate player and NPC
  images and checks the [Dev42 contract](DEV42_CHARACTER_SPRITES_HANDOFF.md).

Only the audit, tests and documentation changed. No game API, player-facing UI,
balance, persistent field, migration, RNG namespace, runtime cost or generation
version changed. Existing worlds retain their stored geography.

## Development checks

Local Windows source checkout, Python 3.14.2, pygame-ce 2.5.8. Run the following
groups through the [bounded runner](../development/DEVELOPMENT.md).

| Check | Result |
| --- | --- |
| `tools/bootstrap_smoke.py --seeds 3` | All three began empty and reached tools, campfire, timber, carcass processing and a recorded meal. |
| `tools/balance_early_game.py --seeds 3 --json` | Stone, branch and fiber found within radius 14 on three separate starts. All three reported zero literal `core:water` tiles. The scan skips full preparation and does not check every water source or walking route. |
| `tests.test_rc7_bootstrap`, `test_tagged_crafting`, `test_crafting_material_progression`, `test_crafting_pot_ui` | 33 passed. |
| `test_dev21_mouse_ui`, `test_character_sprite_normalization`, `test_gpu_hud`, `test_dev65_gpu_feedback`, `test_dev65_integration`, `test_ui_rc2.GPUPrimaryNavigationTests` | 35 passed. |
| `test_gpu_main_game`, `test_dev65_gpu_native`, `test_gpu_precipitation_native` | 9 passed without skips on a GeForce RTX 4060 Ti. Includes prepared scenes, input, menus, indoor visibility, weather and a real checkpoint reload. |
| `python -m compileall -q worldseed tools tests` and `tests.test_development_workflow` | Compilation and 5 workflow tests passed. |
| `run_worldseed_gpu.py --selfcheck`, `--smoke-main --frames 3`, `tools/audit_content.py` | Imports and assets, native OpenGL 3.3 startup menu and content audit passed. |
| Temporary copy of a Dev64 save | Dev66 loaded, checkpointed and reopened the copy. Position, inventory, vitals, time, turn, recipe discoveries and eight version fields matched across the checkpoint, including worldgen 8. `tools/verify_save.py` passed. Original bytes unchanged. |

These are development checks. Direct harvesting and a supplied rabbit carcass
leave player navigation and hunting untested. No multi-day human playthrough,
hardware performance acceptance, long soak or full release gate ran.

## Prepared meals

An isolated check used three `core:raw_game_meat` in a stew at minute 100 with
water, a clay pot and a campfire. The preview was 1,053 kcal for the batch.
Eating both portions recorded 1,053 kcal **twice**. Repeating with a fresh batch
at minute 2,261, one minute past its deadline, produced the same two entries.

Start with [CookingSystem and NutritionSystem](../../worldseed/systems/food.py),
[`Simulation._eat_meal`](../../worldseed/sim/engine.py) and the
[Eat menu](../../worldseed/app.py). Test rounding across portions, a partially
eaten save, expiry and legacy zero deadlines. Show the player what one serving
provides and when it expires. Keep inspection free of simulation changes.
