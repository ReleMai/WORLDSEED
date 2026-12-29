# Dev90 · A workshop of your own

## Playing

Choose **New World → Game mode → Workshop**. The seed sets your profession. Roll a new seed to preview a different trade. These lowercase seeds reproduce the five starts.

| Seed | Profession | Station | First job |
| --- | --- | --- | --- |
| mint | Carpenter | Sawbench | Wood storage box |
| workshop | Fisherman | Smoke rack | Smoked bass |
| copper | Blacksmith | Hooded forge | Iron bloom |
| oak | Alchemist | Herbalist table | Apothecary tonic |
| wheat | Farmer | Millstone | Flour |

You own the workshop, its single station, a bed and a chest. You start with boots, leggings and a vest equipped, tools and supplies in your pack, 30 copper, everyday recipes and specialist training. You know at least three quarters of the town's named residents. Local guild standing follows trust among their actual members. See [Workshop](DEV90_WORKSHOP.md).

Choose **Inventory & Gear** to open the satchel and use the Pack and Gear tabs to switch. Both use the brown leather flap. Opening the satchel plays one short leather scrape. Each book has its own slot, including second copies. A red ribbon marks a work you have read. Clicking its cover on the right selects that exact copy. Use Read to open it directly. See [Illustrated books](DEV90_LIBRARY.md).

Talk to a resident and introduce yourself. Ask about the area, trade, get to know them or confront them. Directions, products and personal replies draw on current circumstances. Direct trade uses the person's own money and spare possessions. Sell books through the settlement market, which handles individual copies. See [Conversations](DEV90_CHAT.md).

## Integration

- The physical inventory still owns counts and load. `ui/volume_slots.py` projects one row per binding for the HUD, satchel and storage. Command dispatch translates the display key back to the item and book UID. Moving one copy preserves the other copies and learned lessons. Reading keeps the original slot order.
- The HUD caches carried bindings per book collection, invalidates on ownership or quantity changes and checks read status on redraw. The cover cache holds at most 128 variants. Covers use a stable title-based design. No new item definitions or random simulation calls are needed.
- The new game mode applies once at creation. Schema 3 and world generation versions are unchanged. The library upgrade preserves carried titles and revises eligible untouched bookcases. No live player saves are required to test migration.
- `tests/test_dev90_satchel.py` covers identical titles, sorting, exact mouse targets, read state, transfer commands and the single opening sound. The UI routing and mouse tests reflect the combined button. Content and visual audits, targeted navigation, storage, book and gear regressions passed. A native GPU replay on an isolated save copy opened the third of four volumes, switched to Gear and back, reread that volume and returned to its slot.
- Windows test processes intermittently terminated in unrelated terrain sampling during setup of the same existing UI flow. Its isolated class and four consecutive repetitions of that case passed. The cause remains uncertain. Keep the long-session stability check in release testing. These are bounded development checks.

## Packaging check

The signed Windows package was built from `303facacb9a1b5301b7452b93cfbf8c22a5f488a`. Its 2,159 files matched the archive. The launcher loaded isolated copies of a Blacksmith workshop and a previously saved collection. Gear, individual reading, selection restoration and subsequent save verification passed. The local save directory retained all 31 file checksums.

The first automated GPU packaging check still counted a standalone Gear icon. The test now enforces the shared Inventory button, ten field tools, three stances and confirm/cancel. All 22 local package, control art and satchel tests passed. This follow-up changes only the test and handoff. The installed executable remains the same.
