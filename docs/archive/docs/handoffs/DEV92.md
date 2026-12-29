# Dev92 · Books and wildlife

Skills opens to six topical indexes with 145 chapters. Attributes has its own HUD control and chart. Books now support longer text, turning pages and word practice on either side of a spread. Ten constructed languages share vocabulary between speakers, signs, lessons and print. The game needs no network access to read them.

- [Skills book and Attributes chart](DEV92_SKILLS.md) covers controls, accessibility, rendering and checks.
- [Printed editions](DEV92_BOOKS.md) covers catalogue changes and the one-time assignment of languages to untouched stock in unvisited archives.
- [Languages in the world](DEV92_LANGUAGES.md) covers usage, linguistic sources, attribution, limits and deterministic domains.

Existing save schema and geography versions are unchanged. The save validator checks the language notebook. Tests on a copy of an earlier save preserved carried titles and prior language progress. Editions in archives you have never visited can change. Read titles and prior rewards remain recorded.

## Wildlife

New original painted studies for all 33 species live in tools/art/wildlife. These were made with ImageGen and prepared as five independent views plus a resting pose per species. Run python tools/paint_wildlife.py with pygame-ce from the repository root to bake the in-game PNGs. The script uses separate limb, body and head motion with species-specific timing and attack profiles. A study is the source for a rig, so edit the source or the rig before rebaking.

The existing animation player reads a 24 by 5 atlas per species from assets/wildlife. Five bearings plus mirrored left views provide eight facings. Sleep and fallen states share a side view with separate shading. The harnessed draft ox and legacy mod fallbacks are separate artwork. Runtime has no new art dependencies, world queries, RNG or persistent state. Package data includes the baked atlases.

## Development checks

Compilation, the 56-test combined reader, language, skill, wildlife and HUD group, focused navigation, conversation, combat and library regressions, content audit and visual audit passed. tests/test_dev92_wildlife.py checks 3,960 cells for bounds, continuity and motion. Native captures include staged wildlife and real pointer navigation in disposable saves. This is targeted development validation. Full release hardening and long-duration simulation remain separate checks.
