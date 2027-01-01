# Outfits, arrows and cooking

[All 39 redraws](../evidence/provisions/redraws.png) · [Updated checklist](../evidence/armory/redesign.zip) · [Illustrated cookbook](COOKBOOK.md)

![Selected inventory icons before and after](../evidence/provisions/highlights.png)

## Left and right fittings

Select a Leather Glove, Hide Shoe or Walking Boot in **Pack → Choose side**. The menu starts on an empty side when one is available and shows what each choice replaces. Left and right follow the wearer. Each single item covers one side, so two gloves or shoes take two copies. You can also select the desired slot directly in **Gear**.

![Left only, right only and both on each character](../evidence/provisions/left-right-both.gif)

[Still comparison](../evidence/provisions/left-right-both.png) · [Pack](../evidence/provisions/pack-sides.png) · [Choose side](../evidence/provisions/choose-side.png) · [Mixed footwear](../evidence/provisions/gear-single.png) · [Paired gloves](../evidence/provisions/gear-pair.png)

Work gloves, mining gauntlets, mitts and both kinds of bracers are complete sets. **Fit pair** occupies both hand slots with one set. Replacing one side returns the set to the pack. Removing a set from either hand returns it once. The hand clothing slots are independent of the weapon and shield slots.

## Equipped on both characters

The left pair shows the previous appearance. The right pair shows the same pose and equipment with the new fitted layers. These are direct captures from the game’s character renderer. The linen shirt and canvas trousers keep the dyes selected during character creation.

![All ten outfits in motion](../evidence/provisions/armor-all-ten.gif)

- [Plate, lamellar, forester, winter and paper outfits](../evidence/provisions/armor-sets-1.png)
- [Workshop, quilted, patchwork, travel and village outfits](../evidence/provisions/armor-sets-2.png)
- [Plate and lamellar in eight directions](../evidence/provisions/armor-motion.gif)
- [Five finishes in the inventory](../evidence/provisions/metals.png) and [on both characters](../evidence/provisions/armor-metals.png)

The 34 wearable redraws include both styles of helmet, two metal body pieces and the mining gauntlets. Metal finishes preserve the colored straps and trim. The shin guard and gaiters use leather to match their crafting inputs. The other five redraws are the Bone Dart, Crowberry Stem Mat, Chicken Egg, Moonmint Infusion and Rack Dried Fish.

## Choosing ammunition

Open **Pack → Ammo**, highlight the stack and choose **Select arrows**. The bow or crossbow stays in hand. The selected type and material persist across saves and determine which stack a shot spends. If that stack runs out, select a new one. Recovered arrows keep their original type and material. NPCs use their own equipment.

![Six points and six materials](../evidence/provisions/arrows.png)

| Arrow | Extra component for a specialty batch | Effect on impact |
| --- | --- | --- |
| Standard | Use Fletch Arrows | Normal hit with the chosen point material |
| Poisoned | Ghost Orchid Stem | Drains stamina and adds pain |
| Flame | Resin Lumps | Raises impact damage and can panic animals |
| Tar-dipped | Pitch Binder | Drains stamina, staggers beasts and interrupts charges |
| Bodkin | Bone Arrow Point | Improves penetration and damage against armor |
| Blunt | Leather Scraps | Staggers beasts and enables controlled knockout shots in tactical combat |

For four specialty arrows, combine one Shaft Bundle, one Feather Fletching, one Stone Blade and the component above. Bring a cutting tool. Learn the pattern in Discovery, then open Materials in Recipes to change the point. A discovery trial produces one sample. A learned order makes four arrows. The original three-arrow Make Fletched Arrows recipe still uses bone points and supplies the standard starter stack.

| Point | Stock for four arrows |
| --- | --- |
| Stone | 1 Stone Blade |
| Crude metal | 3 Metal Scraps |
| Copper | 1 Copper Ingot |
| Bronze | 1 Copper Ingot and 2 Metal Scraps |
| Iron | 1 Iron Bloom |
| Steel | 1 Steel Billet |

The shafts have matching metal bands so the tier remains visible under tar and flame. Poison and flame apply their effects on impact. Neither creates a lingering damage effect or sets the landscape on fire.

[View the pack with Steel Poisoned Arrows selected](../evidence/provisions/arrow-pack.png)

## Cooking

The [cookbook](COOKBOOK.md) covers harvesting, processing, assembly and cooking. Start with two Wild Grain to make Cracked Wild Grain. Add Blueberries and a Water Flask, then bring the raw porridge to the campfire for two servings. Raw assemblies and processed ingredients are for cooking. Only the 16 finished dishes and four drinks can be consumed. Short-lived foods display their shelf life in hours.

![Twenty raw and finished recipe pairs](../evidence/provisions/pantry.png)

## Development handoff

- Baseline commit `3e431b02b28b4604ebb787fb101f956760bb1424`. The stable checklist codes are in `tools/redesign_codes.csv` and the original equipment index. Retain item IDs and codes in future reviews.
- PixelLab Pro used 56 jobs and 560 subscription generations. The accepted set includes 39 replacements, five new arrow designs and 44 food items. One extra pass replaced a metal-looking shin guard. The 11 food jobs returned four 128 px images each, imported at 64 px. The 39 replacements were native 64 px images. The [source manifest](../archive/worldseed/assets/source_items/dev64/manifest.json) records chosen candidates, prompts, source hashes and atlas cells. Four previously unregistered 32 px drink icons use exact doubled pixels.
- Run `python tools/bake_arrow_finishes.py` after an arrow art change. The base artwork is in `tools/art/arrows` plus the original standard arrow in the game. Keep the registered source atlases and hashes synchronized when replacing approved art. Rebuild the runtime catalog with `python tools/build_sprite_atlases.py --items-only` and the review bundle with `python tools/build_redesign_checklist.py`.
- Existing saves default to the standard stack. The optional `player_arrow` field holds a validated item ID. Crafting receipts and unfinished orders use the same material choice as the delivered stack. Shot effects reuse existing combat modifiers. Food uses the current metabolism and meal quality systems. No new numerical kernel, save schema or world generation version was introduced.
- The targeted batch passed 284 tests. Separate UI batches passed 51 navigation and 20 flow tests. The content audit, generated data comparison, save verifier and 52 diagnostic and asset checks passed. The mobile checklist loaded all 794 images, round-tripped a selection and fit widths from 320 to 1920 pixels.
- The renderer audit examined 2,720 frames across ten outfits, two bodies, eight directions, idle, walking and swinging. Checks covered connected silhouettes, boot baseline and lateral bounds. These previews use matched poses, without terrain or live encounters.
- All 20 recipes ran to consumption in prepared game simulations with stocked harvests and accessible stations. Gathering sources were checked against the game definitions. The 67 crafting commands took a median 4.34 ms after final skill assignment. A 36-stack ammo inventory drew in 27.8 ms on the first frame and 3.85–9.48 ms on subsequent frames using the headless SDL renderer. These timings exclude world traversal.
- Both slot choices for all eight hand and foot wearables passed live fit and removal checks. The median was 10.59 ms per fit and removal. Mixed footwear and a paired set passed SQLite reload and save verification. The actor checks cover single gloves, boots and hide shoes on both bodies across all eight facings, including walking, chopping and swinging.
- This was targeted development validation. Full release testing, long soaks and a manual expedition to gather every ingredient remain untested.
