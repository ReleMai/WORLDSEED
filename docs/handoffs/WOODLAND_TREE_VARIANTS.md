# Woodland tree variants

The four existing resource IDs now each resolve to three transparent 104 × 112 PNGs in the order listed in worldseed/assets/visuals.json. The approved PixelLab Pro oaks are forked, rounded and windswept. Birch, pine and willow each used its own original resource PNG at cc072254 as the PixelLab Pro style reference, copying palette, outline, shading and detail. Pine now uses the same canvas as the other three species. Its software width allowance accounts for the narrower painted silhouette.

## Contracts

- systems/tree_forms.py owns physical form selection. The tree-form hash uses a fixed domain seed, feature ID and exact cell, so the same species at the same coordinates has the same form across worlds and reloads. Keep variant ordering synchronized with trunk radii and presentation/woodland.py root sockets. The lookup cache holds at most 4096 entries.
- Species, placement, required tool, timed gather, yields, NPC logging, depletion and regrowth remain with existing resource authority. No new items, fields, migration or geography version. Existing mature trees adopt the updated art and circular contact on load. The free movement controller now follows a broad trunk past the southern tile edge before turning.
- Software rendering positions the root at the existing contact point. Painted hits route to the resource cell, with priority for actors and ground interactions. The GPU and layered preview share the resource PNGs, split at load into fixed bark and seasonal crowns. Source parts are bounded to 12 pairs. Existing ground shadows remain. The older packed art is retained for shadows and compatibility.
- Crown colors change with the seasons in layered views. The new winter art keeps the source leaf silhouette. Wind is visual only. Regular software mode uses the untinted PNGs.

## Verification

- Compilation, visual audit (1429 unique images) and content audit passed.
- Final targeted run covered 201 tests across tree forms, resource physics, movement, actions, forestry, GPU input, rendering, weather and UI. 200 passed, one optional EGL raster test skipped on Windows. Tests include all 12 forms, axe gating, exactly one yield, stage transitions, painted hits, seasonal alpha and NPC steering at three time steps.
- Native OpenGL forest preview at 960 × 640 and 48 px zoom ran five frames with unchanged simulation authority. This fixture displays oak and pine. All four species were also checked through the GPU material path.
- No full release build or long soak. A manual seasonal playthrough remains useful for judging foliage clearance.
