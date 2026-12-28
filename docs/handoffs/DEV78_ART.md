# Dev78 · Wildlife, facing and interior art

## What changed

- `animal_models`, `animal_art` and `animal_angles` now supply eight bearings and eight moving poses for all 33 core species. Front, rear and three-quarter views share the side paintings' palettes, anatomy, 128 × 96 canvas and foot line. Unknown species still resolve through the visual registry.
- `actor_poses.Gait` drives movement from measured, admitted positions. A one-cell or diagonal animal step plays an eight-frame cycle over 400 ms at the nominal 20 Hz idle redraw rate. The OpenGL body and cast use the same phase and retain their original clips, footprint and sort order. Tracks end on a space change, loss of visibility or large jump. Reduced motion still bypasses animation.
- `free_movement` preserves actual direction after an axis crossing or an NPC's last fractional approach to a waypoint. `InteriorSystem.move_player` writes heading on an accepted room displacement. This prevents a leftward walk from reverting to the previous direction on release. Commands and combat still own intentional turns.
- `furniture_art` and `workshop_art` provide 49 new silhouettes. The lamp stand and brazier retain the Dev77 light art. All 51 catalog pieces are distinct. `fixture_art.fixture_kind` resolves shared core aliases for OpenGL and software interiors. Artwork does not alter a fixture's footprint, stock, access or collision.
- `interior_finishes`, `gpu_interiors` and the GPU terminal use an inward-biased room camera with a matching pointer inverse, a lit double-leaf threshold, wall bevels, short shadows, warm lamp pools and lower-contrast three-metre floor patterns anchored to each half-metre grid cell. Upright furniture beside walls is fitted to the visible space. The software room view also uses the new furniture and threshold.

## Authority and bounds

No new persistent fields, migrations, geography versions or RNG namespaces. Existing player and NPC facing fields are updated on movement paths. Visual phases and lighting do not advance world time, reveal the unseen, mutate the plan or change access. The entrance spill reads the existing interior ambient sample. Live and remembered fragments remain disjoint. Floor variants are cached as 36 small texture slices per material in the existing bounded cache. Animal surfaces retain a 160-entry limit.

## Verification

- `tests/test_dev78_art.py` covers 2,112 distinct walking poses across species and bearings, planted feet, whole-cell actor and shadow animation, heading on arrival, camera projection, fixture uniqueness, floor UVs, doorway illumination and read-only capture.
- The bounded art, movement, actor, furnishing, GPU interior, transition, exploration and regression run passed all 175 tests. Seven Windows OpenGL main-game tests also passed. Compilation and save integrity checks passed on the copied Ravenhaven fixture.
- Inspected all three direction sheets, an eight-frame movement sheet and the furniture sheet. Compared the actual OpenGL bazaar entrance, chair, desk and lamp at Ravenhaven near (-222, 633), using a disposable copy of the village database.

## Limits

Animals still move at the simulation's existing tick. Their animation follows cell arrival and does not interpolate across unseen ground. Actual frame delivery depends on redraw cadence. Unobserved portions of walls and floors stay dark until seen. The threshold is a visual guide to the existing exit, so reach and lock checks still use the real portal. The next release gate is integrated game validation and packaging.
