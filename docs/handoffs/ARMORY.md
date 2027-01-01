# Armor, shields and individual equipment

## PixelLab Pro redesign checklist

[Download the checklist](../evidence/armory/redesign.zip) · [Standalone file](../evidence/armory/redesign.html) · [Phone preview with example selections](../evidence/armory/checklist.png)

Extract the ZIP and open `redesign.html` in a browser. It contains all 794 catalog sprites in 15 categories, including 43 armor items and 10 shields. Each catalog item appears once. Armor and weapons show their base artwork. Arrows have individual stacks for each point and material. See [the 39 redesigns and new equipment](PROVISIONS_AND_GEAR.md) for current character previews.

Check individual items, select a group, or use **Select all** for the entire list. Clear the search and filters before selecting the whole catalog. **Download list** saves a text file you can import again or return to Codex. **Copy list** gives you the same references. Keep the download if you switch browsers or devices. All original codes from the [weapon and tool review](GEAR_REVIEW.md) still refer to the same item IDs. The checklist does not submit generation jobs.

## Armor and shields

Each row shows one material on six craftable patterns. The male character wears the open helmet and heater shield. The female character wears the closed helmet and tower shield. Both wear the lamellar vest and mining gauntlets.

![All thirty metal finishes on inventory icons and equipped characters](../evidence/armory/armor.png)

[Walking and blocking animation](../evidence/armory/armor.gif) · [Craft a bronze heater shield](../evidence/armory/craft-shield.png) · [Bronze equipment and a steel sword](../evidence/armory/gear.png)

The five metal options join the earlier [tool and weapon finishes](MATERIAL_FINISHES.md). Protective gear keeps its material requirements. Shield backing, straps, plates and lining remain in the bill. For a vest or gauntlets, the existing plates provide the iron finish. Other finishes consume additional stock. Each pattern retains its original station, knowledge and discovery rules. Handwork such as fitting prepared gauntlets still requires the right tool. Hide, fiber and wood items retain their material families.

## Select a specific copy

1. Select a weapon or hand tool in **Pack**, then choose **Compare** or press **U**. You can also choose **Gear → Main hand → Compare**.
2. Select a row to compare against the piece in hand or the default choice. **Set reference** lets you compare any two copies. Use the arrows or paging buttons to move through a large stack.
3. **Equip** or **Enter** readies that exact copy. **Esc** leaves the hand unchanged.

![The selected sword compared with the sword in hand](../evidence/armory/swords.png)

[Compare axes](../evidence/armory/tools.png) · [640×480 view](../evidence/armory/tools640.png)

Each individually tracked piece gets a row, including two with the same name or material. Identical unmarked units share a standard row. Quality is the maker's grade. Damage or tool power reflects condition and bonuses. Durability and trade value compare multipliers, with changes shown in percentage points.

An optional `player_hand_artifact` field keeps the selection while the piece is readied. Old saves and unpinned quick slots use automatic ranking. Lowering a hand, switching items or losing the selected piece releases the choice. A thrown weapon retains its identity during recovery. No world generation or save version changed.

## Crafting notices

![Gold messages after crafting titled weapons and tools](../evidence/armory/chat.png)

The existing Rare and Masterwork rolls earn titles. Finished gear posts one gold entry per title to the Events feed, with rarity and quality. The full line is available on hover. Ordinary items keep their normal completion message. Previewing, pausing, equipping and recovering an item never award another craft notice.

## Checks and handoff

- Compiled the game, tests and tools. All 668 focused tests passed. Checked resource costs, crafting previews, held stats and wear, recovery of thrown items, the reference picker, queue and interrupted crafting behavior, and old and new saves. The save verifier accepted a quality-28 copper sword deliberately selected over a quality-96 steel sword.
- Compared 8,160 native game renders across six patterns, five metals, both bodies, eight directions and 17 poses per direction. All five finishes changed visible pixels and preserved silhouettes for every pose. The animation and UI captures use controlled equipment in the game renderer.
- Exercised pack and main-hand clicks, a seven-piece stack and small-screen paging at 640×480. In 40 warmed headless Pygame samples at 1120×800 the seven-sword comparison took 1.65 ms median and 2.00 ms at the 95th percentile, excluding display throttling and world rendering.
- Verified the crafting economy and regenerated the item, recipe, salvage and crafting expansion data in a scratch directory. All four matched. The offline checklist decoded 715 sprites in Chromium. Checked selection, undo, export, import and persistence at browser widths from 320 to 1920 pixels.
- Rebuild the review files with `python tools/build_redesign_checklist.py` after artwork changes. Keep the export with the revision it came from. Match item IDs before any future PixelLab Pro requests. No credits were spent on this update.
- This was targeted development validation. The previous baseline had independent fast gate failures, including incomplete source artwork records for four drink sprites. Those sprites are present in this review. No release package was built.
