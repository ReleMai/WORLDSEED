Improve WorldSeed's interior furniture placement. Investigate and fix improperly placed and overlapping furniture so furnishings are positioned appropriately and do not overlap. Have world generation account for interior furniture; consider a grid system so items are spaced out evenly.

Improve consistency among interior art assets. The washbasin is nice and detailed, but the millstone's art is much worse and does not match. Improve the millstone and other mismatched assets, using the washbasin as a positive reference.

Address the large, sparse interiors, including hallways, so they feel less empty and have more going on.

Make furniture selection fit the building's purpose rather than placing random items. For example, the mill has a bench and bookcases, although its grain and seed bin correctly contains mill-related items. Populate the mill with more functional storage, such as crates and flour sacks that hold items and can be interacted with. The existing flour sacks do not function as storage.

Improve interior lighting. The existing lighting does not reach everywhere in large interiors; make its coverage effective across those spaces.

Improve building closing and locking behavior. The player was inside the mill, then found it locked from the outside after leaving; currently the building locks magically. Before locking a building, have someone sweep through it and check that it is empty. If anyone is trespassing, kick them out, then lock the building.

Keep the inn unlocked at night. Employ two barkeepers who rotate to keep it staffed all day and all night.

Fix fast-forward so it speeds up the game itself, not just the passage of time. At 8x, NPCs still move at a regular pace.

Investigate and answer whether each market stall is intended to have a crate. Fix the crate's hitbox: it is much larger than the asset.

Review the scale of the inn's furniture, which looks very small relative to the room. Investigate and fix the apparent animation issue observed on workshop assistant Hale Reedwater in the guild tavern.

When a building needs unlocking, have its owner be the first person there to unlock it. The innkeeper could not be found and none of the rooms seemed sold; investigate and fix the room-sale issue.

Give each building separate interior generation logic suited to its type, including the kinds of rooms and their layout, instead of the same basic rooms. For an inn, use one large shared main room, perhaps a back storage room, and guest rooms upstairs.

Investigate and fix washbasins never having water. Trying to wash produces a message that water and supplies are needed.

Make the in-game message/event log text box a little bigger.

The tavern currently has two eating rooms, each with only one table and two chairs. Populate the shared main room with appropriate seating.

Improve NPC logic so NPCs actually use chairs; they appear to sit on tables instead. Fix chair assets to support multiple facing directions and table assets to support horizontal and vertical orientations.

Make bakery interiors fit their purpose: the bakery has several bookcases and a bench that feel random, and an extra room feels random even though it could make sense as a manager's room. Retrofit interiors with appropriate, distinct workstations and support multiple stations for different people. For example, consider several bakery ovens (such as three along a wall). The asset called Brick Cookstove is described as a bakery oven, so consider calling it an oven; the hearth could cook other items.

Populate the sparse bakery with floor details such as flour or wheat on the floor and flour sacks. Allow the player to scoop or pick these up; flour sacks should be inspectable, openable and pickable, with functional contents. Improve the pantry cabinet art: it currently looks like a basket.

Make workyard supply crate contents fit the building's purpose. In the bakery, include more bakery-focused supplies. Wood is fine for heating the oven, but the cracked belt and horse bridle seem out of place.

Give all furniture directional asset variants so it can face appropriately; the chest looks odd in its current orientation. This includes multiple chair facings and horizontal and vertical tables.

Investigate where money is stored. For ordinary work buildings, consider whether people's money would be kept in their homes; a lockbox with important building paperwork and some coins might also make sense. For the market, provide a lockbox somewhere for its money.

Rework the market interior to fit its purpose: the market stall inside the building makes no sense. Include a huge desk with a merchant behind it whom the player can approach and talk to.

Stock the market's supply crate with more refined materials rather than just broken items. Consider keeping stock behind a locked door the player can pick. For access, consider one locked entrance usable by keyholders or merchants and one unlocked entrance, rather than multiple unlocked ways into the back room.

