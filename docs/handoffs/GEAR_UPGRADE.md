# Equipment redraws and crafting

![Twelve game icons with their original checklist numbers](../evidence/gear-upgrade/highlights.png)

## Compare the art

The [original checklist](GEAR_REVIEW.md) covered 134 items. The 111 checked entries now use selected 64×64 PixelLab Pro images. All 23 unchecked PNGs are byte-identical to the originals. The [item index](../evidence/gear-upgrade/index.csv) maps each code to its original name, new name, stable item ID and PNG.

| Combat | Outdoor tools | Workshop tools |
| --- | --- | --- |
| [W · Melee](../evidence/gear-upgrade/melee.png) | [F · Fishing](../evidence/gear-upgrade/fishing.png) | [L · Woodwork](../evidence/gear-upgrade/wood.png) |
| [R · Spears and bows](../evidence/gear-upgrade/ranged.png) | [M · Mining](../evidence/gear-upgrade/mining.png) | [K · Blades](../evidence/gear-upgrade/blades.png) |
| [S · Shields](../evidence/gear-upgrade/shields.png) | [A · Farming](../evidence/gear-upgrade/farm.png) | [T · Small tools](../evidence/gear-upgrade/fine.png) |

R13 shows the sling pouch, cords and stone. The earlier Pixen draft included a person and was discarded. F14 now shows a spool of waxed fishing line. The renderer also adjusts the grip angle for the saws, brace and felling axe and presents the claw hammer's striking face.

The 97 catalog name changes include Iron Mace, Stone Mace, Staff, Javelin, Long Sickle and Stone Blade. Names can change independently of art. W14 kept its image when Gaoler Mace became Iron Mace.

## Try a different material

Open a learned pattern with the required station and supplies. Choose **Materials** or press **M** to compare available orders. Check the cost, expected quality and working part before committing. Queued work retains the chosen material.

- The sword pattern accepts wood, crude metal, copper, iron, bronze and steel. The felling axe and other compatible patterns use the five metal options. There are 43 patterns with material choices.
- Bronze uses a copper ingot and two units of recovered metal per charge. WORLDSEED has no separate tin supply. Other parts such as bindings still consume their own stock.
- All 171 weapon, tool and armor definitions support individual grades. Items such as nets vary by quality without an artificial metal tier. Variants share the pattern's inventory stack and icon. Check the individual piece for its material, quality, condition and traits.

These captures use the game's forge interface with controlled stock and skill levels.

![Crafting a bronze sword](../evidence/gear-upgrade/craft-sword.png)

![Crafting a steel felling axe](../evidence/gear-upgrade/craft-axe.png)

## Read an earned title

Player and NPC crafting, body recovery and frontier loot chests can produce individual gear. A shop purchase, issued uniform or ordinary storage transfer does not generate a roll. Moving or loading a recorded item preserves the result. Historical names and existing save IDs remain intact.

| Rarity | Additional attributes | Name |
| --- | --- | --- |
| Common | None | Base name |
| Uncommon | One | Base name |
| Rare | Two | Prefix and suffix |
| Masterwork | Up to three | Prefix and suffix |

Quality and material affect the result. A **Stalwart Steel Sword of Force** has increased durability and damage. A **Precise Reed Fishing Rod of Endurance** improves tool performance and durability. Inspect a piece to read every bonus, including its third attribute where present. Exceptional NPC work may also carry its town of origin.

![Inventory after a save and reload with controlled gear](../evidence/gear-upgrade/inventory.png)

## Verification and handoff

- Compilation and 410 targeted tests passed, including both character rigs in eight directions for selected actions, material costs, discovery, loot transfers, item effects, presentation and persistence. The generated crafting economy check passed.
- A disposable game save preserved 11 items' names, bonuses and effects through reload and passed the save verifier. With a 1280×800 headless Pygame display, 45 inventory draws measured 8.50 ms median and 9.28 ms at the 95th percentile. The panel left simulation state unchanged. These are inventory timings only.
- The optional Blood gear calculation matched the Python reference in 34,136 cases. A single calculation measured 0.60 microseconds in Python and 1.60 in the DLL, or 30.05 including transport. A batch of 1,024 measured 221.50, 5.80 and 504.80 microseconds respectively. Gameplay retains the faster end-to-end Python path.
- The [source manifest](../archive/worldseed/assets/source_items/dev64/manifest.json) maps the new art to the [field kit](../archive/worldseed/assets/source_items/dev64/pixellab_field_kit_gear.png) and [freight](../archive/worldseed/assets/source_items/dev64/pixellab_freight_gear.png) sheets. Pixel reproduction passed for all 711 registered images. The catalog has 715 entries. Four existing beverage icons still lack source registrations.
- This was a targeted development check. Full release validation and a live visual review of every actor, item and animation combination remain open.
