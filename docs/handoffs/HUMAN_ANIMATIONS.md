# Human animations · Phases 1 and 2

See [Wanderer retakes](ANIMATION_RETAKES.md) for the current combat, work, fishing and social gestures, atlas counts and implementation checks. This page preserves the first two phases and the motion catalog. The GIFs use the current renderer.

The original [male Wanderer](https://www.pixellab.ai/create-character/ac98c936-c18c-4055-bb23-a52536b943a8) and [female Wanderer](https://www.pixellab.ai/create-character/1ff4f8d8-3847-4f2a-9640-1f65d403dd21) each have **96 moving actions** in PixelLab. This update adds 50 per character to the [original 46](WANDERER_SPRITES.md#motion-catalog). Idle, asleep, unconscious and dead are held poses. The animal artwork and behavior are unchanged.

![Mining, chopping, rod fishing and spear fishing on both characters](../evidence/human-animations/harvest.gif)

## Motion catalog

The following reels use the game renderer. They show the same pose on both player models, including examples of actions normally performed by residents. Short attacks and falls are slowed for inspection. [Prayer and mourning](../evidence/human-animations/devotion.gif) and [knockout, recovery and death](../evidence/human-animations/falls.gif) have short mobile cuts.

| New actions | Motions |
| --- | --- |
| [Recovery and wounds](../evidence/human-animations/recovery.gif) | Fatal fall, get up, collapse, limp, crawl, hold a wound, shiver, lie down, wake, stagger |
| [Husbandry](../evidence/human-animations/husbandry.gif) | Brush, feed, water, lead, milk, shear |
| [Workshop and care](../evidence/human-animations/workshop.gif) | Saw, plane, weave, sew, scrape hide, grind grain, pour metal, brew, pump, survey rock, bandage |
| [Community and faith](../evidence/human-animations/community.gif) | Pray, kneel, sit, write, trade, mourn, warm hands, eat a meal, wave, shake hands, plead, celebrate |
| [Weapons and defense](../evidence/human-animations/arms.gif) | Shield bash, shield block, parry, brace, dodge, draw, sheathe, axe strike, spear thrust, knife stab, finishing blow |

The [source list](../../tools/art/player_clips.json) pairs 94 actions with PixelLab group names and preferred directions. Walking and running use their separate fitted sheets. Each character has 201 source clips. Fifteen actions cover eight directions each and the remaining 81 have one source direction each. The complete sets are walk, run, low walk, stalk, guard, strike, gather, bench work, mine, chop, rod fishing, spear fishing, limp, fall in battle and get back up.

## Original playback in phases 1 and 2

- Each new action atlas has 1,552 frames in 96 × 96 cells on a 1,536 × 9,312 sheet. Separate masks apply shirt, trousers and footwear dyes. The shirt mask follows a body lying on its side. The three starter sets work through color layers and fitted equipment or the articulated figure. There is no new per-item PixelLab fitting for every motion.
- A matching readied weapon or held tool now accepts the command's implement. A different tool, custom appearance, shield, armor or missing direction uses the articulated figure. The character's right hand leads the weapon, the left carries a shield and two-handed tools share a shaft. The game never mirrors the body to invent a missing angle.
- Each character has six source clips reserved for review. The two extended thrusts exceed the safe span. Shield bash, shield block, draw and sheathe use the actual equipment because the painted takes include fixed props or changing grips. The [manifest](../../worldseed/assets/player_clips.json) records these exclusions.
- Collapse holds the final pose until recovery. The recovery starts from the knees. Death stays down. Long rests include lying down and waking. Reduced motion bypasses the transitions. The presentation uses existing leg impairment at 25 for a limp and 50 for crawling without changing movement speed or injuries.
- Visible workers use their active station or task. A supplied livestock visit can show milking or shearing only with a visible eligible animal. Worship uses prayer. The existing magical ritual keeps casting. Pleading, mourning and celebration are available to the renderer and gallery, with no new simulation events to cause them. Commands without a visible action timer may resolve without showing their gesture.

## Original validation and handoff

PixelLab usage went from 2,877.95 to 2,578.95 subscription generations, including retries. Re-export both original character sheets, then follow the [packing workflow](WANDERER_SPRITES.md#motion-catalog). The packer validates the character IDs and source cells. To reproduce a reel, run `python tools/preview_player_motion.py --group Harvest --output .task-work/preview`. Other group names are Falls, Devotion, Recovery, Husbandry, Workshop, Community and Arms.

The [Blood preview](BLOOD_ENGINE.md) uses one startup call to `ws_poses_v1`. Rebuild the [local library](BLOOD_TERRAIN.md) before using the updated preview on another machine. The standard game prepares the same lookup in Python. Neither path calls the worker per sprite or advances the game clock.

| Check | Observation |
| --- | --- |
| Local checks | Compilation, 216 targeted Python tests and the 1,666-asset visual audit passed. These include selected implements, grip order, pose continuity, reduced motion, encounter results and checkpoint reloads. |
| Frame parity | All 358 playable atlas facings and 2,920 phase selections matched Python. The Blood suite passed 110 tests. |
| Atlas benchmark | Median of 100 runs, 211.4 µs for Python mapping and 7.1 µs in Blood. With worker transport the Blood path took 131.35 µs. Shared table validation and construction took 475.95 µs. Run `python tools/bench_blood_poses.py` with the built library. |
| Repeated redraws | Reusing actor and shadow materials for 32 visible workers took 116.75 µs versus 988.55 µs before. All 750 command lists matched for 1, 12 and 32 workers. |
| Live walking | Three eight-second 1080p Ironshore walks on an RTX 4060 Ti ran at 64.83, 67.80 and 66.25 FPS, with 151 of 1,592 frames above 16.67 ms. The earlier baseline was 67.45 FPS. No consistent whole-frame improvement was measured. Each walk used one Blood pose request with zero fallbacks. |
| Art | Compared software pixels with GPU texture input for 51,456 poses across two characters, eight headings, three starter sets and an armored loadout. All eight GIFs decode and loop. |

The checks cover renderer behavior and local development tests. A complete campaign and full release validation remain outstanding. The [baseline Fast Gate](https://github.com/ReleMai/WORLDSEED/actions/runs/53101090146) had failures in item catalogs, village clearance, routine transactions, interior props and conversation integration before this work.
