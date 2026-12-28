# Dev87 · Workbench queue and menu timers

## Player controls

Recipes and Workshops queue the selected batch count with its material preference. Salvaging queues one Quick recovery per press. Use **+ Queue**, **Jobs** to review or remove entries, and **Run** or **Resume**. Local workbench shortcuts are J, K and R. The existing one-shot controls, discounted salvage batches and careful disassembly remain available.

The header tracks the current job. A timer inside the active window shows the item, game minutes and clock. **Pause** or Escape stops after the current unit. The queue also stops for damage, a new threat, unavailable work or lost supplies. Low food or water stops the run for confirmation below the HUD rest threshold. Reaching the HUD danger threshold asks again. Replenish first or explicitly choose Resume.

## Authority and save behavior

- `WorkQueueCommand` routes add, remove and step through `Simulation.execute` and `systems/work_queue.py`. One step rechecks the current station, tools, recipe, inventory or salvage rules and submits one ordinary Craft or Quick Salvage command. Existing command time, XP, deterministic recovery, commissions, material quality and artifact retirement apply. No new RNG stream or offline ticks.
- The queue stores intentions only. Two entries can require the same item. A blocked entry remains first until supplied or removed. Each unit commits its effects before its minutes advance, so a pause never refunds or repeats the in-flight unit. Damage is checked by HP and a transient damage counter, including a hit that heals during the same action.
- Schema 3 gains optional `player_work_queue` in living state. Missing means empty. The verifier and loader check namespaced IDs, operation, preference and positive integer quantities, up to 10 units per order, 24 orders and 60 total units. Pending entries survive reload and need an explicit Run. No real-time run flag or inventory copy is serialized. Death clears pending work.
- `ui/work_queue.py` handles retained workbench navigation. `ui/menu_timer.py`, the pygame/GPU terminal and `LivePanels.refresh` keep the window above the updated scene, even over the player. Action refresh uses a draw-only callback to avoid checkpointing a partial command. Direct world actions keep their actor counter. Discovery retains its separate feedback.
- Manual salvage choices and experimental mixtures are intentionally outside automated runs. The queue is available in the graphical workbench. The job list and timer refresh while the rest of the workbench displays the selected order until the run returns.

## Verification

`tests.test_dev87_queue` exercises actual mixed jobs and elapsed time, pause and resume, threat and missing material checks, warning transitions, SQLite round-trip and malformed state, legacy defaults, retained menu rendering and simulated navigation. A hidden OpenGL window with a prepared simulation ran two bone rings and two hinge recoveries in four turns and 40 game minutes, checking the enabled pointer targets and the low-water warning. The representative pending save passed `tools/verify_save.py`. No geography, world generation or save version change.
