# Gathering in the field

[Watch the full game window](../evidence/pickups/gathering.mp4) · 12 seconds · silent

![A forester gathers birch wood and bark, then an angler lands a channel catfish. Each result appears above the event log.](../evidence/pickups/gathering.gif)

## What the player sees

Each successful pickup shows the item icon, quantity gained and name above the activity log. A single fish also shows its weight. The display lasts three seconds, combines quick pickups and pages up to three stacks at once. Reduced motion keeps it still. It works for gathering, fishing, harvesting crops, collecting water and picking up items from the ground or an indoor floor.

The simulation emits the received quantities when goods enter the pack. A boulder left at the mine face and bundles left on the field do not count toward those quantities. The game delivers notices after the command finishes. They do not change saves, advance time or intercept clicks. The graphical client retains up to 24 distinct item and weight combinations. The oldest drops out if that limit is exceeded. The GPU reuses a small texture while the notice moves and fades.

## Regression handoff

- The economy tick test can advance without frontier data. Custody still runs when a frontier and indoor player are present.
- The wooden chest keeps its shallow base and allows 0.15 tiles of clearance at either side. Contact and withdrawal were tested in both directions.
- The conversation test now follows the inline belongings tab and the separate paged document independently. Both paths reach the gift menu, cancel without losing inventory and resume the clock without catch-up.
- Indoor actor rendering skips time-sensitive mourning when the view supplies only a clock label. Two prop checks now verify the new pantry crate and smith rack masks and also exercise their older drawing fallback.

The four affected world smoke groups passed locally. Separate runs covered settlement and economy, village movement, dialogue, harvesting, controls, saved-world loading and GPU presentation. Six optional EGL checks in the GPU group required a different host. The native Windows OpenGL checks ran on a GeForce RTX 4060 Ti.

The footage comes from two temporary worlds in the main game with scripted input and real command results. Both sessions verified the pack against the notice, checked the world fingerprint through the animation and reopened the saved game with matching inventory and time. The GIF crops the field for mobile viewing. No captions were added. Private saves and long-running release simulations were outside this test.
