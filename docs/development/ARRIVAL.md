# Arrival and world preparation

## What players see

A traveler watches the valley at sunrise, sunset and moonrise. An enamel relief fills outward as world preparation progresses. Its tiles are decorative and cannot reveal unexplored geography. Existing characters start under moonlight and get a different set of loading lines. Long steps can leave the percentage steady while the water, birds, fire and text continue. The last phase name still accompanies load failure reports.

Only a newly created character gets the opening shot, after the first successful checkpoint and before the gameplay clock starts. Each scenario has a short premise and first suggestion. The workshop uses the assigned trade. A brief jolt and fade from black lead into the pullback. Click, Enter, Space or Escape skips the shot. Resizing during it also returns to play. Reduced motion leaves a static scene and caption with the same skip controls. Existing saves and reloads after death go straight from loading to play.

## Ownership and costs

- `app.main` runs graphical preparation through `ui.arrival_loading.load`. One worker owns the ordinary creation or resume path until it joins. Only the display thread handles SDL and OpenGL. The worker publishes one immutable progress tuple. Status redraw is capped at 20 Hz or 5 Hz with reduced motion.
- `WorldDatabase.create/open` accepts the optional keyword `handoff` only for that transfer. SQLite is never accessed concurrently. Regular opens retain thread checks. No save fields, schema, geography version or game randomness changed.
- Closing during preparation waits for the worker to finish safely. A successfully generated new character gets its initial checkpoint. An existing character receives no additional save on this exit. A failed job never enters play.
- `ui.arrival_landscape` paints three cached 560 × 315 scenes using hand-authored geometry, the game's campfire and an isolated visual `lake.painting` stream. The paintings, fonts and 729-cell relief are released at the end of loading.
- `ui.arrival.Shot` captures one ordinary admitted scene. On GPU, the atmosphere pass scales its presentation viewport around the player projection, bounded by driver limits. The software fallback crops the existing map surface. Both reuse current visibility and clothing. No actor movement, terrain preparation, time passage or discovery belongs to the camera. The shot lasts at most 8.5 seconds of playback and is never serialized.

## Validation

Bounded local checks passed 49 tests across `test_arrival`, `test_title_screen`, `test_dev96_checkpoints`, `test_save_failure_ui`, `test_launcher`, `test_dev90_workshop` and `test_rc13_pregeneration`. All 11 `test_gpu_main_game` cases passed separately with a hidden Windows OpenGL window. The new tests include closing mid-transaction, SQLite handoff and reopen, initial checkpoint ordering, skip cleanup, motion controls and a read-only GPU capture.

A separate disposable bandit world passed software and native GPU load, frame capture, simulation-state comparison, save and reopen. The save verifier and compile checks passed. This is targeted source validation. The capture exercises one origin, and additional story lines and the workshop trade have unit coverage. Installer and full release validation are separate.
