# Dev77 · Village life

## Playing the Windows build

Use **WORLDSEED Launcher.exe** in the Windows GPU package. **Continue** opens the most recent checkpoint. **Play** opens the main menu. **Check for updates** looks up successful Windows packages on GitHub. The launcher and the game use the same saves under `%LOCALAPPDATA%\WORLDSEED\saves`.

- Right-click the painted sign near the market. Choose **Read town notices** within two tiles or approach it using the walking option. The original market frontage stays clear. The board has its own solid, surveyed position. A site without legal space can lack a freestanding sign. The Actions menu still offers town work.
- Right-click a visible person, object or tile. Use **Examine** or **Observe** to open field notes. Drag the title, resize the lower corner, scroll or page through long records and press Esc to return. Known NPCs retain their own profile. Conversation had a floating, branching interface in Dev76. The new window keeps those topics, uses the character's appearance for the close-up and gives reply text more room.
- Enter opens Actions. Tab opens World. The illustrated controls on the right use the same command router. Hover over an icon or meter for details. Food and water indicate **remaining reserves**. The Chronicle switches between recent events and combat damage.
- Inventory shows stacks, quantities, capacity and contextual actions. Crafting separates known recipes, workshops, discovery and salvage. Discovery lets you add up to five samples, undo individual selections and review clues. Reading recipes and reports does not advance time or discover recipes.

## Presentation and movement

The GPU scene uses admitted feet for people and rooted trees and draws the complete public exterior of a seen building. The underlying discovery mask still gates ground, private interiors, people and resources. A remembered crown or roof does not make the ground beneath it targetable. `ui/scene_targets.py` maps visible opaque pixels back to the correct object or actor, respecting clips and draw order. Public shells and door regions still use the building hit test. Fences join observed neighbors, including bends and gates.

The eight-way human rig combines equipped layers and facial features with planted steps. `actor_poses.Gait` follows measured travel, stance, Shift, activities and injury state. Guard, aim, work, sleep, blackout and death have separate postures. A witnessed outdoor human death can linger for up to ten game minutes while still in view. Pose history and projected shadows are display state. Animals have new species art for all 33 registered species, using left and right profiles. The portrait renderer respects older identity selections. Furniture, workshops, light sources and yard props use a mix of new drawings, assembled tool details and refitted existing paintings. Some civic props and fallback art keep their original sources.

`foot_collision.sweep` checks nearby ground, trunks, shells, raised props and occupants. Feet slide along clear axes. Floor coverings, floors and bridges stay traversable. Trees use round bases. Solid structures use the world's cell footprints, including the campfire, bed, beam, drying rack and hearth. Holding a direction against a wall no longer fills the Chronicle. Locked doors and tolls retain specific feedback.

## Village simulation and saves

`SettlementPhysicalization.board_at` identifies the owning town by position. The index is rebuilt from the existing public plan. Tenants, property permissions and building IDs remain authoritative. `active_households` allocates identities up to the smallest of 16, housing capacity and population. It divides existing funds and fills vacancies against local workplaces. Old saves may show more named people and less public cash as private purses are allocated. Existing residents keep their identities.

Movement considers occupied approaches, other walkers and reserved destinations. Flexible waiting tasks can pick a free verge. Exact work still requires the reserved site. Social contact requires proximity. Keepers must reach a trough before penned animals can gather and drink. `pen-walk` and `social-target` use stable hashes. Activation reuses the settlement representative generator. Local drawing and walking use bounded actor and spatial queries. Transient gait, visibility and board indexes are rebuilt. Existing NPC, task, animal and reservation records hold the new activity. No save schema, geography or world generation version change.

## Development checks

- Tested a copy of the Dev76 village at (-226, 631), over 175 in-game minutes with 15 motion updates per minute. Population stayed at 29. Active residents rose from 4 to 16. Unique villagers in sight rose from 2 to 12, with mean visible count rising from 0.17 to 2.99, with a peak of seven. Fifteen residents moved and five socialized. Three service shifts and two husbandry shifts completed. All four pen animals moved and three drank. A cook waited 11 minutes at a busy bakery entrance. Results may differ in other settlements.
- The copied save reloaded with the roster, board and funds preserved. Save verification passed. No player save ships with this change.
- Desktop, actor, exterior, movement, village, HUD, context, conversation, inventory, crafting and navigation tests cover the modified systems. The image audit checked 1,346 assets. The building audit exercised 2,052 geometry cases. Windows OpenGL captures checked a copied village, board, inventory, discovery, conversation and floating inspection at compact and desktop sizes. New regression modules are included in Fast Gate.
- This is a development build. Isolated native tests passed after intermittent native crashes in mixed Python 3.13 runs. The broader release hardening suite and long-term economy studies remain separate. Recheck doorway queues and the long-term effects of promoting more households in larger towns.

## Follow-up compatibility checks

Fast Gate identified four paths missing from the first local checks. Family plans now retain the household rendezvous, while street meetings can still follow a moving friend. Workers wait near a busy site when there is no exact free spot. Occupancy queries tolerate combat contexts without a local NPC index. Indoor idle renders check the animation controller before accessing its motion setting. The movement, economy and activity tests now pass, as do the GPU input and interior smoothing checks, including a new reduced-motion regression. The figures above reflect the corrected village replay.
