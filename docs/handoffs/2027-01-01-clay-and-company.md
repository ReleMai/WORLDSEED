# Clay and company · 2027-01-01

[Illustrated play notes](../Gallery/clay.md) · [Gallery](../Gallery/README.md)

## Starting a village

New settlement plans use version 26. The entrance policy and market reservation belong to the planner. Village starts prefer walkable ground three cells outside a gate and fall back to a gateway or street when necessary. Supported banks near a settlement can carry a short bridge on the existing route. The new selection applies within 64 approach steps, up to 16 wet cells. Established crossing contracts remain in force. Ferries carry visible freight on longer crossings. Caravan travel follows admitted cells and bends with timing derived from the next movement boundary.

Shell walls have physical bases at the feet and separate facade depth above. Physical room walls, fixture footprints and protected routes govern movement. The GPU draws the facades, fixes annex overlaps and follows the player on the occupied floor. Nearby terrain through a window still obeys sight. Earlier settlement plans keep existing door identities, including second entrances. Saved rooms keep possessions and walls. New fittings need free space. Use a fresh village to assess the new layout.

Four ground floor variants per workplace and twenty for homes vary room balance, circulation and household program. Pottery, brewery and clinic receive specialist equipment, storage and supplies. Clinic shifts use existing healer positions, split into doctors and nurses when suitable people are available. Staff use supplies on NPC patients. Players can rest in free hospital beds. PixelLab supplied eight static furniture illustrations and seventeen item icons. The furnishing views are single-angle. The innkeeper and medical clothing move on the resident rig.

## Playing

* Right-click a visible gatherable such as a clay bank. Choose the gathering icon and drag over mature nodes. Each order rechecks visibility and tools. The atlas records buildings and discovered boards, including future board pieces. Revisit older sites to record newly supported notices.
* The loading survey paints the first rings before local chunk data arrives. Footstep sampling distinguishes sand, gravel, wet ground and snow. Clear daylight sight is longer, with night and weather still limiting current vision.
* A HUD selection interrupts the crafting timer, preserves work and routes the click once. Resume the paused craft after browsing. Attributes and Combat are four leaves apart in the book animation.
* Use Sneak and guide one object through the chest opening to the bag. Each roll includes up to six stock entries and loose clutter. Lifting capacity, motion, bump noise and tremor use mass, volume, Strength, Dexterity, Stealing and its talents. Clatter can attract an investigation. The existing commands still own theft and detection.
* At a wheel select a pattern, adjust speed, cutter angle and moisture, and trace the profile. Right-click the kiln to fire the one piece carried on the bat. Quality and firing skill affect cracking. Throwing and firing grant experience. A nearby understood potter lesson also grants practice. Town population and resource specialization influence the worker's skill. Production uses the settlement workshop and goods ledger.
* Expertise thresholds are 0, 3, 9, 20 and 36 for Shabby, Common, Great, Amazing and Pristine. Successes count by output item. Graded recipes and assemblies receive three quality points per tier, wheel work four. Ungraded stacks have practice without a quality field. Additive save fields default to empty. No geography migration.
* Current room, partitions, distance up to 2.4 metres, hour, body temperature, needs and heard speech drive the new moodlets. Guests can buy actual meals and drinks. Speech is positioned from the visible speaker. Seat direction follows the table. A walking guest's eight-phase gait now follows distance and corners for the whole step. The former short animation ended after 140 ms of a 1.5 s interval.

## Verification

* Targeted tests cover planning, crossing and freight, building collision and entrances, atlas memory, workrooms, clinical staffing, stock conservation, terrain sounds, book navigation, timer dispatch, talk, moods, wheel controls and save validation. The integrated run passed 42 tests. Another 76 passed after correcting seated depth. The suites overlap.
* Checked 58 entries and 58 exits with a private save copy. Five generated town styles started three cells beyond gates. A one-seed 120-day smoke run covered two settlements and 61 arrivals with zero reported errors.
* Scripted pointer play produced an 81/100 reed cup, consumed one clay and fired it. The save verifier accepted a pending vessel. Tested 60 chest rolls for routes and sent one actual mouse sequence to a monitored theft command boundary. All 11 craft timer HUD targets dispatched once.
* A staged NVIDIA WGL inn rendered seven diners. A one-metre walk across 46 sampled times used seven distinct textures without reversing position. At 1440 × 900 three moving room samples took median 10.7, 12.0 and 20.8 ms excluding display swap. Hidden-window presentation added 56–70 ms per swap. These are diagnostics, not a foreground frame-rate claim.
* Some large Python runs crashed intermittently in the interpreter. Isolated reruns passed, including a process-affinity-limited UI check. The cause is unconfirmed. Full release testing, continuous foreground performance and a complete live caravan trip remain unverified.

## Integration corrections

GitHub checks on 00a75cc exposed missing catalog updates and regressions in startup, visibility, furniture, atlas inspection and workyards. The rebuilt item atlas and its source manifest reproduce all 811 icons. Native preview creation accepts v26. Clear-day range grows only for prepared v25 and later settlement worlds. Unprepared and earlier worlds retain their old sight radius. Job boards come from observed postings without looking up live door cells. A viewer under a hidden roof remains visible without revealing the ground or other actors. The pottery shelf and jar cluster have distinct cutouts.

The planner previously attached the yard gate, fence and connecting street to the second entrance. New shops now plan those without opening the rear wall. The repaired smithy has a single exterior door and a street-connected yard gate. Fifteen synthetic v26 settlement audits passed. Overlapping targeted reruns passed for yard and access (25), villages and building art (38), visibility and homesteads (71), journal, atlas and preview (35), native graphics and reference sight (48), and diagnostics and assets (52).

## Portrait compatibility and final checks

On 49981c4, the later portrait test reached the saved v1 healer fixtures and found that service collars changed their pixels. V1 portrait composition now skips automatic service clothing while retaining equipped livery. The moving figures and modern portraits use the current occupation. The original three pixel hashes and 49 tests covering portraits, clothing and character art passed.

Additional checks after the workyard correction covered 36 building kinds, 160 layout variants, 669 doorway clearance zones and 2,754 fittings on a fixed test shell. All entries and approaches were clear. In a controlled freight test both the bridge and ferry legs moved forward without a stationary or reversed sample across 2,190 positions per crossing at normal speed. This exercised the economy, road trace, wagon formation and interpolation using synthetic banks.
