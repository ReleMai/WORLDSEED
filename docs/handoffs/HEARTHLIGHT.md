# Hearthlight and night hunters

[Watch the 25-second playtest](../evidence/hearthlight/nightfall.mp4) · [Open all five clips and four stills](../Gallery/hearthlight.md)

## At the threshold

When a resident comes home after dark, visible panes throw warm pools onto clear ground. A moving silhouette interrupts its own beam. Doors cast a separate beam facing the actual landing, including side and rear entrances. Closing the leaf removes the light. The renderer uses the current sight mask, the existing occupancy index and door animation, with up to 16 openings and eight independent moving lights. These are visual effects. They do not disclose rooms or extend discovery.

[Watch the doorway](../evidence/hearthlight/windows.gif) · [See the torch run](../evidence/hearthlight/sprint.gif)

## Keeping a fire

Open **Enter → Survival** with a free off hand to light a torch. It uses one wood and one brush and lasts 90 game minutes. Shift plus movement increases the flicker while sprinting. The timer continues if the torch is temporarily hidden by equipment or an interior.

Stand beside a campfire, forge, stone hearth or bakery oven and right-click it or use **Enter → Survival**. One wood adds up to 120 minutes, with a six-hour maximum. The nearby meter shows remaining fuel, wet conditions, coals or a cold bed. A fire loses its usable heat at zero, glows for another 12 game minutes and goes dark. A wet fire cannot be relit until conditions permit. Settlements maintain their public fixtures. Wildfire still uses the environment fuel and spread rules. A dry wildfire's final coals are a transient visual effect.

The new optional save fields are expiry minutes. Older buildable fire stations receive one full load at the saved clock, and loading again preserves the remaining time. No geography versions changed.

Working fixtures use a visible worker, a player crafting gesture or an active processing job. The loom shuttle, rotating mill handle, hide movement, wood chips, metal sparks and vapor stop when work ends. These effects grant no production.

[Watch the burn and relight](../evidence/hearthlight/fire.gif) · [See the loom](../evidence/hearthlight/weave.gif)

## Beyond the village

The existing two visitor slots and sunrise cleanup remain. The opening encounter retains the Ash Hound and Briar Wight. On later nights, the seed, night and habitat family can select a **Rime Tusk**, a heavy charging boar, or a **Lantern Widow**, a quick solitary hunter. Neither has edible remains. Their attacks and salvage use the species catalog.

Placement excludes active plan bounds and occupied settlement cells, including passable streets, parcels and open gaps. In town a bounded search samples already prepared ground outside the perimeter. An obstructed or unprepared perimeter can leave slots empty. Outlying visitors begin without a target inside town. Normal movement and combat can bring them closer. This does not relocate existing monsters or change ordinary animal spawning.

All four hunters have eye landmarks for their animated poses. Hidden, sleeping, dead and rear-facing eyes do not emit. The new creatures have original articulated plates with five drawn directions, three mirrored directions, walking and attack cycles. Rebuild the new plates with `python tools/paint_wildlife.py rime_tusk lantern_widow`.

[Watch both encounters](../evidence/hearthlight/monsters.gif) · [See the newcomers](../evidence/hearthlight/hunters.png)

## Evidence and checks

The Windows OpenGL capture uses isolated village and forest test saves in the game loop. It stages the resident and pedestrian, uses movement and torch commands, compresses six hours of fuel time, relights the station, crafts woven cloth and advances combat with wait commands. Each pair first spawned outside the village and was then positioned in the clearing for the close-up. The clip is silent. No player save was used for recording.

At 1280 × 720 on the RTX 4060 Ti, 70 village redraws measured 10.51 ms median and 11.19 ms p95. Ninety intermediate frames measured 2.76 ms median and 3.31 ms p95, including a GPU finish. A batch of 4,096 fuel samples took 0.334 ms through the Blood adapter and 0.679 ms through the Python reference with identical results. These are local measurements in a prepared scene.

Validation covers compilation, the visual catalog, Blood and Python fuel parity, original and new wildlife strips, occupancy, independent shadows, four doorway directions, weather, motion, fuel and save state, and a one-seed 120-day smoke simulation. Full release testing remains separate.

The original Windows capture build was `777f17d`. A test copy of an older save opened, advanced two minutes and saved. A separate reload preserved the fire and torch expiry times. All six player save files were unchanged. The live scene test checks for a projected intensity of 48 with 50 of 80 fuel and 68 at full fuel. It also verifies that the original fire keeps its simulation intensity of 68 and each captured frame keeps its own fuel reading.

### Torch and perimeter checks

Near the map origin, a lit hand torch could hide actors and fires because remaining fuel overwrote the left edge of the camera query. The renderer now keeps the two values separate. A regression at (9, 9) checks the same visible monster and fire at 90, 45, one and zero minutes of torch fuel. It reproduced the missing monster at 90 and 45 minutes before the fix.

Across six isolated village plans, 144 nighttime placement checks sampled a central street, the inside edge and a field just outside. All 190 visitors spawned outside village bounds and off settlement cells. All four species appeared. No visitors remained at midday. These were placement checks with a controlled clock, separate from the one-year simulation.
