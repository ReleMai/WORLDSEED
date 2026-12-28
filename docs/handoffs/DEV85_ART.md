# Dev85 ground and health art

## World view

`presentation/ground_props.py`, `woodland_props.py` and `meadow_props.py` produce the five coordinate-based variants of each of 31 silhouettes. The set includes hollow logs, splintered rotten stumps, fresh cuts, loose sticks, soil, stone, mushrooms and forage plants. The tree, physical resource, container and last-seen rendering paths share the appearance and anchoring rules through `gpu_objects.py`, `gpu_scene_bridge.py`, `gpu_exterior_memory.py` and the software terminal. A log or cache retains its scale, foot and art when it becomes a persistent structure. Existing content and atlas reference paths remain available to catalog and custom content consumers. Mature tree crowns and the separate salvage expansion illustrations remain unchanged.

`gpu_sun_shadows.py` projects the exposed height from the contact patch instead of casting the entire footprint. Flat debris and surface mats omit tall cast shadows. Small ground contacts are part of the sprite alpha, including in diffuse light. Casts remain clipped to visible ground. The fixed coordinate mix uses no simulation RNG. Caches hold up to 180 original surfaces, 192 software sizes and eight base health plates. There is no world scan, save field or generation change.

## Health

`presentation/anatomy_plate.py` and `skeletal_plate.py` produce the external and internal figures. `injury_marks.py`, `ui/body_chart.py`, `health_chart.py` and `character_sheet.py` overlay wounds, fractures, bleeding, organ injuries, infection, bandages and splints. Player skin, eyes, hair and physique come from the existing appearance. The twelve region targets retain the existing care workflow. The front view places the player's right on the viewer's left.

The body markers are symbolic. Records identify regions and sometimes organs, not exact impact coordinates. Up to three marks are drawn per region with selected and urgent records first. All records are still pageable. Opening the chart does not treat an injury, change time or record new data.

## Checks

`tests/test_dev85_illustration.py` adds six cases for deterministic variant selection, cache continuity, cut and rotten stump differences, ground-clipped shadows, wound ordering and read-only illustrations. Native Windows OpenGL captures covered the health views and care panel at 800 × 520 and 1600 × 1000, plus a detached terrain fixture displaying the ground set. The capture harness staged sample injuries and resource positions on a scratch copy. No player saves were changed.

Bounded compilation succeeded. The targeted run covered 92 tests with 91 passes and one optional EGL raster test skipped on Windows. Full release checks are separate.
