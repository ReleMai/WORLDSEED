# Workbench symbols

The [original transparent sheet](../../worldseed/assets/sprites/ui/discovery.png) is the accepted runtime asset. The source and shipped PNG are byte-identical. The stable entry is `special.discovery` in [visuals.json](../../worldseed/assets/visuals.json).

- Generated 2026-12-26 through the imagegen skill using OpenAI's built-in `image_gen.imagegen` with `transparent_background=true`. The service did not expose a model revision. No reference images, third-party assets, external submissions or runtime generation.
- Source and accepted SHA-256 `D02A0CF17176B07C91BA3CE09B881467A0C41A18C2C4C210888D51A9208794D1`.
- No offline edits. The UI reads four quadrants in row order, trims to alpha 32 and scales each proportionally to a maximum of 28 px once per terminal. The mortar, journal, anvil and spark accompany live labels. Item sprites and their atlas remain unchanged.
- Checked the silhouettes on the dark workbench, the [minimum-size result](../../docs/evidence/crafting/discovery-after.png), and the [timed reveal](../../docs/evidence/crafting-motion/reveal-156ms.png). The visual audit passed.

## Generation prompt

```text
A game interface SPRITE SHEET asset with true transparent background. A SQUARE 2x2 evenly spaced grid with FOUR small isolated premium hand-painted pixel-art RPG inventory icons on transparent blank canvas, no captions or text, no grid, no borders, no common background. Each item centered at the exact center of a quadrant, with generous transparent margins between quadrants. Chunky simple, clean silhouettes that read clearly when scaled to 24 pixels, warm golden brass edge light and warm ivory details with muted teal leather, brown wood, iron. Orthographic slightly isometric, gentle light from top left, rich material shading. Top left: a small wooden mortar and pestle containing one green leaf (experiment). Top right: an open small field notebook with a vivid turquoise bookmark (learned notes). Bottom left: a dark iron blacksmith anvil with a bright brass hammer laid diagonally across it (workshop clue). Bottom right: gold four-point discovery sparkle with two small bright secondary gold stars (new discovery). Each object stands alone and is fully visible on transparent background, no shadows outside it, no scattering, no particles beyond those specified. No typography, numbers or UI panels.
```