Investigate and fix NPC movement or pathing issues inside buildings. Another NPC appeared to struggle to move in the market counting room; check this alongside the workshop assistant's apparent animation issue.

Let the player buy from the merchant behind the desk. The merchant's inventory should reflect physical stock in the storeroom. Show a side list of everything being bought. After the player presses Buy, have the merchant walk to the storeroom, gather the purchased items, return, and open a new dialogue to hand them to the player. The current indoor stall could not be used; it reported that it was a building fixture, not a duplicate source of goods. The building currently feels useless, and merchant Ilyra Marshhall appeared to sell random items; investigate their source while tying trade to the storeroom.

Redesign the barracks interior so its rooms have meaningful purposes and suitable furnishings rather than sparse rooms dominated by bookcases. One inspected bookcase was empty and another's contents felt useless. An upstairs room does have a bunk bed, but the barracks still needs more beds for soldiers and appropriate armor and weapon racks. Keep the locked armory locker; consider placing the hearth downstairs where soldiers cook. Address the apparent lack of furniture more generally and make NPCs actually use furnishings.

Investigate the watchhouse's role and its placement next to the barracks, which feels odd. The player found it locked and its purpose was unclear.

Investigate why NPCs do not appear to use the training field and make them use it. The player cannot use the training dummies; make them usable. Separate the archery targets and dummies into two fields rather than placing them right next to each other.

Fix fence alignment with the assets. Consider diagonal fence pieces where needed, since the fences shown do not line up.

Ensure time speed affects weather and its effects as well: at 8x, the weather did not seem to be affected. Preserve the snow accumulation, which looks nice.

Completely overhaul the road system and how roads handle each other. Create a new system in which roads are actual physical systems that are built, rather than just assets put together, so mismatched assets and weird-looking roads like the example shown do not occur.

Review and redo the weather as needed. It is snowing in spring, and the user is unsure whether that is appropriate; check the seasonal weather behavior.

Investigate why only about half of the field appears planted. The user suggests the farmers may have run out of seeds, which would be fine.

Add more descriptive text to the right-click menu, including the “Walk to this plot and tend it” option.

Make plant tending less tedious while preserving individual right-click actions. When right-clicking a plant, offer small action buttons for “Weed all plants” and “Harvest all plants.” After choosing one, let the player drag over the plants to select them. The character should automatically run to each selected plant and perform the chosen action, with time sped up during the sequence.

Redesign the entire terrain system and overhaul all biome textures. Move away from using assets on terrain like pictures layered on top of one another. Build a full terrain system where biomes merge with each other, fields merge with the surrounding biome and grass, and roads merge into the terrain.

Rework the butchery interior so it feels believable as a butchery. There is no blood or dead animals, and the butcher hooks do not make sense as presented. Investigate the cutting board and hooks, which currently feel useless, and give them meaningful uses. Review the other miscellaneous items in this building, which feel random and unusable, and make them appropriate and functional.

Improve the weaver overall. Preserve the appropriate upright loom and the linen book there. Make the cloth rolls usable and place them appropriately instead of randomly on the floor; give the yarn basket a meaningful use. Give the otherwise useless room a purpose and suitable contents; a manager's room is one possibility. Check whether the workyard supply crate's broken spinning reel and split iron ring fit the weaver, and review the extra washbasin's presence and placement.

Investigate and fix the major weaver door issue: in the upper-left corner the interior door is built on the wall and a lamp post overlaps it, while the player can move strangely into the wall edge. Also investigate the door issue seen when exiting. Fix alignment, overlap and movement as appropriate without assuming the cause.

Make container lock state clear to the player, so locked and unlocked containers are easy to distinguish. Add decoration and design to interiors and their floors; pieces of string scattered in a weaver are one possible example. Let the player set the rest duration on the corner settee instead of being limited to a fixed 30 minutes.

Fix the person-inspection menu bug: clicking sections such as Family or Relations opens a little menu even though the information already appears in the big menu. Keep the presentation consistent when navigating sections, without the redundant popup.

