# Wanderer sprites

![Both Wanderers walking in the Civic doublet and quilted jerkin, then running](../evidence/wanderers/wanderers.gif)

[Watch the 15-second highlights](../evidence/wanderers/highlights.gif) · [Motion catalog](#motion-catalog) · [Import a layer](#import-a-layer)

## Work on the original characters

Sign in to PixelLab and open **WORLDSEED · Player sprites**. The two characters share the tags `worldseed`, `player` and `wanderer`. Each also has its own sex tag. The separate 96 px Foresters have painted clothing. Use the Wanderers for swappable items.

| Character and equipment | New animation | Source canvas | Items | Fitted to walk | Fitted to run |
| --- | --- | --- | ---: | ---: | ---: |
| [Male Wanderer](https://www.pixellab.ai/create-character/ac98c936-c18c-4055-bb23-a52536b943a8) | [Animate male](https://www.pixellab.ai/create-character/ac98c936-c18c-4055-bb23-a52536b943a8/add-animation) | 156 × 156 | 17 | 14 | 1 |
| [Female Wanderer](https://www.pixellab.ai/create-character/1ff4f8d8-3847-4f2a-9640-1f65d403dd21) | [Animate female](https://www.pixellab.ai/create-character/1ff4f8d8-3847-4f2a-9640-1f65d403dd21/add-animation) | 148 × 148 | 18 | 15 | 1 |

1. For clothing, open the character's equipment, choose one slot and describe one garment. Use the same reference icon on each character. Inspect all eight rotations, especially wrists, hems and the back.
2. For movement, add a named clip directly to each original. Both currently have **Trail walk** and **Trail run**, each with eight directions and eight frames per direction. Idle is the set of eight standing rotations. One clip has 64 frames per character.
3. Fit the chosen items to that specific animation. PixelLab animates the underlying body separately from equipment. A worn item can still lack moving frames. Check the generation estimate and select only the needed pieces. Inspect all eight directions before exporting.
4. Download the outfit ZIP with the bare frames and item layers. Keep the original character, item and animation IDs. A new site item needs an explicit game slot mapping and a tested sheet before gameplay can use it.

The quilted jerkin fits both clips on both models. The Civic doublet now covers the full walk. Walk also supports the six-piece [forester kit](PLAYER_MOTION.md), watch mail, winter coat, iron helmet, plated mining gauntlets, dune mail and town linen. The female merchant hat is fitted on PixelLab only. The three alternate hairstyles use the standing layers and follow the moving head in game.

## Motion catalog

The game has **46 moving actions and four held poses** across the two human models. These are renderer actions. Several commands share a motion, and some motions belong to residents. Only Trail walk and Trail run are editable animation groups on these two PixelLab records.

| Play both models | Actions in the loop |
| --- | --- |
| [Movement](../evidence/wanderers/movement.gif) | Stand (held), walk in eight directions, sprint, crouch, stalk, swim and carry |
| [Combat](../evidence/wanderers/combat.gif) | Guard, aim, strike, practice swing, jab, kick, swing, thrust, overhead blow, bow shot, evade, take a hit and cast a spell |
| [Craft](../evidence/wanderers/craft.gif) | Chop, mine, build, forge, craft by hand, salvage, work, cut and cook |
| [Field](../evidence/wanderers/field.gif) | Gather, till, plant, water, fish with a rod, spear fish, cast a net and catch fish by hand |
| [Daily life](../evidence/wanderers/daily-life.gif) | Search, talk, read, eat, drink, treat a wound, wait and rest. Sleep, downed and dead are held poses |
| [Civic](../evidence/wanderers/civic.gif) | Mayor writing and counting coins. Two additional resident examples show the practice swing in ordinary and dune kit |

The game drives strides by distance. The loops use fixed playback speeds for side-by-side comparison and repeat short gestures. Player practice samples the duel swing. The [resident gestures](SECOND_COSTUMES.md) use their existing painted facings. The two mayor clips face south. Other work and combat gestures keep their moving joints and implements.

## Import a layer

Run from the repository root. Use a staging path and inspect the resulting PNG before replacing a registered sheet. A name can be replaced by the exact item or animation group ID.

```powershell
python tools/import_player_outfit.py male-outfit.zip male_quilted_jerkin.png --sex male --item "Quilted jerkin"
python tools/import_player_outfit.py female-outfit.zip female_run_body.png --sex female --animation "Trail run"
python tools/import_player_outfit.py female-outfit.zip female_run_quilted_jerkin.png --sex female --animation "Trail run" --item "Quilted jerkin"
python tools/import_player_outfit.py female-outfit.zip female_bottoms.png --sex female --item "leather leggings" --fit-tall
python tools/preview_player_motion.py --output .task-work/player-studio/preview
```

The importer reads the archive in place and checks the original rotations. Walk imports also compare every bare stride against the approved body. Missing directions, inconsistent lengths, unfitted items, blank frames, clipped artwork and mismatched bodies fail before output. Columns are S, SE, E, NE, N, NW, W, SW. All cells are 96 × 96 with a shared center and foot line. A walking sheet is 768 × 864 with standing first. A separate eight-frame clip is 768 × 768 starting at phase zero.

For the 97–98 px walking poses, use `--fit-tall` to reproduce the earlier body fit on forester leggings, watch mail and plated gauntlets. The doublet and jerkin use the default sole-relative walk crop. Separate animations always fit body and clothing together.

## Integration and validation

- The original player appearance can use the painted sprint with an empty kit or the quilted jerkin alone. Other equipment, altered faces, hair, skin, uniforms, loads and resident appearances retain the articulated sprint. Existing action timing, save data, item definitions and controls are unchanged.
- Female watch mail contained boots in 15 walking cells and the leggings contained them in 40. The correction preserves the cuffs. The southwest mining gauntlets now include both gloves in all eight frames. Five incomplete gloves use the matching standing glove positioned at the moving bracer. The other three use the earlier repaired game frames. All 72 uploaded frames were downloaded and compared pixel for pixel. Merchant brocade again draws over the resident's garment and under the belt.
- Original equipment selections were restored and verified on both characters. The session used 246 PixelLab subscription generations and no cash credits.
- All 11 changed sheets reproduced from the PixelLab outfit exports. Compilation, the 1,666-asset visual audit and 64 targeted tests passed. The CPU and GPU texture sources agreed for 512 poses. All eight GIFs were decoded and compared to rendered frames and timing. These checks used the live model renderer without a manual campaign or full release run.
- In a local warm-sheet comparison of 128 distinct player poses per pass, the median base sprint render fell from 236 to 21 microseconds and the jerkin-only sprint from 332 to 26 microseconds. This measures sprite construction alone. Other outfits still pay the articulated rendering cost.
- The [incoming Fast Gate on 8f47fd7](https://github.com/ReleMai/WORLDSEED/actions/runs/53094205519) already reported village clearance, gift navigation, interior prop, item catalog and economy fixture failures. These are outside the character work. Compare the publication gate with that run.

For more sprint coverage, fit the desired items to Trail run on both characters, verify each transparent layer, then expand the eligible equipment combinations in `Wardrobe.trail_run`. Keep the articulated fallback for every unsupported combination.
