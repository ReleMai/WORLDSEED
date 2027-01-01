# Daylight, field pickups and the town watch

## Playtest

[Watch the 13-second GPU recording](../evidence/daylight/village.mp4) or [open the mobile preview](../evidence/daylight/field.gif). These are controlled camp and village scenarios in the game loop. The recording uses prepared terrain and a placed bear and guard, with the simulated responses, damage and movements left to the game. It has no audio track.

Both Wanderers collect loose stone, then walk to a wood pile. Quick collections now play a reach on confirmed delivery. Previously only timed work reliably reached the animation player. The gesture costs no extra game minutes and stops if the player walks away. Reduced motion suppresses the gesture. The original PixelLab clips require compatible looks and equipment. Customized outfits can use the articulated rig. The receipt follows the new ground target and the new Field notes and Combat log tabs retain full messages on hover.

The watch now reacts on the local clock. In this encounter the guard advances, takes two hits and finishes at 72 HP. The wounded bear retreats. A dangerous wild predator can approach a closer visible resident and attack at contact. Fleeing, severely wounded and domestic animals do not trigger that pursuit. Witnesses can call out, retreat or defend. The threat uses the existing creature and NPC buckets, alarm memories, movement rules and wounds. A pending player combat exchange still waits for input. Wildlife can still enter town.

## Compare gear

- [Inventory](../evidence/daylight/pack.png) shows the selected working piece for a stack. Use Compare to inspect other carried pieces.
- [Storage](../evidence/daylight/chest.png) shows the next piece in transfer order. Frontier loot chests also have the card.
- [Body loot](../evidence/daylight/body.png) shows a masterwork greatsword beside the equipped iron sword.

Colors match the receipt tier. Green lines are rolled bonuses. Change compares effective values against the current fitting, including paired slots. A dash means there is no comparable value. A preview uses the same stock identity as recovery without assigning an artifact ID, learning anything or changing stock. Ordinary transfers do not create rolls.

## Sun and shadows

The original capture read one frame late. The clocks show [08:15](../evidence/daylight/village485.png), [08:05](../evidence/daylight/village720.png), [12:00](../evidence/daylight/village992.png) and [16:32](../evidence/daylight/village1260.png). The last shot was incorrectly labeled as night. [See the new 21:00 capture with the street lamp lit](../evidence/afterglow/2100-lantern.png). These are fixed-time views of the same street. Sunrise, sunset and cloud cover supply the light. Blood projects upper and lower blocker heights onto visible ground in 1/1024-tile units. The shader uses animated silhouettes, traces the depth of buildings, lights facing edges and softens distant shadows. A small contact shade remains in diffuse light. This is a 2.5D ground projection with estimated heights. It does not simulate full 3D light transport or wall-to-wall shadows. Hidden surfaces and remembered actors cannot cast rays into current sight.

### Building the optional native library

From the checkout root with Blood 0.0.27 on Windows x64, run these commands before packaging. The tested Windows build includes the DLL. Other builds use the matching Python path when it is unavailable. No DLL belongs in source control.

```powershell
New-Item -ItemType Directory -Force build/blood-daylight
Push-Location tools/blood_daylight
blood test --offline
blood build --emit cdylib --release --offline -o ../../build/blood-daylight/ws_daylight.dll
Pop-Location
python -m unittest tests.test_daylight
```

## Verification

Compilation, the Blood test, 168 targeted gameplay, interface and packaging tests, 60 graphics and integration tests and a one-seed 120-day simulation passed. The in-process kernel also matched the reference for signed projections across sun and weather changes. One concurrent test run exited with a Pygame segmentation fault during a storage fixture. The same complete test group passed on rerun. A separate 33-test pass included four more cycles through the storage menu tests. Use the standard unittest entry point for multiprocessing tests so a Windows child cannot restart a graphics test wrapper.

On the RTX 4060 Ti at 1280×720 the prepared street took 19.28 ms median and 22.84 ms p95 over 70 full clock-changing redraws. The 90 resident-frame redraws took 4.82 ms median and 5.86 ms p95. At 192 blockers, median time per batch including the binding was 2.05 µs in Blood and 87.10 µs in Python. These measurements describe this scene and hardware. No full release suite or long soak was run. No save schema, geography or player data changes are required.
