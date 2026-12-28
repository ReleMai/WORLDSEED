# Dev86 · Surrender and assault response

## Playing

When a human opponent drops to 32 HP or develops 65 pain, they offer terms and stop attacking. Choose **Hear offer** within one tile. Accept one real possession, half their purse if they have no available items, information or a release without payment. A defender can leave a fight separately. A bargain with the lead opponent ends that confrontation. Existing charges remain.

After a knockout, approach and right-click the person before they wake. The choices also open automatically if the opponent fell within reach and immediate combat ended.

- **Help them up** wakes them with their remaining health.
- **Loot** transfers one selected stack or their purse. They remain unconscious until they wake or you release them.
- **Press for information** wakes them. They can mark a settlement they know on the atlas, identify a relative, or reveal their identity and skills. A direction report never counts as a visit.
- **Finish them off** needs a second confirmation. It uses normal injury, death, grave and settlement population handling.

Nearby witnesses can join an assault. Guards, relatives, close friends, coworkers, housemates, fellow travelers and faction members qualify. A companion can leave the party to protect family. Changing opponents in tactics selects a real defender. Focused companions hold fire when their target yields. Retreat remains available.

## Contracts

- `systems/assault_response.py` uses the spatial index, current witness detection and prepared clear sight lines. Within three tiles the struggle can draw attention even from behind. Reinforcements must be visible, at most eight tiles from both participants, awake, physically able adults without protected commitments. The lead opponent plus at most three defenders each take one physical step or make one attack per response. No new residents are created. An eligible defender takes over when another falls or withdraws.
- Reports use the existing security incident and town heat ledgers. Law processes witnessed execution and coercion as assault and plunder as theft. An awake victim can identify the attacker. A person who was unconscious cannot witness their own plunder.
- `systems/aftermath.py` rechecks range, identity, recovery and the selected offer at commit. Protected work and deliveries are excluded. Transferring equipped goods removes the corresponding inventory reservation. The action costs one exchange. Esc and menu queries cost nothing.
- `TacticalCommand` gains optional `exchange_id` for a concrete offer. Verbs are `finish`, `plunder`, `press`, `release`, `accept_goods` and `accept_information`. The encounter panel and right-click menu use the same `ui/aftermath_menu.py` route. Confirmation and loot lists retain selection when cancelled.
- Schema 3 adds `tactical_support`, an empty-by-default validated list of up to three distinct NPC IDs. Existing opponent, reserve, party, relationship, wound, inventory, report and crime fields remain authoritative. Offers are derived, with no new random stream. Opponents use the existing deterministic `resident-counter` rolls.

## Verification and limits

The bounded 108-test suite passed, including 20 new cases in `tests/test_dev86_responses.py`. Coverage includes command costs, stale actions, real menu keys, cancellation, physical assistance, party loyalty, accepted terms, law, conservation and a SQLite checkpoint. SDL dummy display checks covered 900×600 and 1280×800. A checkpoint with a fallen NPC and two active opponents passed `tools/verify_save.py`.

Encounters remain outdoors. Only nearby participants intervene. No remote alert network, separate captivity system or persistent bargain inventory was introduced. This was targeted testing, without a long balance campaign or interactive packaged playthrough.