Review the miscellaneous outdoor workshop objects, including the water barrel, wood stockpile and chopping block. The barrel shows a cook-profession work bonus even though this is not a cooking area; check whether its placement and bonus make sense and explain what the bonus does. Make these objects' purposes clear and give the player meaningful ways to use them; check whether NPCs use them too and make their use meaningful. The chopping block initially did not appear for inspection, although "Inspect Chopping Block" was later visible, so investigate its targeting and discoverability.

Redesign the prison interior and rearrange its furniture. Make it grayer and more stone rather than wood, especially the flooring, and add a desk at the front. Preserve the sensible washbin, bed and small bench in the cell. Consider whether the room could serve as a warden's office or guard's room. Investigate why prisoners appear to stand at cell doors without moving, and give them movement and behavior in their cells. Investigate the guard's strange movement or pathing while preserving the patrolling that works well.

Review and improve the player's vision range: the warden was right in front of the player but was not visible.

Investigate the bounty-board discrepancy. A guard said "I know your face from the board. Pay up or surrender" and offered to clear a 33-copper warrant, but the player did not appear on the bounty board when checked. After dying and reloading, the guard initially did not accuse the player, but later confronted them again. Investigate the cause.

Review the guard's reaction when the player is spotted while sneaking. The guard looks at the player, which is nice, but does not otherwise interact. Preserve the looking behavior and review the rest of the reaction.

Fix confiscation on surrender. The player retained all stolen items in jail and after release. Guards should take stolen items away and put confiscated items and weapons in a prison room. On release, return the player's items but keep confiscated items. Preserve the working two-hour sentence and gate opening.

Make the straw prison pallet usable for sleep. The player could use the cell bench but could not use the prison bed to sleep.

Investigate time progression and fast-forward pacing. The user finds 1x fine and 4x okay, but 8x still feels slow. Check for a possible timing issue and adjust the pacing as appropriate.

Investigate the prisoner who has been in jail for a long time, including sentence and release behavior. If the player is friendly enough, let them ask a guard about that prisoner.

Keep confiscated items in a locked room rather than out in the open. The player should be able to lockpick the door and loot the confiscated items.

Review interior doors and add them to rooms more often, though not necessarily everywhere. The prison cells are the first interior doors the player noticed.

Investigate the NPC who stood in place all day; determine what is happening without assuming a cause.

Investigate how the guard identified the player as the thief. Later, after serving the sentence and stealing again, the journal showed no warrant and zero notoriety. Check the guard's knowledge and the state without assuming a cause.

Add more outdoor guard patrols, especially at night. The player saw no patrols; give night guards torches visible from a distance as they approach. Preserve existing prison patrols.

Add more dangerous people out at night.

Review shrine access at night: the player could not enter, and the log reported that a simple property lock blocked the door around the attempt. Check whether the access and locking behavior is intended.

The NPC who stood in place all day is Nessa Wolffield, a carpenter.

Do not save the game during combat. After the player died fighting a Briar Wight, the last save repeatedly reloaded directly into the same fight with low stamina, leaving the player feeling stuck with no chance to escape. Review death reloads to prevent this kind of loop.

Review the hitbox of the shown red-roofed house with side projections; the player had trouble moving past it.

![[Pasted image 20261231220436.png]]

Review stamina recovery while injured: after combat it seemed not to regenerate. The player suspected injuries, although stamina did rise briefly.

## Codex prompt

Rework WorldSeed using the playtest findings above. Create new, coherent systems for interiors, roads and terrain, and address the related gameplay and UI issues below. Use the detailed notes in this document for examples and qualifications; investigate uncertain observations rather than assuming their cause. Preserve the working and liked behaviors noted there.

