# Dev90 · Talking with residents

The live Talk action opens the same conversation indoors and outdoors. An unfamiliar person first offers introductions or confrontation. After exchanging names the four choices are the local area, trade, getting to know one another and confrontation. Clicking a portrait still enlarges it. Escape restores the previous selection. Only the chosen question reveals knowledge.

## Ownership

- `ui/chat.py` and `ui/chat_window.py` use the existing navigation stack, clock hold, portrait renderer and paged widgets. The older linked-topic provider remains for clients calling it directly.
- `ConverseCommand(actor,npc_uid,subject,item_id,copper)` returns `TickResult.chat_reply`. `systems/conversation.py` checks reach and reads the speaker, prepared market location, route reports, weather and relationships. Existing introductions, jobs, lessons, parties, housing and encounter commands retain ownership of their actions.
- `systems/personal_trade.py` quotes one carried item at a time. It rechecks willingness, quantity, price and funds before moving goods, metadata and copper between the two actors. It excludes committed cargo, equipped gear, books, keys and currency from the goods picker. Household accounts record payments. The settlement market keeps its own stock.
- Threats can lead to refusal, defenders, a crime report or a limited transfer of actual copper. A jab indoors uses the existing combat forecast, trauma, stamina and counterattack rules, with an indoor sight check. Indoor witnesses can report an assault. Group tactical combat and pursuit remain outdoors.

## Persistence and cost

No schema or geography change. Existing bounded conversation notes, place reports, NPC memories, relationship counters, inventories, incidents and recovery records survive normal saves. A missing `last_threat_day` on the player relationship defaults to no prior demand. Positive conversation effects reuse the three-hour budget. The `indoor-strike` seed uses turn and actor ID. Nearby speech and witnesses use the local actor index. No settlement planning runs from a conversation.

## Checks

- 174 tests passed in the bounded dialogue, knowledge, commissions, companions, combat and response group, including 12 new tests in `tests/test_dev90_chat.py`. Coverage includes real narrow menu input, reply paging, transaction confirmation and cancellation, same-room visibility, disclosure and reload.
- A hidden 1280 × 800 GPU run on a disposable save copy spoke with the adjacent guard in Stonefall. The guard gave the market direction, refused an unaffordable bread purchase, bought a morel and accepted another as a gift. The saved copy passed `tools/verify_save.py`. The focused checks did not exercise every occupation or world seed.
