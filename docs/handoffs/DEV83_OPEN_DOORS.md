# Dev83 · Open doors

## Town and rooms

See [construction and streets](DEV83_FRONTAGES.md), [building art](DEV83_ART.md) and [equipment and health](DEV83_CHARACTER.md) for the generation contract, save defaults, presentation, content, bounds and subsystem checks.

Settlement plans 14 and 15 project enclosed buildings and completed cabins into their persistent shell footprint. The surface player position and NPC coordinates follow the precision room coordinates via `systems/ground_floor.py`. An irregular shell keeps its cut corners free. Walking across an unlocked cardinal threshold enters that floor. Every door uses its own security record and the same plan, containers and occupants. The movement command starts the leaf on approach and checks access again when crossing. A transient crossing timer drives the visual. Scheduled household meals, rests and profession tasks remain under their existing owners.

The GPU viewport composes the current floor over remembered exterior space in `floor_cutaway.py` and `live_gpu_scene.py`. The camera magnifies the room for pointer accuracy. The room model still owns fine collision, floors, sight, light and fixtures. This is not unrestricted vision between indoors and the street. Upper floors still use stairs. Earlier plans, unsupported shells and the legacy terminal view retain their dedicated interior path. No save schema, hydrology or route version change. No extra simulation RNG.

## Movement and interaction

The outdoor foot sweep checks the cells touched by the actor radius against connected wall bases and inset props, independently per axis. Foreground fortifications draw over the player with a localized fade. At a jammed entrance up to three people can step aside one cell each. Each step must be passable and protect the current speaker. Actors with reserved work receive a return step. A sealed queue can still require waiting. No extra occupancy or cargo ledger is created.

The Dec 28 debug session ending in 082835_31444 recorded repeated secondary clicks inside a context menu. It reached a save without a crash. The menu now repicks the world. The original Talk choice required cardinal adjacency during a live wait. The approach now follows the selected identity, replans only while visible, and stops at four route attempts or 24 total steps. Neither the log nor the short reproduction establishes the cause of every long-session conversation failure.

## Checks

Bounded compilation and targeted integration covered ground floors, cabins, storage, movement, farm work, NPC schedules, talk, context actions, graphics, navigation and the launcher. The movement cases check reserved work in a queue and tangential versus inward wall motion. A disposable copy of the affected city ran through the crowded barn entrance, down the aisle and back onto the street in OpenGL. A generated two-door mill retained the same storage through both crossings. A combined local test process hit a native Windows access violation during unrelated hydrology setup. All three isolated groups passed (24 movement, architecture and door cases, 38 HUD, targeting and cabin cases, 51 navigation cases). The final 35-case conversation and pickup group and native barn walkthrough passed as well. No assertion was removed. These are development checks. Full release hardening and a multi-day interactive campaign remain separate.

## Dev84 · Packaging correction

The first Dev83 GitHub run identified catalog coverage for nine new equipment pieces and an obsolete full-tile assumption for raised props. The rebuilt catalog, source records and verification are described in [equipment and health](DEV83_CHARACTER.md). Version 84 lets a launcher that received 83 detect the corrected package. Existing map and save contracts are identical to Dev83.

Wide tables, beds and racks span their cell but have shallow bases. Narrow items have individual insets. The regression measures the exact absolute contact point and checks withdrawal in both directions, including when a foot can enter a solid tile's clear margin. The Pack grid now reserves six pixels of spacing between icons and two-line names. The input, character, item browser, equipment, village, pickup, crafting and building regressions were run locally before republication.

The NPC spatial lifecycle test now exercises the real landing resolver, verifies the chosen door and checks the indoor arrival as well as the outdoor spatial bucket. The previous one-argument stub failed once entry took a door ID. The 54 indexing regressions passed. A second local pass covering 359 legacy interior, access, character, settlement, crafting, runtime and household tests also passed. This correction changes tests and documentation only.
