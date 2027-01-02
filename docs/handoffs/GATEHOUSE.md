# The watch, the inn and the workbench

1 January 2027 · Windows GPU playtest · based on 604e9e0

## Watch the street

[Watch with sound](../evidence/gatehouse/watch.mp4) · [Silent loop](../evidence/gatehouse/watch.gif) · [Gallery](../Gallery/gatehouse.md)

The test starts at 9 PM in the reference village. A Rime Tusk is already on the street. Two watch members have pikes, a farmer and a carpenter share a home and its front door starts unlocked. The recorder advances normal actions and waits, drawing 28 frames per beat. The monster loses health from 43 to 29 to 3. At 9:02 the carpenter gets through and locks the door. At 9:03 the watch kills the beast. The farmer is inside by 9:04 and the door is locked. The clip uses real rendered play and a separately mixed soundtrack. It tests a street encounter. Natural spawning and the entire walk from the wilds are outside this recording.

The alert uses local witness memories, movement, assigned homes and the actual property lock. A damaged lock stays damaged. Hearing reads recent movement in local buckets. Listening extends the radius from 9 to 21 tiles, with a wall penalty indoors. Brief direction hints disclose no identity. See tests/test_gatehouse.py for the fixture and regression checks.

## Review art

[Open the offline checklist](../evidence/gatehouse/review.html) in a browser. Filter the list, select images individually or by visible category, then save the list as text. [Plain index](../evidence/gatehouse/index.tsv)

- [Menu sheet](../evidence/gatehouse/menus.png) has 44 rendered screens and 165 additional route labels. These labels include submenus and alternate presentations, and do not imply that every possible game state has a screenshot.
- [Furniture sheet](../evidence/gatehouse/furniture.png) has 240 art files and 89 fitted in-game views. These include alternative sprites for the same object.
- [Scenario art](../evidence/gatehouse/scenarios.png) has five starts and five workshop trades. PixelLab also supplied the frames for setup, appearance and world loading, and six light fittings. The existing character sprites are unchanged.
- [World setup](../evidence/gatehouse/setup.png) and [training](../evidence/gatehouse/training.png) use custom headings. Nine templates can be cleared or edited across the current skill catalog. The arrival panel samples the actual terrain prepared by the worker. It never requests more world generation to draw the preview.

## In town

[Room plans](../evidence/gatehouse/rooms.png) · [Village offers](../evidence/gatehouse/deeds.png) · [Kitchen](../evidence/gatehouse/inn.png)

The conversation starts with topic tabs and a return path. Inn rentals are separate from the counter. Choose a guest room on the plan and confirm a 1, 3 or 7 night quote. Residence and business offers use the village plan. Green marks an owned property. The atlas marks purchased homes. Stock, prices, availability and who will trade still depend on the individual and the actual property.

Threshold art stays anchored across changes of room. Partial sight of the sill admits the door. Objects entering sight ease in, and dark rooms retain shorter reach. Lamps use room-specific art and the existing light source. The six fittings are visual variants of lamp stands rather than six separately buildable items. Hearth sources participate in illumination. North-facing windows in eligible rooms show prepared exterior ground and roads on clear rays. They do not show outdoor actors or the full outdoor scene. The exterior clock continues to run. Narrow desert wings use lower walls. Review additional biomes and unusual plans in play.

## In the field

[Working at the forge](../evidence/gatehouse/work.png)

Discovery records ideas and requirements while retaining samples. The matching station can be selected automatically. Actual crafting uses the selected pace and minimizes the panel. In the GPU test the first minute passed at 1×, then the tester clicked 8×. A 32-minute shield finished in 8.04 seconds. The salvage icons mark groups to keep during bulk dismantling. Inventory protection applies to all copies of the chosen item ID for dropping or dismantling. Old saves default to an empty protected_stacks list. Schema and geography versions are unchanged.

The journal has faction standings under World. Books turn pages, movement modes toggle, container notices say Looted and the HUD shows a civil clock and time left in custody. Surrender ends an NPC encounter. Watch custody needs an available cell. With a health advantage against one NPC, parley can lead straight to dialogue.

## Sound and verification

Sound supplied the original score, environmental and interaction sounds, monster calls and two voices for short acknowledgements and warnings. The 20 tracks total about 17 minutes 45 seconds. They cover the title, five travel tracks, three interiors, two tavern pieces, two fishing pieces, three caves and four fights. Spoken cues supplement the written dialogue. Tests decoded the files and exercised cue changes with an SDL test driver. No physical speaker check was performed.

The Windows OpenGL recording on an RTX 4060 Ti measured 15.23 ms median and 17.00 ms p95 across 252 frames including capture. A 64-row hearing call in Blood took 0.38 μs with prepared buffers. Passing Python objects including packing took 7.57 μs compared with 3.87 μs for the Python reference. Do not infer a speedup from the kernel alone. The fallback preserves the same decisions.

Compile, targeted gameplay, crafting, rendering, native GPU, UI and sound regressions passed, as did the offline Blood tests, one seed for one simulation year and verify_save against an isolated rehearsal save. These are development checks. Full release discovery, long soaks, all layout combinations and every conditional dialogue path remain unmeasured.

### Window-edge correction

The first remote UI check found a covered inventory button sharing the pointer area of a popup row. The popup now masks the covered actions and consumes clicks on the gaps between its buttons. Drop, Protect and the space between them have separate hit tests. The 81 focused interaction and integration tests passed locally, including the original edge-click check.

In a separate 10 PM perimeter trial, an Ash Hound and a Briar Wight spawned beyond the settlement bounds and stayed outside for the next 12 minutes. The indoor shelter and street combat clip above used the controlled encounter. These runs do not establish a natural entry rate.
