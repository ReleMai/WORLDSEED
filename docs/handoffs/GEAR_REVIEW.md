# Weapon and tool sprite review

[Download the fillable checklist](../evidence/gear-review/checklist.pdf) · [Transparent combat sheet](../evidence/gear-review/combat.png) · [Transparent tool sheet](../evidence/gear-review/tools.png) · [Item IDs and coordinates](../evidence/gear-review/index.csv)

Check the sprites you want redrawn in a PDF reader that supports forms. Save a copy and send it back. You can also scroll these sheets and send the codes in chat, like `W02, F14, L07`. Leave anything you want to keep blank.

The sheets show the current inventory art. A held tool may be rotated or drawn in parts during an animation. **F14** is worth a look. The Waxed Casting Line currently shows an axe, and the sheet preserves that assignment.

| Combat | Outdoor tools | Workshop tools |
| --- | --- | --- |
| [W · Melee](#melee) | [F · Fishing](#fishing) | [L · Woodwork](#woodwork) |
| [R · Spears and bows](#spears-and-bows) | [M · Mining](#mining) | [K · Blades](#blades) |
| [S · Shields](#shields) | [A · Farming](#farming) | [T · Small tools](#small-tools) |

## Melee

![W01 to W16, swords, axes, clubs and staff](../evidence/gear-review/melee.png)

## Spears and bows

![R01 to R15, polearms, bows, slings and ammunition](../evidence/gear-review/ranged.png)

## Shields

![S01 to S10, shields and bucklers](../evidence/gear-review/shields.png)

## Fishing

![F01 to F18, fishing rods, spears, nets, lines and tackle](../evidence/gear-review/fishing.png)

## Woodwork

![L01 to L15, forestry and carpentry](../evidence/gear-review/wood.png)

## Mining

![M01 to M15, mining and stonework](../evidence/gear-review/mining.png)

## Farming

![A01 to A15, farming and milling](../evidence/gear-review/farm.png)

## Blades

![K01 to K15, knives and hideworking tools](../evidence/gear-review/blades.png)

## Small tools

![T01 to T15, sewing, lockpicking and small tools](../evidence/gear-review/fine.png)

## Source and checks

The review uses the item catalog at `35fb28c`. It includes all 29 weapons and 89 tools, plus 2 ammunition items, 10 shields and 4 fishing accessories. Dual-use items appear once. The transparent sheets use eight columns of 64 × 64 cells with no gaps. The CSV gives the top-left pixel of each cell measured from the upper left, starting at zero. Use the item ID in that file to match a selection to the game.

All 134 cells match the images resolved by the game. The enlarged art on each numbered page passed a pixel comparison. All PDF boxes start blank. A test copy retained 67 alternating selections after saving, reopening and rendering all nine pages. Compilation and 17 catalog and equipment tests passed. No game files or artwork changed.
