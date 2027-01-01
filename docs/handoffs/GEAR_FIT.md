# Equipment in motion

The left column shows the previous build at `698719dd`. The right column shows the same character, equipment, facing and phase after fitting. The previews use WORLDSEED's character renderer at integer magnification. The backgrounds and labels are for review.

## Follow the leg

Watch the single leather guard when the forward leg bends. It stays on the calf and slips behind the nearer leg during a crossing. The helmet moves with the painted crown. The collar and shoulder stay clear of the visor.

![Both characters walking in steel plate in all eight directions](../evidence/gear-fit/armor-turn.gif)

## Follow the hands

The sword stays in the right hand and the shield in the left. In profile, part or all of a carried item can disappear on the far side. On the rear mining stroke the hands pass beyond the shoulders. The back of the jacket remains visible between them.

![Steel and bronze outfits walking, swinging, blocking, mining and casting](../evidence/gear-fit/held-gear.gif)

## Check the other outfits

Each group shows two outfits on both characters. Look at the forearm crossing a coat, the scarf when the wearer turns, and the separation between a glove and a shirt cuff.

![All ten outfits compared at three bearings](../evidence/gear-fit/outfit-fit.gif)

## Notes for the next art pass

- Attach a piece to an anatomical slot and choose its drawing order separately. In a rear view the back can cover a sword grip, a raised tool or a forward-reaching arm. This follows the separation of attachment and drawing order in [Spine's slot guide](https://en.esotericsoftware.com/spine-slots).
- Inspect a full loop, including the last-to-first transition. Trace the wrist through the passing pose while it is hidden. WORLDSEED interpolates between actual painted palms and adds a shallow dip instead of snapping to opposite hip edges. See [Animation Mentor on motion arcs](https://www.animationmentor.com/blog/arc-the-12-basic-principles-of--animation/).
- Use a quieter value on the far side to help read the crossing. The near wrist and shield can hide distant equipment. Review the small silhouette as well as the enlarged frame. See [Manning Krull's pixel walk cycles](https://manningkrull.com/__pixel-art/walking.php).
- Keep the walking guides registered to the undyed source cells. The teal tunic separates trunk from sleeve. The vest provides its lining and arm openings. The long tabard provides the split hem, excluding the hand and forearm. If those palettes or sheet layouts change, review the masks in `torso_fit.py` and the foot-crossing rows in `player_sprites.py`.
- Fully merged boots have an inferred front edge. The renderer uses the gait and leg axes for that edge. Check single-sided boots, a lone guard, fingerless wraps and a short carried tool in profile when replacing a sheet.

## Verification

No new PixelLab generations, inventory art, save changes or simulation rules were needed. The comparison uses the same 34 wearable items as the [original gear pass](PROVISIONS_AND_GEAR.md).

| Steel kit, both characters, 144 idle and walk frames | Previous | Refitted |
| --- | ---: | ---: |
| Guard extends outside the figure without the guard | 144 | 0 |
| Top of helmet misses the painted crown height | 114 | 0 |
| At least one opaque vest pixel missing from the composed silhouette | 57 | 0 |

The renderer check covered 2,720 poses across ten outfits, two characters, eight directions, standing, walking and sword-swing poses. Every frame had one connected figure at the ten-pixel component threshold, clear horizontal edges and a sole on row 95. Another 2,560 poses covered equipped walks, swings, blocks, mining and fishing. Mining debris reaches the edge in 64 frames and fishing splash pixels form a separate component in 32 frames in both builds. The weapon and shield check covered 1,728 combinations of gear, stance and direction.

Compilation, the visual audit and 192 targeted tests passed. The visibility tests now distinguish a covered wrist from lost gear using the source glove plate. They also check that a knife, glove and wrap disappear and return on the correct side. No full release suite or live playthrough was run.

In an isolated 640 × 480 camp fixture, live scene capture and player texture preparation left the simulation fingerprint unchanged. The first 72 poses took a median 4.55 ms for the male character and 4.32 ms for the female character, up from 3.74 and 3.61 ms. The second pass measured 2.11 and 2.14 ms, previously 2.11 ms each. These CPU timings exclude display and GPU drawing. With the fitted layers warm and the final texture cache reset, rebuilding a steel pose took about 0.57 ms on each character, previously 1.44 and 1.32 ms.
