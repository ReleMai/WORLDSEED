# Dev87 • Entering and using rooms

## Player experience

Entering a building in the GPU client opens its floor over the remembered street in 0.46 seconds. The player walks across the threshold as the room grows. Reduced motion, loading an indoor save and changing floors skip this effect. Nearby buildings remain at street zoom. The wheel adjusts the room view. Only the interior pans while crossing an ordinary house.

The player can hold one direction to pass a narrow opening when a shoulder just catches the jamb. The simulation checks both legs of the sidestep, including solid furniture. No wall is removed or made permeable. Painted furniture accepts hover and right-click across its visible height. Bookcases against a partition face into the room and retain their upright silhouette.

## Implementation

- `presentation/floor_cutaway.py` derives the detail and street cameras from the same prepared shell. `capture_live_scene` accepts an optional floor projection. GPU actor overlays, world-to-interior input and the room camera share that transform.
- `presentation/room_entry.py` animates admitted commands, clips, masks and the player's stride after a successful transition. It reads no terrain or simulation state. `ui/gpu_terminal.py` drives the transition on the existing render loop and keeps inverse picking current.
- `ui/room_targets.py` derives stable targets from live rendered silhouettes and their exact clips. Painted pixels outrank gaps. A five-pixel allowance and the object's physical base only apply over visible floor. The application still validates reach, ownership, obstruction and the requested operation. Last-seen furniture remains untargetable.
- `systems/interiors.py` assists only blocked, cardinal player steps close to two aligned wall sections. Collision uses the existing substeps and actor radius. No teleport, NPC path change or partition regeneration is required.
- Player floor sight spans 8.25–16.5 m according to light, with 1,600 live geometry patches per view. Recognition remains light-dependent and occluded. Existing discovery memory bounds and schema are unchanged. No new persistent fields, generation versions, random domains or dependencies.
- To bound observation cost the simulation indexes visible fragments by their half-metre grid row before checking exact overlap. The GPU renderer caches up to 384 three-metre texture plate geometries keyed by exact authorized clips. The retained street framebuffer is preserved during foreground draws. A pixel-comparison test checks that moving foreground geometry over the cached street matches a complete redraw.

## Verification and limits

`tests/test_dev87_interior.py` exercises four directions at a camp doorway, blocked openings, longer wall-occluded sight, street/room transforms, animation clips, reduced motion, shelf sizing and actual GPU input dispatch. A disposable copy of an existing save reproduced the outskirt camp snag, tested top-shelf selection and crossed a real bazaar entrance. Native captures used a 1600 × 1000 viewport window with an additional 800 × 520 projection check. Focused integration tests cover indoor sight, room generation, native GPU input, storage and interaction. No release-scale soak was run as part of this check.

The animated opening targets the GPU gameplay client. Software rendering retains its existing transition. Large halls pan near the player, and unobserved rooms retain their dark backing. The extra selection tolerance never extends interaction range. The native smoke check verifies the visuals and input paths. It does not establish a frame-rate target.
