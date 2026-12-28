# Dev79 · Work and swimming

## Motion

The player and visible workers share eight-frame gestures. Chopping swings an axe across the body. Mining drives a pick into the ground. Crafting hammers a held workpiece, while salvaging draws a saw back and forth. Fishing distinguishes rod, spear, net and hand methods. Swimming lowers the torso into the water and alternates strokes. Other timers use related gestures for field work, meals, tending wounds, reading, handling goods, waiting and rest. Unrecognized work falls back to a two-handed gesture.

## Integration

- `presentation/work_motion.py` selects a gesture using the committed command, the last visible harvest target or a visible person's current task. Station work requires an active reservation for that worker in the same space. A job title alone never starts an animation. New occupations can map task actions here.
- `work_rig.py` and `work_art.py` position the spine, wrists, elbows and implements on the existing figure. Equipment is set aside only on the transient render copy. Work props represent the action family. They have no inventory or collision identity.
- `actor_poses.py`, `character_models.py`, `character_rig.py`, `live_gpu_scene.py`, `local_motion.py` and `screen_actors.py` preserve actor admission, foot anchors, depth and clips. Swimming uses `systems/swimming.exposure(..., prepared_only=True)` on visible exterior cells, including floodwater and usable bridge overrides.
- `ui/pygame_terminal.py` and `ui/gpu_terminal.py` use the existing progress callback. OpenGL briefly clears a retained workshop panel that covers the actor and restores it on completion. Reduced motion holds a single pose. The discovery pot keeps its own interruptible feedback. Instant actions gain no delay.
- Only the five harvestable positions around the player are retained for tool selection. Pose phases use presentation time with bounded texture caches. There are no save fields, new RNG streams, new jobs or simulation time charges.

## Checks

- The bounded development group passed 128 tests, including seven new cases in `tests/test_dev79_motion.py`. These cover timer mapping, changing targets, approved depth, active reservations, hidden actors, indoor cycles, clipping and equipment. The native OpenGL timer regression in `tests/test_dev65_gpu_native.py` also passed.
- A Windows OpenGL camp fixture staged four active jobs and a swimmer beside a crafting player. Each worker and the swimmer produced eight distinct frame textures. The player produced eight plus the neutral frame. The overlapping crafting panel returned, the timer advanced exactly 18 requested minutes, and the fixture's authority fingerprint stayed unchanged. No user save was involved.
- Reviewed sprite sheets and a native frame. These checks exercise presentation of assigned tasks. The simulation still decides which tasks occur naturally and where.
