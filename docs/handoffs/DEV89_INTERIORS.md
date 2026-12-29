# Dev89 interior visibility and returning outdoors

## Rendering

`gpu_interiors.capture_interior` admits living occupants only at a currently visible floor point, with the existing wall ray, target illumination and range checks. The GPU draws the standing figure as one full sprite, sorted by foot position above room scenery and shading, with the player last. Contact shadows still use live floor clips. Remembered floor cannot supply a person. The floor, furniture and map discovery rules have not changed.

`GLWorldspaceRenderer.weather_texture` owns the mask used by both the wet-ground and final atmosphere passes. Its cache has a separate 256 KiB limit, enough for one maximum-size RGBA sight mask. The renderer releases it on close. This prevents the first exterior draw from evicting a texture still needed later in that same frame. The main sprite cache retains its previous limit. No changes to saves, simulation, RNG, movement or controls.

## Verification

- The bounded Windows GPU test run completed 102 tests with one optional EGL raster suite skipped. Main-game checks used native WGL on a GeForce RTX 4060 Ti.
- `tests.test_dev89_interiors` covers a narrow visible strip at an NPC's feet, an opaque partition, a person standing on remembered floor, exact contact clipping, texture turnover and release. `tests.test_gpu_interiors` checks full bodies separately from floor-bound sprites. `tests.test_gpu_main_game` exercises a real post pass after complete sprite cache turnover.
- Native Windows OpenGL at 2560 × 1369 on disposable save copies. Replayed the four queued salvage jobs, reaching turn 207 at minute 707, then turn 214 at minute 714. Walked from the saved position to the north butcher exit. Twelve exits including repeated north and south threshold trials completed with no GL error.
- With a forced 4 MiB sprite budget the previous code failed on the first outdoor frame at `GLAtmospherePass.present` with `InvalidObject.use`. After isolating the mask, both exits completed through thousands of evictions. A longer 12-exit pressure run reached eight complete transitions before the 82-second deadline because every frame re-uploaded most of the scene. The short two-door pressure run passed in 32.5 seconds.
- In the market near (868, 421), two NPC sprite rectangles previously lost 72% and 40% of their area to wall-side floor clips. All three admitted market occupants now draw at full extent.

## Scope of the crash evidence

The reproduced texture failure was a renderer exception under deliberately restricted cache capacity. The reported native interpreter abort has a different signature. No native abort appeared in these replay runs. Check the packaged runtime separately before attributing that incident to a particular cause.
