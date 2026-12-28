# Dev85 · First contact

## Playing

A hostile animal or an engaged resident pauses the outdoor world for a choice, including on Continue. Esc lets you look around. Enter, Space and the Tactics button reopen the panel. WASD commits a single step per press, even during manual pause. Period waits one beat and restores stamina. When the opponent disappears from view, directional movement and waiting remain available without disclosing its position.

Right-click an animal to engage. Right-click a resident to talk first or confront them. Walking away before striking is safe with a neutral resident. Striking first or ordering an attack can incur an assault report and reduce trust. Once fighting begins, the chance of talking someone down reflects trust, persuasion, profession and injuries. Withdrawing from an uncommitted animal past close range gives a brief head start. A charge is harder to escape.

Weapon, technique, style and body area are free choices. The forecast includes armor, evasion, timing and stamina. Damage is approximate. Cover, organs, injuries, a moving target and broken gear can change the result. Controlled blunt attacks can incapacitate someone. Heavy crushing attacks can kill. Existing wounds may still be fatal.

[Battle Brothers' tactical combat notes](https://battlebrothersgame.com/tactical-combat-mechanics/) informed the weapon-dependent options. [Into the Breach](https://subsetgames.com/itb.html) inspired the opponent preview. Here the preview describes current intent. A change of distance or injury can change the actual response.

## Implementation

* The Sunhaven session showed a combat stop with no unlocked continuous movement. The driver correctly held simulation time but the graphical keyboard loop consumed movement and no choice opened. The game loop now auto-opens once per game turn. The terminal emits discrete combat input and keeps repeat suppression.
* Selection, timing previews and original side-view animations live in `ui/encounter_panel.py` and `presentation/duel_scene.py`. Character joints, weapons and wildlife poses use the existing sprite models. Rendering reads visual events and never spends a turn.
* `systems/fighting.py` calculates hit, damage and timing estimates. `TacticalCommand` revalidates sight, inventory, anatomy, resources and distance in `systems/encounter.py`. Every 100 units of recovery time allows one normal world reply. Fractional time carries until contact breaks. Local approach checks up to 180 prepared cells and commits one step. Existing projectile, trauma, law, carcass, ecology and death systems retain ownership.
* Schema 3 adds optional `tactical_foe`, `tactical_tempo` and `combat_recovery`. Defaults are empty, zero and empty. The verifier bounds recovery to 128 IDs. Active combat is derived from saved intent. Existing world generation stays pinned. Random domains include `tactical-strike`, `resident-counter`, `combat-parley` and the existing `creature-attack`.
* See [party and lessons](DEV85_PARTY.md), [crafting](DEV85_CRAFTING.md) and [art](DEV85_ART.md) for the related changes.

## Verification and scope

Targeted tests cover turn timing, hidden actors, crowd routing, defense, weapons, ammo, armor, knockout, death, civilian consequences, lessons, orders, input, UI state and save validation. Native Windows OpenGL tests loaded a copy of the threatened Sunhaven save, clicked Withdraw and tried Advance around the guard. A staged adjacent sword fight exercised hit and dodge frames. Verify-save passed on the copied checkpoints.

This first version targets the graphical outdoor game. It focuses on one resident opponent plus local wildlife. The selected opponent and nearby allies receive the detailed side view. The existing field effects and log cover other actors. Interior duels, autonomous lessons and ranged party formations are outside this pass. Balance over long campaigns and the full manual release gate remain open.

The first CI run exposed two previous expectations. The one-batch, low-stamina fixture now costs 42 minutes (36 plus 15 percent rounded up). The toolbar contains 17 controls including Crafting. Both regressions retain their inventory, clock, asset and startup assertions. The split functional runs passed all 267 tests. Another 148 packaging, timing, crafting and rendering tests passed with one optional EGL skip. A Windows launcher Continue test on a copied threatened save rendered 279 world frames and committed one southward step and one minute for one key press.
