# Crafting, looting and gathering

[Watch the workshop, storage and body menus in game](../evidence/pickups/craft-and-loot.mp4) · 28 seconds · silent

![A smith finishes a masterwork shield, a forester takes a rare pickaxe and wood, and a traveler recovers a greatsword, shield and coins.](../evidence/pickups/craft-and-loot.gif)

## Reading an item popup

Return to the field after crafting or looting. The popup shows quantities, material finishes and full item titles. Gear names use the inventory comparison colors. Common appears in cream, Uncommon in light blue, Rare in violet and Masterwork in gold. Each marked piece also spells out its tier. Green percentages show its rolled traits. Material and quality effects still contribute to the full stats in the equipment comparison.

A plain pickup lasts three seconds. A page with bonuses lasts five. Long titles wrap, bonuses stay with their percentages and the number of rows adapts to the space above the log. Different finishes or traits stay separate, even within one inventory stack. Repeated identical results combine. Like gathering, the HUD keeps up to 24 distinct rows and drops the oldest if the limit is exceeded.

## Delivery and validation

The command collects a temporary snapshot of each delivered piece. This covers finished recipes, queued and resumed work, component gear, discovery samples, storage and strongboxes, possessions and purses, carcass processing, recovered projectiles and loose gear on the ground. Inspection, deposits, rejected transfers, interrupted work and empty searches produce no new pickup. A queue step forwards the inner command's events and the HUD shows them once. The same title and traits remain on the original item. There is no additional roll or change to the save format.

The recording used scripted menu input in three temporary Windows GPU sessions. The forge used refined steel. The workshop chest held a previously marked pickaxe. The body search rolled gear on recovery. All three checks compared the popup against the pack, confirmed unchanged simulation fingerprints and zero main HUD upload bytes during idle animation, and reopened the saves with the same inventory, artifacts and clock. The GIF crops and shortens the reading pauses. The reference camp now uses the registered wooden chest sprite. The body menu uses selection marks supported by the game font.

Local regression groups covered crafting, storage, combat, recovery, prior gathering behavior, UI navigation, small screens and native GPU presentation. Of 333 checks, 332 passed and the optional EGL canopy test skipped on Windows. The recording ran on a GeForce RTX 4060 Ti. Full release hardening remains separate.

## Gathering in the field

[Watch the full game window](../evidence/pickups/gathering.mp4) · 12 seconds · silent

![A forester gathers birch wood and bark, then an angler lands a channel catfish. Each result appears above the event log.](../evidence/pickups/gathering.gif)

### What the player sees

Each successful pickup shows the item icon, quantity gained and name above the activity log. A single fish also shows its weight. The display lasts three seconds, combines quick pickups and pages up to three stacks at once. Reduced motion keeps it still. It works for gathering, fishing, harvesting crops, collecting water and picking up items from the ground or an indoor floor.

The simulation emits the received quantities when goods enter the pack. A boulder left at the mine face and bundles left on the field do not count toward those quantities. The game delivers notices after the command finishes. They do not change saves, advance time or intercept clicks. The GPU reuses a small texture while the notice moves and fades.

### Gathering regression handoff

- The economy tick test can advance without frontier data. Custody still runs when a frontier and indoor player are present.
- The wooden chest keeps its shallow base and allows 0.15 tiles of clearance at either side. Contact and withdrawal were tested in both directions.
- The conversation test now follows the inline belongings tab and the separate paged document independently. Both paths reach the gift menu, cancel without losing inventory and resume the clock without catch-up.
- Indoor actor rendering skips time-sensitive mourning when the view supplies only a clock label. Two prop checks now verify the new pantry crate and smith rack masks and also exercise their older drawing fallback.

The four affected world smoke groups passed locally. Separate runs covered settlement and economy, village movement, dialogue, harvesting, controls, saved-world loading and GPU presentation. Six optional EGL checks in the GPU group required a different host. The native Windows OpenGL checks ran on a GeForce RTX 4060 Ti.

The footage comes from two temporary worlds in the main game with scripted input and real command results. Both sessions verified the pack against the notice, checked the world fingerprint through the animation and reopened the saved game with matching inventory and time. The GIF crops the field for mobile viewing. No captions were added. Private saves and long-running release simulations were outside this test.
