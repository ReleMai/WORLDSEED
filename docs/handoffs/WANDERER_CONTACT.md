# Wanderer contact and the writing desk

[Compare the hits](../evidence/wanderer-contact/impact.png) · [Read the six books, orders and conversations](../evidence/wanderer-contact/reading.md) · [Writing prompts](../evidence/wanderer-contact/prompts.md)

## Gameplay recordings

The Blood client ran four encounters and sixteen field actions on disposable copies of the same save. The test set up equipment, materials and adjacent work sites. It clicked through the encounter panel and sent the field commands through the game. The silent MP4s show the full display with short holds between takes. The GIFs pair fixed crops of the two runs and slow the duels for inspection.

| Action | Close view | Full screen |
| --- | --- | --- |
| Sword and shield against Garran's axe | [Rowan in lamellar and Elara in Forester clothing](../evidence/wanderer-contact/combat.gif) · [Rowan in Hearthside and Elara in mail](../evidence/wanderer-contact/combat-swapped.gif) | [20 seconds](../evidence/wanderer-contact/combat.mp4) |
| Jointed and reed rods | [Edric in Forester and leather, Mara in Hearthside and mail](../evidence/wanderer-contact/fishing.gif) | [15 seconds](../evidence/wanderer-contact/fishing.mp4) |
| Sawing willow, planing boards and weaving cloth | [Edric in mail and Mara in leather](../evidence/wanderer-contact/workshop.gif) · [Edric in Forester and Mara in mail](../evidence/wanderer-contact/workshop-swapped.gif) | [39 seconds](../evidence/wanderer-contact/workshop.mp4) |

![The old and new sword strikes at the same instant](../evidence/wanderer-contact/impact.png)

## What changed

- The duel renderer measures the opaque silhouette at the weapon tip's height. It brings the tip to the target, places the spark there and delays recoil until contact. At 1600 × 1000 the old sword strikes stopped 85–87 screen pixels short on that row. All four sword hits and all four counterattacks now overlap by 4–5 pixels. The recorded misses stayed clear. Damage and hit rolls are unchanged.
- A [separate grip demonstration](../evidence/wanderer-contact/grips.gif) shows how the weapon art turns around the hand. The renderer accounts for the handle in each supported icon and mirrors the edge for the stance before rotating the wrist. Unlisted art assumes the usual lower-left grip. Four axe directions with inconsistent painted grips now use the articulated tool.
- The old reed rod lost its tip at the edge of the source frames. Both Wanderers now use the articulated cast for those views in all eight directions. The line starts on the bending tip and ends at the float. All four recorded attempts caught summer flounder.
- The worker faces the target. A nearby usable station supplies the furniture. The saw, plane, board, thread and shuttle move around the existing tree, bench or loom. Standalone previews can still supply furniture when no world is present. The original PixelLab sheets remain available. This pass used no new generations.

The feet stayed on one row in 288 moving encounter frames and 1,318 active field frames. The field footage faces east. Other angles and longer reaches can still need adjustment, especially when the station is far from the character. The duel measurements cover standing human opponents. Prone targets below the blade use a fallback. Animal art and finishing moves were outside this pass.

## Writing and integration

Codex drafted six complete manuscripts, twelve customer requests and thirty-five replies from the [twelve prompts](../evidence/wanderer-contact/prompts.md). Ink holds the manuscripts and dialogue branches. In the [InkJS environment](SECOND_STORIES.md#authoring), run `node tools/chart_stories.cjs --prompts` to print the briefs, `node tools/chart_stories.cjs` to rebuild the game data and `node tools/chart_stories.cjs --check` to check it. The compiler drops the writing desk before export.

The books keep their IDs, illustrations and rewards. The gallery shows the Trade Tongue editions. Local scripts still depend on the reader's language knowledge. The orders describe twelve existing recipes. The game supplies the actual requirements, batch yield and base time. A guard, merchant, baker, blacksmith, carpenter or weaver can answer five offers of help in their own voice. Asking again in the same three-hour period uses the recent conversation log. No new save fields or rewards were added.

## Verification

- Compilation, the content and visual audits, the InkJS export check and 277 targeted tests passed. The previous [automatic run](https://github.com/ReleMai/WORLDSEED/actions/runs/53156884737) already had failures including item counts, clearance, settlement economics and a gift panel assertion. This was a targeted development check.
- The compact reader opened all 35 stories and the twelve revised manuals. The six manuscripts matched all 987 words across the captured pages. The gallery also shows the live conversation panel, including a repeat offer.
- Blood agreed with the Python reference on 2,700 phase selections across 333 action and facing pairs. Median batch time over 100 rounds was 4.85 µs in the DLL, 98.75 µs including transport and 194.15 µs in Python. Separate live 1280 × 800 samples without capture readback measured 30–33 timed action updates per second on an RTX 4060 Ti. These samples cover fishing, sawing, planing and weaving.
