# Dev89 • The traveling library

## Playing this build

- Open Journal and select More to read the full entry on paper. The seal closes the current spread. Escape goes back one level. Write from Notes → New note.
- Build opens 48 illustrated plans. Filter by type, choose a piece and point it in the desired direction. Cabin and pier cards start the appropriate designer. See [Menus](DEV89_MENUS.md).
- Read at an unlocked shelf within reach or choose a carried book in the satchel. The catalogue includes 337 recipe guides with individual passages and 45 stories, lessons and primers. Each settlement carries a selection. See [Physical books](DEV89_BOOKS.md). Your reading record survives storing, selling or salvaging a copy.
- Switch stance directly on the HUD while storage is open. When a window covers those controls, use the Sneak toggle above the item details. Taking private goods still runs the theft command, including lock and witness checks.
- Indoor figures now draw in full when their standing point is visible. Closed walls still block sight. See [Interior rendering and replay](DEV89_INTERIORS.md).

## Ownership and compatibility

The persistent additions are a list of read work keys and a one-time reading edition flag, both optional in schema 3. Existing carried guides with their lesson already learned are marked read on upgrade. Book copies use the existing physical book identities and item stacks. No world generation, hydrology or settlement plan changes. Reading and transfers are commands. Opening the index or inspecting a title is observational.

The two HUD renderers retain their three stance rectangles for the current world frame. Storage reuses the visible portions after restoring its backdrop. The menu passes the stance token back to the existing stance command without closing the container or changing the stack selection. A fresh world frame immediately reflects the result even while paused. No extra world simulation or time advance is required.

## Verification and remaining uncertainty

- Focused development checks covered storage, stance routing, interior rendering, menu navigation, discovery, reading and item transfers. The UI regression in `tests/test_ui_rc2.py` posts a real mouse event, compares the stance strip pixel for pixel and checks the covered-window fallback. Content and visual audits passed.
- Replayed the private-storage interaction on disposable copies at 1280×720 and 2560×1369. Loaded an older save, reread its carried guide, read a story from an existing shelf, saved and reopened. Both lessons and all 396 physical volumes survived. The save verifier passed.
- The 1280×720 packaged launcher continued a copied save, opened the journal, walked out of the butcher’s shop, saved and quit cleanly. Normal blocked a private transfer and Sneak allowed one parchment in the separate storage replay.
- Both CI failures pointed to the same catalogue regeneration check. The generator now retains book salvage without redefining the physical book. All 75 tests in the affected crafting and book group passed locally after the correction.
- Windows identified the affected game process exiting inside CPython 3.13.5. The crash dump's fatal message was `Executing a cache.` in `_PyEval_EvalFrameDefault`. The renderer fix addresses a separately reproducible invalid texture after returning outdoors. The native abort itself has not been reproduced. The Windows candidate uses an isolated Python 3.12.10 environment with the same library versions to avoid the specific failing interpreter build. Six ordinary exits and a walk through the doorway followed by three more exits with a 4 MiB sprite cache completed without GL errors on that runtime.
- If the native abort recurs, compare the faulting module and stack from the new runtime with the session log before attributing it to rendering. This is a development build. Full release validation and a sustained ordinary play session remain outside these checks.
