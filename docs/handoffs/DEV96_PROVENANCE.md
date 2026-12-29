# Dev96 · Stolen property, road contracts and checkpoint recovery

## Ownership and trading

- `systems/stolen_goods.py` records existing units by physical holder. A lot contains the item ID, quantity, claimant, settlement, faction, source, origin and theft minute. `record` calls `justice.theft` for a witnessed theft. The watch owns the subsequent decision. `surrender(sim, item_id, owner)` returns one marked unit to the claimant or original property and takes off worn gear when required.
- The market, property storage, treasury, armory, loot tent, keeper's key and unauthorized body loot attach ownership. A raid's provenance follows its actual cargo from carrier to tent. Storage and ground transfers move marks alongside artifact metadata. A fence retains the mark when buying and reselling. Other completed sales end the player's claim tracking.
- A buyer recognizes their own stolen goods for 30 game days. The local market also recognizes goods from its settlement. A mixed stack can still sell its clean units. The pack identifies stolen quantities without revealing undiscovered names.
- Fence offers require membership or 8 reputation. Ordinary items trade for half price, with a 1 copper minimum. Items worth at least 75 copper, precious goods and individual artifacts use the full quote. Prices use existing inventory and the fence's actual purse. Two one-time jobs require a stolen watch pike or stolen local supplies. Buying existing raid loot does not fulfill a theft request.
- The bandit start adds five lockpicks, bread, water, plant cordage and a knife. Role-specific questions are available from the ordinary chat window.

## Cells and promises

- `systems/cell_doors.py` provides one aperture for the two pointer paths and the renderer. A `FrontierCommand` with a gate target checks the player's current interior, line of reach, distance and occupied room again before acting.
- A captive can promise actual money or an unequipped item. The accepted bargain and the fence jobs appear under Quests. Release checks the promised goods and pays once. A missing reward or dead captive closes the promise without creating payment.
- Use the keeper's local key, spend one lockpick, pay 35 copper in ransom or post 40 copper for player bail. Unauthorized release raises town heat or breaks the company's truce.

## Persistence and cost

`LivingWorldState.player_stolen_goods` and district `requests` and `promises` default to empty for older saves. State loading and the save verifier validate the shapes. Schema and generation versions stay unchanged. Quantities merge by origin, spent rows are removed and new contracts are bounded by job keys and the existing district roster. No new RNG namespaces or remote population scans were introduced.

Matching commodities use quantity lots. Inventory views distribute claims across separate volume slots by stack order. A mark does not identify a specific book title or serialize every interchangeable item. Earlier saves cannot reconstruct historical thefts without provenance.

## Playable checkpoints

`app.run_game` installs session-only death and checkpoint hooks. A new game writes a living checkpoint before the first input. Completed commands including queued jobs, realtime ticks and free movement check level, first settlement visits and completed sleeps. Routine saves skip rotating database backups. Lethal wounds interrupt split timed actions and the live session unwinds before saving. The application closes the old database and opens the last checkpoint without offline catch-up. A previously dead file with no living checkpoint returns to the menu. Headless simulation tools retain the existing successor policy.

## Verification

- 89 theft, conversation, market, inventory, cell and company tests passed, including 10 new tests in `tests.test_dev96_theft`.
- 14 patrol and camp tests passed separately. A combined pygame and patrol process previously terminated in a native pygame fault during hydrology fixture setup. Neither group reproduced it in a separate process.
- 89 checkpoint, recovery, queue, save and Windows package tests passed, including four new tests in `tests.test_dev96_checkpoints`.
- A disposable SQLite copy exercised `app.main`, the actual gameplay loop, fatal bleeding, database close and reload, and quit. HP, position, inventory, XP, minute and turn matched the checkpoint. `tools/verify_save.py` passed on that copy. The display and input were scripted.
- Compilation and whitespace checks passed. This was targeted development validation. Frozen candidate validation follows publication.