**Interiors and objects:** Generate rooms and furnishings according to each building's purpose instead of generic, sparse layouts. Eliminate misplaced or overlapping furniture, improve scale and lighting coverage, and consider a grid for even placement. Add interior doors more often, directional furniture assets, sensible decorations and functional, inspectable storage and workstations that NPCs and players actually use. Make container lock state clear. Improve inconsistent art, using the detailed washbasin as a positive reference; improve the millstone and pantry cabinet. Fix washbasin water/usage.

**Building examples:** Populate mills with appropriate, usable storage such as crates and flour sacks, not random benches and bookcases. Give inns a large shared room, optional back storage and upstairs guest rooms; keep them open at night with two rotating barkeepers, fix room sales and give NPCs usable, correctly oriented seating. Make bakeries recognizably functional with appropriate supplies, multiple distinct workstations, ovens and interactive flour/wheat details. Rework the market around a merchant behind a large desk, purposeful stock rooms and a money lockbox. Correlate sales with physical storeroom stock: show the purchase list, have the merchant collect goods after Buy, return and hand them over in dialogue. Review the indoor stall, refined stock, pickable locked access and the suggested locked/unlocked entrances.

Redesign the barracks with useful rooms, adequate beds and armor/weapon racks, preserving the liked bunk bed and locked armory locker; consider the hearth downstairs. Investigate the watchhouse's role and placement. Make the butchery believable and its hooks, cutting board and other objects meaningful. Improve the weavery while preserving its loom and appropriate linen book: make cloth rolls and yarn basket useful, add suitable decoration, check the supply crate and washbasin placement, and fix the door built on the wall, overlapping lamp and strange corner movement. Let the player choose the settee rest duration.

**World and interactions:** Overhaul roads as physical systems that connect properly rather than mismatched assets. Redesign terrain and biome textures so biomes, fields, grass and roads merge instead of looking like layered pictures. Review seasonal weather (spring snow may be appropriate); make accelerated time affect weather while preserving snow accumulation. Investigate the partly planted field without assuming it is wrong if seeds ran out. Add descriptive right-click text and bulk Weed all / Harvest all actions with drag selection, automatic movement and accelerated time, while retaining individual actions. Fix fence alignment, considering diagonal pieces; have NPCs use the training field, make dummies usable and separate archery targets from dummies.

Review outdoor workshop objects and bonuses for relevance and clarity; give them meaningful player/NPC uses and investigate chopping-block targeting. Check whether every market stall should have a crate and fix its oversized hitbox. Review NPC pathing and animation, including the counting-room NPC and Hale Reedwater, and investigate Nessa Wolffield, the carpenter who stood still all day. Improve furniture use by NPCs. Fix the redundant small person-inspection popup; enlarge the message/event log.

**Buildings, prison and crime:** Before locking a building, have someone sweep it, remove trespassers and confirm it is empty; when unlocking is needed, the owner should be first to unlock it. Redesign the prison in gray stone with a front desk, preserving the cell washbin, bed, bench and working patrols. Investigate guard pathing, prisoners standing at doors and the long-held prisoner; let a sufficiently friendly player ask a guard about the prisoner. Make the cell pallet usable for sleep and add doors to rooms more often.

Investigate the bounty-board discrepancy, guard identification after theft and the guard's limited response to a spotted sneaker without assuming a cause. On surrender, confiscate stolen goods and weapons into a locked prison room; return the player's other items on release but retain confiscated items. Allow the player to pick the door and loot them. Preserve the working two-hour sentence and gate opening. Add visible torch-bearing outdoor patrols at night and more dangerous people out at night. Review the shrine's night access and property lock.

**Time, combat and usability:** Make fast-forward speed up the game and NPC movement, not just the clock; investigate why 8x feels slow while 1x and 4x seem fine. Do not save during combat; prevent death reloads trapping the player in the same fight. Review injured stamina recovery (it rose briefly), player vision, and the red-roofed house's hitbox. See the embedded house screenshot above; its file is C:\Users\relem\OneDrive\Documents\Skydive\WorldSeed\Pasted image 20261231220436.png.