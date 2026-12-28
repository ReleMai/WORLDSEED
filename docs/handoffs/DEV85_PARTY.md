# Dev85 · Companions, combat schools and walking

## Play

- Introduce yourself to a willing adult guard or hunter outdoors. Open **Combat master – party and training** or **Travel together** in the conversation. Recruit or dismiss the person there. Existing commitments such as paid batches and cargo deliveries must finish first.
- Guards teach their unarmed form and the family of the weapon they actually carry in hand. Pick yourself or a known, visible, nearby adult pupil. A 15-minute lesson unlocks the named move and its skill bonus for that family. A stronger form can replace it. A school name comes from the faction, the instructor signs the move, and the rank depends on their combat skill.
- In an encounter, focus on a specific opponent to coordinate one legal approach step or one adjacent strike per available companion per exchange. Retreat steps away from that opponent. Follow calls companions back. A successful parley clears the target.
- Graphical approaches to visible pickups, conversations, entrances and other context actions show each committed step. Press Esc, another key or a mouse button to stop. A new combat threat also stops the walk.

## Simulation and saves

- `systems/party.py` keeps at most four references to existing actors. `CompanionCommand` validates proximity, trust, availability and the player's local reputation. `advance` checks prepared terrain, local traffic and actor-specific passage. It commits one cardinal tile and updates the existing spatial index. Searches visit at most 220 nodes. Travelling uses player tile crossings and simulation ticks. Recovery and tactical reservations suppress ordinary local movement.
- `TacticalCommand` delegates orders to `party.command`. `party.combat_step` selects nearby actors within 12 tiles. `encounter._ally` applies their actual weapon, trained move and rank using the existing combat resolver. Combat school identity uses `combat-school`. Ally attack rolls use `party-melee`.
- `systems/martial_training.py` rechecks each `MartialLessonCommand` against current offers. `specialty_name` and `specialty_bonus` expose learned or instructor forms. Each actor retains one strongest learned form per weapon family, currently ten families. Instructor names stay hidden until introduction.
- Schema 3 uses additive fields with empty defaults. `player_party`, `party_order` (default follow), `party_target` and `combat_forms` live on world state. NPCs also store `combat_forms`. Save validation checks member references, order shape and bounded form records.
- `ui/auto_pickup.py` still routes via real move commands. The graphical callback in `presentation/approach_walk.py` interpolates only the displayed foot for 170 ms per step. It handles input between frames and resets on exceptions. Terminal commands use the same paths without frame delays.

## Limits and checks

Companions travel outdoors. They wait while the player goes inside and leave the party if separated by more than 40 tiles on the same level. There is no teleport, cross-region rescue or ranged companion volley. The player chooses pupils during conversations.

`tests/test_dev85_party.py` exercises training, hidden identities, distance, interruption, retained menu selection, recovery, tactical focus, retreat, recall, validation and a real SQLite checkpoint. The bounded 136-test suite passed across movement, targeting, dialogue, buildings, villagers, combat and save bindings. With the SDL dummy driver, three real approach steps produced 30 displayed positions in 0.55 seconds. An injected Esc cancelled after four frames and one committed step, leaving the pile untouched. A separate representative save with both pupils trained passed `tools/verify_save.py`. Live packaged play and long-duration balance remain outside these checks.
