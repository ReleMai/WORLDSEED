# Wanderer sprites

See [Human animations](HUMAN_ANIMATIONS.md) for the 96-motion catalog and [Wanderer retakes](ANIMATION_RETAKES.md) for the current equipped previews and runtime checks. This page records the earlier starter clothing release.

![Hearthside, Forester and Watch on the male and female Wanderers](../evidence/wanderer-kits/wardrobe.gif)

[Starter walks and runs](../evidence/wanderer-kits/starters.gif) · [In-game action samples](../evidence/wanderer-kits/actions.gif) · [All motions](#motion-catalog) · [Import a layer](#import-a-layer)

## Starter sets

| Origin | Tunic | Breeches | Boots |
| --- | --- | --- | --- |
| Village · Hearthside | Teal linen, cream sleeves | Slate with knee patches | Chestnut ankle boots |
| Wilderness · Forester | Pine wrap with ochre trim | Russet riding trousers | Walnut with olive cuffs |
| Capital · Watch | Blue doublet with gold piping | Navy with gold seams | Black with brass buckles |

Each character has all nine new pieces on PixelLab. The game reads the saved clothing cut and real shirt, legs and separate foot slots. The Village default is teal for new characters. Saved dyes remain intact. Workshop and Bandit retain their apron, wrap and equipped armour over the applicable starter pieces. Night starts stay unequipped. These are presentation changes only.

## Work on the original characters

Sign in to PixelLab and open **WORLDSEED · Player sprites**. The two characters share the tags `worldseed`, `player` and `wanderer`. Each also has its own sex tag. The separate 96 px Foresters have painted clothing. Use the Wanderers for swappable items.

| Character and equipment | New animation | Source canvas | Items | Fitted to walk | Fitted to run |
| --- | --- | --- | ---: | ---: | ---: |
| [Male Wanderer](https://www.pixellab.ai/create-character/ac98c936-c18c-4055-bb23-a52536b943a8) | [Animate male](https://www.pixellab.ai/create-character/ac98c936-c18c-4055-bb23-a52536b943a8/add-animation) | 156 × 156 | 26 | 23 | 1 |
| [Female Wanderer](https://www.pixellab.ai/create-character/1ff4f8d8-3847-4f2a-9640-1f65d403dd21) | [Animate female](https://www.pixellab.ai/create-character/1ff4f8d8-3847-4f2a-9640-1f65d403dd21/add-animation) | 148 × 148 | 27 | 24 | 1 |

1. For clothing, open the character's equipment, choose one slot and describe one garment. Use the same reference icon on each character. Inspect all eight rotations, especially wrists, hems and the back.
2. For movement, open the matching group on each original. Add directions to that group to preserve its identity. Check the facing and actual tool before import.
3. Fit the chosen items to that specific animation. PixelLab animates the underlying body separately from equipment. A worn item can still lack moving frames. Check the generation estimate and select only the needed pieces. Inspect all eight directions before exporting.
4. Download the outfit ZIP with the bare frames and item layers. Keep the original character, item and animation IDs. A new site item needs an explicit game slot mapping and a tested sheet before gameplay can use it.

The quilted jerkin fits both clips on both models. The Civic doublet now covers the full walk. Walk also supports the six-piece [forester kit](PLAYER_MOTION.md), watch mail, winter coat, iron helmet, plated mining gauntlets, dune mail and town linen. The female merchant hat is fitted on PixelLab only. The three alternate hairstyles use the standing layers and follow the moving head in game.

## Motion catalog

The starter release had **46 moving actions** on PixelLab. Walk, run, crouch, stalk, guard, strike, gather and bench work had eight directions. The other 38 each had one source facing. Stand, sleep, downed and dead remain held poses. Several commands share a motion.

The following six reels show the 44 new source actions before equipment. The [other two](../evidence/wanderer-kits/starters.gif) show the outfits in the game renderer. The [highlights](../evidence/wanderer-kits/highlights.gif) sample both characters side by side.

| New PixelLab clips | Actions |
| --- | --- |
| [Movement](../evidence/wanderer-kits/movement.gif) | Crouch, stalk, swim, haul supplies |
| [Combat](../evidence/wanderer-kits/combat.gif) | Guard, aim, strike, practice, jab, kick, slash, thrust, overhead blow, bow shot, evade, recoil, cast |
| [Craft](../evidence/wanderer-kits/craft.gif) | Chop, mine, build, forge, handcraft, salvage, bench work, butcher, cook |
| [Field](../evidence/wanderer-kits/field.gif) | Gather, till, plant, water, fish by rod, spear, net or hand |
| [Daily life](../evidence/wanderer-kits/daily-life.gif) | Search, talk, read, eat, drink, treat, wait, rest |
| [Civic](../evidence/wanderer-kits/civic.gif) | Write the ledger and count coins |

### Integration handoff · 1 January 2027

- All 18 removable garments have dedicated PixelLab artwork for idle and walking. I corrected stray head, hand and leg pixels in the male Hearthside and Forester tunics on PixelLab and imported the corrected layers. In some side views the male Watch sleeves look longer during walking.
- Run and other compatible motions use the original painted bodies with separate fabric masks derived from each moving frame. These carry the outfit colors. They cannot reproduce every seam, cuff and cut. The quilted jerkin still has its dedicated sprint. Missing facings, changed facial features, unsupported equipment, cargo and residents use the articulated character or existing civic animation. The articulated player wears the same starter colors. A prop must match its required tool or weapon.
- The original source reels include both sword thrusts. Their long reach would shrink the actor by over 20 percent in a 96 px cell. The field uses the equipment rig and the [updated duel scene](../evidence/human-animations/duels.gif) now has room for full-size attacks. The source mayor gestures remain available independently of the resident renderer.
- Each new atlas has 713 frames. The decoder checks the original rotations and packs each clip by heading. Verify the generated coverage in `worldseed/assets/player_clips.json`. `preview_only` tracks excessive reach. The extra leading reference in nine-frame prop clips is skipped in play.
- The original worn equipment selections were restored and compared against both characters. The account allowance moved from 3,972.95 to 2,877.95 subscription generations. Cash credit stayed at zero.
- [Sword and shield in slow motion](../evidence/wanderer-kits/thrust.gif) shows the Watch set on both characters. The right hand holds the sword and the left holds the shield. A front-facing character's right hand appears on the viewer's left. The grip regression checks both attachments through all 192 directional thrust poses. The game has no handedness toggle. Future swaps can reuse the rig by exchanging grip roles and adapting the attack and shield arm paths. A prop baked into a source clip needs a separate hand-free motion or a compatible variant.
- Compilation, 77 targeted tests and the 1,666-asset visual audit passed. The CPU and GPU texture sources matched on 25,856 player poses covering the three starters and an armoured loadout on both models, every heading and all game phases. All eleven GIFs decoded and looped. This checks the renderer and assets. A manual campaign and full release suite remain untested.
- The [incoming Fast Gate](https://github.com/ReleMai/WORLDSEED/actions/runs/53096924063) already failed on village clearance, gift navigation, interior props, item catalogs and economy fixtures. Check the new publication against that baseline.

Rebuild from the two bare PixelLab spritesheet ZIPs. Generate the standing and walking layers from the separate outfit ZIPs using the instructions below. Check the resulting sheets and GIFs before replacing their registered copies.

```powershell
python tools/pack_player_clips.py male.zip female.zip --output .task-work/art --preview .task-work/reels --audit .task-work/art-audit.json
python tools/preview_player_motion.py --group Starters --output .task-work/reels
python tools/preview_player_motion.py --group Actions --output .task-work/reels
python tools/preview_player_motion.py --group Wardrobe --output .task-work/reels
python tools/preview_player_motion.py --group Thrust --output .task-work/reels
```

### Earlier gallery and held poses

These are reference captures from the previous build. The new clips and starter gallery above supersede them for player motion review.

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

## Earlier integration and validation

- The original player appearance can use the painted sprint with an empty kit or the quilted jerkin alone. Other equipment, altered faces, hair, skin, uniforms, loads and resident appearances retain the articulated sprint. Existing action timing, save data, item definitions and controls are unchanged.
- Female watch mail contained boots in 15 walking cells and the leggings contained them in 40. The correction preserves the cuffs. The southwest mining gauntlets now include both gloves in all eight frames. Five incomplete gloves use the matching standing glove positioned at the moving bracer. The other three use the earlier repaired game frames. All 72 uploaded frames were downloaded and compared pixel for pixel. Merchant brocade again draws over the resident's garment and under the belt.
- Original equipment selections were restored and verified on both characters. The session used 246 PixelLab subscription generations and no cash credits.
- All 11 changed sheets reproduced from the PixelLab outfit exports. Compilation, the 1,666-asset visual audit and 64 targeted tests passed. The CPU and GPU texture sources agreed for 512 poses. All eight GIFs were decoded and compared to rendered frames and timing. These checks used the live model renderer without a manual campaign or full release run.
- In a local warm-sheet comparison of 128 distinct player poses per pass, the median base sprint render fell from 236 to 21 microseconds and the jerkin-only sprint from 332 to 26 microseconds. This measures sprite construction alone. Other outfits still pay the articulated rendering cost.
- The [incoming Fast Gate on 8f47fd7](https://github.com/ReleMai/WORLDSEED/actions/runs/53094205519) already reported village clearance, gift navigation, interior prop, item catalog and economy fixture failures. These are outside the character work. Compare the publication gate with that run.

For more sprint coverage, fit the desired items to Trail run on both characters and verify each transparent layer. Prefer a dedicated fit over palette masks in `player_clips.action_frame`. Keep the articulated fallback for every unsupported combination.
