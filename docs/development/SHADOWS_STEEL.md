# Shadows & Steel — locks and field kit

## Player controls

* Switch to Sneak or Aggressive and right-click an adjacent locked door, chest or ancient barrier. A cell gate can also be picked from within reach of the bars. Keys remain usable.
* Set the moving gold line between the green marks with a click, Space or Enter. Escape or right-click cancels an unresolved attempt. With reduced motion, move the line using the arrow keys or wheel. A failed attempt costs time and may break the pick. A successful attempt preserves it.
* Society contains Sneaking (existing save ID `stealth`) and Lockpicking. Lockpicking has four branches of five techniques with twelve ranks each. Rank four or Fine tension allows tempered picks. The game automatically uses the best eligible pick in the pack. Rank previews show the technique contribution before situational caps. Unlocks, limitations and passive attributes are in the description.
* Approach a person unseen from behind in Sneak and choose Confront. The opening attack gains up to 20 hit percentage points and adds two damage, a third of base damage and half the Sneaking rank. The forecast includes these changes. The target turns toward the attacker even on a miss.
* New bandits know fifteen road patterns including bandages, basic stone tools, string, rope, crude hand ties and crude picks. Use one set of ties on an unconscious person within reach to extend the restraint by 30 game minutes. Help up and release removes the restraint. The workbench can salvage clothing, armor and weapons by material. Confirm the bulk salvage list carefully.

## Implementation and compatibility

`systems/lockpicking.py` derives pin positions from the stable lock ID and attempt count (game minute for gates and ancient locks). The bounded stop sequence is recomputed and judged in simulation. Rendering, inspecting and cancelling do not advance time, grant practice or edit the lock. The two property commands also accept a missing sequence from older callers and resolve a skill check. The original single-use gate command remains supported for legacy callers. The graphical client uses the pin panel for all four targets. The text client offers discrete settings instead of timing.

The RNG domains are `lock.pins`, `lock.wear` and `lock.auto`. Existing skill, talent, lock, inventory and combat recovery records persist without a schema or geography change. The optional resident backstory key `bound_until` identifies a restraint on the existing recovery timer. Its value is removed on release or recovery. A lock attempt adds no persistent animation or trace history. Combat and lock previews read the selected actor or local object, with the existing storage and dungeon lookup paths. The artist sources for the five new inventory sprites are in `tools/draw_road_kit.py`. The item atlas and native source records include these and the four new basic garments.

## Verification

`tests.test_shadows_steel` exercises Escape, reduced motion input, bad traces, timed attempts, SQLite reload, pick eligibility, cell reach, rear attacks, restraint expiry, recipe knowledge, salvage and talent preview coverage. Related stance and interior menu tests cover both eligible stances. Targeted content, skill, encounter, sight and item regressions, NPC recipe parity and a disposable save integrity check were run. Lock art was rendered with SDL dummy video at 980×580 and 640×480. Full release checks and an in-person GPU timing test are outside this focused pass.
