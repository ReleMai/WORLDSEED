# Second pass on clothing, training and the prison watch

## Wardrobe and gestures

PixelLab character equipment was generated directly on the male and female Wanderer models (`ac98c936-c18c-4055-bb23-a52536b943a8` and `1ff4f8d8-3847-4f2a-9640-1f65d403dd21`). Their original equipment selections were restored. No cash fallback was used. These requests used approximately 242 generations including alternatives.

- Town linen and ochre and teal mail have eight directions, a stand and eight gait poses in 96 px cells. Dreadlocks, braided buns and undercuts follow the moving head. The council doublet uses an eight-view standing plate and the existing dyed walking garment. Other cuts retain the game's fitted layers and individual trim. A worn chest no longer gets an inventory icon pasted over it.
- The gameplay camera uses eight-phase PixelLab swings on both models in ordinary and dune kit, with west mirrored from east. A recognized drill requires a guard action adjacent to a real prepared fixture. The player's practice uses the player's duelling rig and worn equipment. The GPU dummy recoils on adjacent strikes only in current sight. Static fallback rendering shows the new dummy at rest.
- Mayor writing and coin counting use the two model-specific south-facing clips. They read the actual indoor work cue. The generated action costumes keep their own sleeves and props while the actor's face, hair, headgear and skin follow the resident. No equipment or production is granted by a pose.
- Reviewed contact sheets for both builds, each direction, stride and the work clips. This was a renderer inspection, without physical keyboard play.

## Prison search

A keeper's displayed chance uses the same d20 threshold as execution. Stealth and lockpicking improve the chance, awareness makes it harder, and the chance stays between 5% and 95%. Failed attempts preserve the key. A prison watch member who sees a sneaking player can demand a search. The existing watch dialogue offers compliance, flight and resistance. A search checks local stolen-property records against actual possessions, with the cell key first. Clean pockets earn a short reprieve. Surrendering stolen goods uses normal restitution.

The optional inspection field stores a stable interior ID. Existing saves without it remain valid. The town's watch clears the pending search if the guard is gone or the prisoner and guard no longer share the floor.

## Checks

The bounded wardrobe_final run passed 104 tests in 16 modules, including new tests in tests/test_civic_actors.py and tests/test_prison_watch.py. A prepared database containing the new haircut and pending prison search passed tools/verify_save.py. The test also exercised state round-trip and a successful return with a legitimately owned spare key.

## Outdoor monster alarms

Combat collects local hostile attackers and active pursuit, charge and flank threats. Each eligible observer reacts to the nearest threat in line of sight, with stable IDs breaking ties and a limit of sixteen actors and two calls per encounter update. The watch can investigate a civilian's reported position without assigning player guilt. A responder can retreat, approach or strike. Guardians use the weapon actually equipped and carried when eligible. Blows use ordinary wounds and death handling, with one strike per turn. Visible calls use the existing listening and speech path. Unobserved strikes and deaths stay out of the player's combat history and messages.

The existing fixed actor tick advances a responder over prepared, legal terrain toward or away from the last sighting for up to four minutes. The routine task remains in place. A dead or absent creature ends the response. Witness memory uses the existing forty-record limit, with verifier checks for response, timestamps, subject and position. No new world version or save schema was introduced.

The bounded alarm_final2 run passed 100 tests in nine modules, including six new tests in tests/test_beast_alarm.py. The prepared Ash Hound encounter exercised the actual AI update, speech, a farmer's retreat, watch movement, pike wounds, hidden kills, blocked views, one strike against a pack, state round-trip and invalid alarm rejection. A separate encounter database passed tools/verify_save.py. During the party regression run, a terminal without a real cancel flag could interrupt walking. The walk now tests the explicit field cancel flag. Both cancellation and focus loss are covered. Counts overlap the wardrobe suite. These were local targeted checks.

## Hourly resident and crop updates

The Blood adapter now groups up to 128 residents per worker request. The worker calls the existing 23-word society energy kernel once per unique input. It validates the results before applying any of them. Projecting the body on a copy keeps meals, inventory and other effects in their original order. A resident whose inputs change before their turn gets a fresh calculation. Invalid replies fall back to Python. The crop adapter decodes each distinct result once and preserves each field's owner and soil state. The native binary interface and save format are unchanged.

The bounded hour-tests run passed 54 tests, including four new resident tests and an interleaved crop ownership check. Eight 240-minute trials on separate SQLite copies of Ironshore matched Python state after excluding the offline wall clock. They included the native verification mode. Worker requests for resident metabolism fell from 140 to 4 over four hour crossings.

A separate comparison used six fresh processes, alternating the earlier scalar resident and crop adapters with the updated ones. Across twelve hour crossings per version at 8× speed, median driver time fell from 16.221 to 14.247 ms and mean time from 15.783 to 14.274 ms. The highest updated sample still took 21.154 ms. These timings cover simulation only. Reusing multiple games in one process also showed occasional Python garbage collection pauses. In an isolated comparison of 410 plots in thirteen groups, median crop update time fell from 0.587 to 0.388 ms over 25 paired runs, excluding weather and input preparation.
