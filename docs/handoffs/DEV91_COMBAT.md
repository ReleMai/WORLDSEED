# Dev91 · Combat and remains

## Actions and presentation

The encounter and right-click menus share `ui/combat_result.py` and resolve the exact person, creature or carcass through `systems/remains.py`. A knockout keeps the panel open. Players can loot, confirm a finishing blow, wait for recovery, or attack again outdoors. Waiting for a person leads into conversation when safe. Allies are protected. Indoor encounters retain the existing limits on weapon attacks. Other active enemies can interrupt waiting and prevent prolonged field dressing.

Death opens the same panel on the resulting body. Belongings stay on the person until transferred. Animals use fieldcraft and embedded projectile recovery. Night creatures yield their configured salvage once and provide no food. The game projects fallen actors and bodies in the local and interior views. Opening a panel costs no turn. Actions recheck identity, visibility, reach and status.

## State and limits

- `systems/encounter.py`, `aftermath.py`, `combat.py`, `npc_trauma.py` and `processing.py` own strikes, transfers, death and processing. The new finishing roll uses `finish-creature`. Repeat strikes use existing tactical rolls.
- New human deaths use the existing grave record with type `body`. Optional interior space and local coordinates default to empty and zero. Existing historical graves stay historical. The verifier checks the added fields. Spatial queries use indexed nearby records. Bodies are accessible for 48 game hours, then the record remains as history.
- Creature deaths use the existing carcass and source IDs. Night salvage uses the processed flag `butchered`. Cleanup ages out night remains at 24 hours and ordinary carcasses at 48 hours. Earlier kills with no saved body cannot be recovered. No schema or geography change.

## Checks

Nine new regressions in `tests/test_dev91_combat.py` include knockout, wake, combat follow-up, conservation, visibility, interior reach and save round trips. Two bounded groups passed 77 combat, fieldcraft and chat tests and 67 UI, context and interior tests. An earlier combined run hit a native access violation during unrelated fixture preparation. The separated runs passed with the debug allocator.

A copied game was already past the reported fight. A test Briar Wight placed beside the player in the copy went through knockout, the confirmation screen, death, visible remains, save and reload. Right-clicking that same body after reload recovered one resin and two wood. Native GPU previews and the save verifier passed. This was targeted validation only.
