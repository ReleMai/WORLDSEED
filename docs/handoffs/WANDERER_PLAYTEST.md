# Dune Court and the Wanderer playtest

[Six houses](../evidence/wanderer-playtest/houses.png) · [Gameplay footage](#gameplay-footage) · [Books and conversations](../evidence/wanderer-playtest/reading.md) · [Launch checks](#launch-checks)

## The same street before and after

![The same homes, street, guards and camera with the old and new facades](../evidence/wanderer-playtest/street-change.png)

[Full game screen](../evidence/wanderer-playtest/street.png)

The old desert atlas gave every residence the same dome. To clear space for a working door, the renderer cut across the lower floor and repeated strips of wall. It broke the arches and could leave a second lantern hanging in empty space.

The new PixelLab sheet holds 70 distinct 128 × 128 images. Six replace the old house, including five additional designs. Each of the 32 enclosed civic and work building types gets two designs. These galleries show the game renderer fitting them to five-by-five lots with a centered entrance.

| Gallery | Buildings |
| --- | --- |
| [Homes](../evidence/wanderer-playtest/houses.png) | Domed roof, wind tower, flower balcony, rooftop shade, blue awning and battlements |
| [Archive through clinic](../evidence/wanderer-playtest/civic-1.png) | Archive, armory, bakery, barn, barracks, brewery, butcher and clinic |
| [Command post through mayoral manor](../evidence/wanderer-playtest/civic-2.png) | Command post, fishery, guardhouse, inn, logging camp, market, mason yard and mayoral manor |
| [Meeting hall through shipyard](../evidence/wanderer-playtest/civic-3.png) | Meeting hall, mill, mine site, pottery, prison, school, scout lodge and shipyard |
| [Shrine through workshop](../evidence/wanderer-playtest/civic-4.png) | Shrine, smithy, stockade, tannery, treasury, watchhouse, weavery and workshop |

The building's stable ID selects the design. All six house designs occurred among the 20 residences sampled in one generated town. Neighbors can still share a design. The renderer fits the full elevation to the main wall, uses capped adobe for narrow returns, then places signs and doors against the plan. Both rendering paths use the same regional style. Doors, collision, lot boundaries, interiors, market canopies, canvas shelters and log cabins keep their existing gameplay definitions. No save migration is needed.

## Gameplay footage

The silent MP4s show the game interface and recorded timing with brief holds between takes. The GIFs use fixed crops of the same frames for comparison. The combat loops slow down the blows and omit menu pauses. There is no per-frame recentering.

| Scene | Full screen | Close views |
| --- | --- | --- |
| Four encounters | [20 seconds](../evidence/wanderer-playtest/combat.mp4) | [Rowan in lamellar, Elara in Forester](../evidence/wanderer-playtest/combat.gif) · [Rowan in Hearthside, Elara in mail](../evidence/wanderer-playtest/combat-swapped.gif) |
| Four coastal casts | [15 seconds](../evidence/wanderer-playtest/fishing.mp4) | [Both outfit pairs](../evidence/wanderer-playtest/fishing.gif) |
| Sawing, planing and weaving | [39 seconds](../evidence/wanderer-playtest/workshop.mp4) | [Edric in mail, Mara in leather](../evidence/wanderer-playtest/workshop.gif) · [Edric in Forester, Mara in mail](../evidence/wanderer-playtest/workshop-swapped.gif) |

These are scripted playtests in temporary worlds. The setups supply actors, equipment, materials and fixtures. Combat used the game's encounter screen and its actual strike, move and dodge controls against an axe wielder. Field actions ran through the simulation in the Blood preview and were recorded from the GPU framebuffer. Each take started from a separate copy. The field clips cover the east-facing action.

- **Combat.** Both Wanderers carried a sword in the right hand and a round or tower shield in the left. Neither shield crossed the head in the sampled attacks. Feet held the same baseline across 288 moving frames. The sword still looks short. At the first impact flash of the successful player hits, the nearest horizontal sprite edges were 38 screen pixels apart at 1600 × 1000, excluding effects.
- **Fishing.** Edric used a jointed rod and Mara a reed rod. All four casts caught summer flounder. In Hearthside, Mara's line briefly separates above her head as the rod comes forward. Compare her armored cast in the second half.
- **Work.** The saw action harvested a mature willow for five wood, three bark and two branches. The other commands planed boards at a workbench and wove cloth at a loom. The portable props can look like a second bench or loom next to the actual station.
- **Foot placement.** All 16 field takes showed all eight poses. In 1,334 active frames at 1280 × 800, the last dark boot row stayed at 399 and the projected actor box ended at 400. The remaining line, reach and prop issues are recorded here for follow-up. This change leaves the animation data and combat rules intact.

## Books and dialogue

[Read all 35 texts and see the conversation screens](../evidence/wanderer-playtest/reading.md). The game processed 30 lore stories and five skill tales through the reading command. Across 105 spreads at 800 × 520, every passage survived layout. The chat checks sampled 13 exchanges.

*The Tenth Oar* lets an empty bench and a penny tell the story of a lost family member. The conversation about keeping someone company works well in isolation, but a guard and a merchant gave the same answer. A second offer of food also repeats the sentence even though the relationship reward correctly pauses. At the compact size the menu shortens longer questions while the transcript preserves them.

## Launch checks

The recorded startup failure referenced a missing male Hearthside breeches sheet. The tracked sheet was already present when this playtest began. Both 768 × 864 sheets loaded in the character creator across six origins and two characters. The Blood preview started a fresh world. Blood and standard GPU both resumed disposable save copies for 26 world frames each. The Blood replay also matched the original failure time and turn. The original save and preferences retained their hashes.

The separate, older Windows installation passed its offline launcher and GPU self-checks. The installed Play and updater paths were outside these tests. No installer was replaced.

## Validation

- Compilation and 202 targeted tests passed, including five new Dune Court cases. The visual audit and the existing 2,484-case building geometry audit passed. The new tests compare all 70 designs across renderers, test interior discovery and check thresholds, clipped corners and courtyard visibility.
- A fixed street view at 1280 × 800 on a GeForce RTX 4060 Ti took 8.73 ms median and 9.53 ms at the 95th percentile over 120 warm redraws with the Blood preview. This measures that street with a stationary camera. The separate cached lookup check took 0.63 ms median for all 70 bodies together.
- The three video files decoded and all five GIFs replayed. These were targeted development checks. Full release hardening remains separate.
