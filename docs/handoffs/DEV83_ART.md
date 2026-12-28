# Dev83 public architecture

## Presentation and authority

`presentation/modular_facade.py` partitions each public BuildingShell into contiguous column runs. Each run supports its own roof, foundation, timber frame, masonry, windows and business fittings. `shop_signs.py`, `trade_roofs.py` and `country_architecture.py` supply enamelled plaques, dormers, galleries, bell and kiln details, the hay loft and double barn doors. Door positions follow physical thresholds on every wing. Empty courtyards remain empty. The player-built log cabin uses its finished site's exact rotated footprint, style and doorway. Construction previews keep the catalog art.

`gpu_buildings.py`, `live_gpu_scene.py` and `gpu_scene_bridge.py` carry separate admitted leaf commands. The software local view uses the same composition, with discrete door states. Standalone catalog previews retain authored image fitting. A secondary door hit uses `door@x,y` and its physical door ID. Completed cabins preserve the existing homestead tile action route.

`portal_art.py` and `local_motion.py` interpolate nine swinging-leaf frames over 340 ms when a continuously observed door changes state. Activity comes from the interior crossing timer, forced doors and answered knocks. A leaf newly entering sight starts in its observed state. The interior stays private regardless of appearance. Reduced motion and remembered facades do not animate.

`curtain_walls.py` and `civic_art.py` join visible or remembered wall segments, keeping gate lanes in three low variant bits. Connected wall turns, north/south walks and east/west gate inlays use the same cells as simulation. Front walls fade only where they would obscure the viewer. An unseen adjacent wall cannot affect the profile unless it has a last-seen record.

## Compatibility and cost

`systems/exterior_memory.py` accepts existing eleven-element records and optionally stores a twelfth list of public threshold coordinates and IDs. Open state stays on each separately observed tile. No world generation or save schema version changed. `systems/homestead_blueprints.py` rebuilds a nonpersistent footprint index at load and completion, one reference per finished cabin cell. Only unfinished homes can be cancelled.

Style variation uses BLAKE2b over `facade:` plus stable shell, variant and form identities, or the cabin blueprint style. No simulation RNG is consumed. GPU textures use the bounded material cache and at most 512 pixels per side. Moving a door reuses the building body. Wall connectivity is linear in viewport objects. Unusually small or narrow wing runs get reduced trim. Upper and side doors use a compact porch to keep the leaf on its actual cell.

## Checks and handoff

The bounded exterior, door, memory, movement, wall, building and homestead regression group passed 159 tests, including ten new cases in `tests/test_dev83_architecture.py`. The representative scratch save passed `tools/verify_save.py`. Native OpenGL captures inspected the market and residential streets of Ironmarch plus the red barn, gate and connected ramparts in a copied Dev82 city. Separate studies exercised irregular footprints, shop signs, log cabin rotations and double-door frames. These were targeted checks. Full release validation remains separate.
