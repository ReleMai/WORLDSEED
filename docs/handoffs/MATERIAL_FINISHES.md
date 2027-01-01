# Material finishes and workbench controls

The 43 selectable patterns from the [equipment update](GEAR_UPGRADE.md) have 216 valid combinations. The same item can now show its working material in the recipe preview, inventory, equipment view and character's hands. A dash on the sheets means that pattern has no recipe for that material. The stone axe and metal felling axe are separate patterns.

![Sword, felling axe, pickaxe, sickle, claw hammer and greataxe finishes](../evidence/material-finishes/highlights.png)

## Equipped and carried

The animation pairs a standing character with a sword swing or chopping motion. It uses the game renderer with controlled equipment and enlarged native sprites. [Still image](../evidence/material-finishes/equipped.png) · [Inventory](../evidence/material-finishes/inventory.png) · [Gear](../evidence/material-finishes/gear.png)

![Equipped swords and axes on both characters](../evidence/material-finishes/equipped.gif)

Expand a mixed stack to see how many of each material you carry and which piece is in hand. The game continues to choose the highest-ranked usable piece. A worn shield follows its equipped item ID. Moving, consuming or breaking a piece updates which finish you see.

## Crafting at a station

1. Open **Workshops** at a station and choose a product tab. At the forge, **Weapons** shows learned weapon recipes for that forge. **Recipes** covers the wider learned list. Browsing does not unlock recipes.
2. Select a recipe and click its material. Check the updated output, skill level, difficulty, description and held versus required ingredients. Use **M** to cycle the choices.
3. Use **Max** to set the largest affordable batch for that material. Ordinary recipes allow up to ten batches. Staged projects such as a sword take one order at a time. The action button confirms the order. Selecting a material or changing quantity spends nothing.

![Forge showing the Weapons filter and the maximum of three copper greataxes](../evidence/material-finishes/craft-greataxe.png)

[Steel felling axe in Recipes](../evidence/material-finishes/craft-axe.png) · [Bronze sword project](../evidence/material-finishes/craft-sword.png)

## All 216 choices

| Sheet | Patterns |
| --- | --- |
| [1](../evidence/material-finishes/page-1.png) | Barbed spear through felling axe |
| [2](../evidence/material-finishes/page-2.png) | Fishing spear through adze |
| [3](../evidence/material-finishes/page-3.png) | Chisel through sword, including wood |
| [4](../evidence/material-finishes/page-4.png) | Wedges through screwdriver |
| [5](../evidence/material-finishes/page-5.png) | Sickle through stone axe |
| [6](../evidence/material-finishes/page-6.png) | Stone hammer through wood auger |

[Download the item IDs, materials and sheet positions](../evidence/material-finishes/index.csv)

## Implementation and checks

The renderer applies twelve material palettes to the existing PixelLab art. Masks keep hafts, bindings and outlines separate where appropriate. Motion with a fixed prop uses the articulated equipment path when needed to show the selected finish. The owner and item lookup is rebuilt when loading a game and follows ownership changes. It adds no save fields. The runtime atlas was rebuilt for all 715 catalog entries.

- All 216 options produced distinct images within each pattern at 24 pixels. In 1,040 idle comparisons across 65 metal-compatible items, two bodies and eight directions, copper and steel changed visible color and kept identical alpha masks. This comparison covers idle poses. The action checks sample combat and work.
- Exercised recipe and workshop controls at 1280×940, 820×570 and 668×508. Confirmed orders for three copper greataxes, three steel felling axes and one bronze sword. Verified 17 pieces after a save round trip in a disposable copy, including six crafted swords. Save verification passed.
- Python compilation, 597 focused tests, crafting economy checks and salvage content parity passed. On the local headless Pygame run, median pack draw time was 8.51 ms over 45 frames. Median recipe opening and batch change times were both about 4.01 ms over 25 samples. These figures measure the UI, excluding live world rendering.
- The earlier source art manifest still covers 711 of 715 entries. Four drink icons lack source records and are 32×32. They are included in the runtime atlas. The separate generated-icon provenance check remains outstanding. This was a focused development pass.
