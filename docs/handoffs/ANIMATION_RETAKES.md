# Wanderer retakes and gameplay cues

The original male and female Wanderers each keep their [96-motion catalog](HUMAN_ANIMATIONS.md#motion-catalog). Comparing the exported PixelLab frames with the previous set confirmed 32 changed clips for each character across 25 actions. All eight rod casts changed, along with the south-facing pick and fishing spear, three workshop motions and nineteen combat moves. Animals are unchanged.

![Both Wanderers cast a reed rod and a jointed rod](../evidence/human-animations/casting.gif)

## Watch the game renderer

| Scene | What to watch |
| --- | --- |
| [Duel](../evidence/human-animations/duels.gif) | Each Wanderer takes a turn attacking. The side cut, thrust and overhead cut play slowly for review. |
| [Shield](../evidence/human-animations/shield.gif) · [Swordplay](../evidence/human-animations/swordplay.gif) · [Thrust](../evidence/wanderer-kits/thrust.gif) | The sword leads from the right hand and round and tower shields follow the left. The wrist moves outward before the rim can reach the face. |
| [Sparring](../evidence/human-animations/sparring.gif) · [Other weapons](../evidence/human-animations/arms.gif) | Jab, kick, evade, recoil, axe, knife, spear, guard and finishing actions. |
| [Workshop](../evidence/human-animations/woodshop.gif) · [Stationary tools](../evidence/human-animations/benches.gif) | The southeast PixelLab takes show sawing, planing and weaving. The east view shows the articulated bench, hand plane and shuttle. |
| [Field work](../evidence/human-animations/harvest.gif) | The camera anchors to the standing pose and a common floor across the stroke. The line can travel off the edge of a tile without pulling the angler up with it. |
| [Reactions](../evidence/human-animations/reactions.gif) · [Prayer and mourning](../evidence/human-animations/devotion.gif) | Paired examples of individual gestures. In play, introductions and joining require a visible partner. Yielding, dice wins and recent deaths of nearby visible friends or kin trigger their own reactions. |

## Playback and imports

Each action atlas has 1,540 occupied 96 × 96 cells plus separate dye masks. Walking and sprinting still use the fitted sheets. The side-view encounter also loads 36 full-size 160 × 120 cells per character for an unshielded iron sword and a compatible appearance. Contact follows the new blade timing. Field sprites keep the 96 × 96 format.

The [manifest](../../worldseed/assets/player_clips.json) records field exclusions and the arena rows. Across both characters, 52 of the 64 new directional takes have compatible direct playback in the field or duel scene. Twelve use the equipment rig in play. They are both shield blocks, bashes, draws, sheathes and bow shots, plus the male parry and spear thrust. The rig also handles different equipment, clothing, custom appearances and missing facings. This keeps equipped items attached to the appropriate hands. There is no new handedness setting.

Instant gestures are transient, cancel on movement and respect reduced motion. They follow successful commands, including during paused combat. Repainting never charges a second exchange. No save or world generation format changed.

Re-export the two original characters and run `python tools/pack_player_clips.py male.zip female.zip --output .task-work/packed`. Check the manifest and both sets of clips, arena sheets and clothing masks before copying them into the game. The [source mapping](../../tools/art/player_clips.json) selects replacement groups for the jab, kick, hit and evade while keeping the older groups in PixelLab. Use `python tools/preview_player_motion.py --group Duels --output .task-work/reels` to review the encounter. The generation balance fell from 2,578.95 to 2,484.95 including retries.

## Development validation

- Compilation, 315 targeted tests and the 1,666-asset audit passed. A supplementary renderer and gameplay run passed 123 checks and skipped two unavailable EGL checks. The suites overlap.
- The software sprite and GPU texture input matched for 51,456 combinations of sex, direction, action, phase and equipment. Shield checks covered ten types in all eight directions. The mobile GIFs use the renderer and include slowed combat.
- Blood agreed with Python on 353 field facings and 2,860 phase selections. Across 100 runs the mapping median was 208.65 µs in Python and 7.20 µs in Blood, or 148.15 µs with transport.
- An eight-second 1080p Ironshore walk on an RTX 4060 Ti averaged 66.25 FPS. The 95th percentile was 18.48 ms with 44 of 531 frames over 16.67 ms. One pose request completed without fallback. Three sampled walking frames had stable feet. This was a short walking check, with combat and workshops checked separately through rendered poses and tests.
- Full campaign and release validation remain open. The [previous Fast Gate](https://github.com/ReleMai/WORLDSEED/actions/runs/53149116196) already had failures in the building, smoke, settlement, world UI and gameplay jobs.
