# Skydive • public rooms, thresholds and civic work

## Layout and access

The two design references were the developer's [Cogmind prefab notes](https://www.gridsagegames.com/blog/2017/01/map-prefabs-in-depth/) and [POLYBOT-7 generation postmortem](https://www.gridsagegames.com/blog/2018/03/7drl-postmortem-part-3-spending-long-map-generation-content/). I adapted their approach to connecting rooms to existing circulation. The shell, front and service entrances, passage clearances and stair landings constrain grouped furnishings before individual decorations are placed.

- Taproom groups pair usable seats with real table edges. The renderer tucks chairs into tables while leaving clearance for the actor's approach. Standing lamps keep 3.2 metres of separation. Ovens avoid both door aprons. Crumbs and flour flecks are visual only.
- Upper inns reserve the landing for circulation. Bed placement skips the hallway and wing alcoves. Doors carry room numbers and mark the current rental. Other rooms block entry. Checkout never traps someone inside.
- Closed room doors occlude current floor sight, people and light. Iron cell bars remain transparent. An authorized approach swings the door. The short-lived open state resets after loading. Saved object memories now include facing with south as the legacy default. The current shell's outward normal determines the player's exterior landing.
- Chapels place pews in two columns facing a votive altar. Mayoral offices have a study, library, sleeping and dining spaces. Existing saved homes, furniture ownership, inventory and exploration remain in place. Grouped placement applies to new floors.
- One narrow repair applies to a legacy inn's generated bunk in a shared passage. At preparation it waits for a vacant floor without leases, resident assignments to that bunk or activity reservations on it. A valid free spot in a guest bedroom must preserve reachability. The bed keeps its original identity and an extra bunk in a bedroom grants no extra room rental. In a copied save, the sleeping guest kept the bunk. After simulated checkout the bunk moved to guest bedroom 2 and the state round-tripped. The original save was untouched.

## Civic work and trade

A mayor walks to the staff side of the desk. While working, the mayor alternates treasury counts and correspondence. The weekly chapter budget still protects the household reserve. Once per working day an available mayor can request missing provisions or workshop materials using current incoming cargo, route availability, source reserves and chapter balances. Freight scoring uses the existing SOURCING kernel. The chosen correspondent provides the initial quote. Another carrier can fulfill the public order. Only an actual pickup transfers stock and copper. The NPC's existing backstory retains a day stamp and at most one correspondent. Current activity shows a pending letter or the treasury count.

First-shift placement runs on activation. Ordinary resident binding now leaves the farmer near their home, preserving v20 and v21 landing rules. Training assignments favor clear lateral positions at the actual yard fixtures. A guard needs cardinal reach on the same level for skill credit.

## Art

Seven original PixelLab objects were assembled as south, west, north, east sheets in `worldseed/assets/sprites/interiors/skydive/`. The four views of each were checked. Existing generated object families remain separate.

| Sheet | Pixels | PixelLab object |
|---|---|---|
| hearth | 512 × 128 | 3ef618c4-d216-4faa-9ca5-520375cede04 |
| pantry | 512 × 128 | e1aa63c5-45a4-4a98-8489-52b633fd49af |
| doorway | 512 × 128 | 9b5556ac-ee84-4ca8-a42b-67836b4e57aa |
| door_latched | 512 × 128 | 328f3130-95c9-4483-906f-cc5faad69d68 |
| door_closed | 512 × 128 | 9d311f80-13b2-467d-bb52-5029ec09bc46 |
| hamper | 384 × 96 | 9669163c-2473-48f9-84a3-4c8ebefb337d |
| mayor_desk | 384 × 96 | ee3e369c-cf71-4fb8-9af8-e5f44d1f42b8 |

## Verification

- A bounded layout sweep exercised 65 rectangular and stepped public buildings, 84 floors and 102 seat approaches. Tests cover both exits, seat availability and routability, lamp spacing, clear apertures, upstairs beds, room leases, door sight, repeatability and serialization.
- A read-only SQLite backup of Ironshore supplied real prepared shells for isolated tests. The 1080p OpenGL trial generated fresh public interiors in memory, rendered the taproom, rental floor, bakery, trading hall, shrine and study, assigned the manor watch and walked the mayor to work. All eight tested exits landed directly outward from their own thresholds. The save verifier passed on the copy.
- In separate freshly prepared premises the unlocked Brass-tapped tavern bar held brown ale, hop beer, red wine and rye whiskey. Two assigned merchants walked behind their counters and quoted 11 and 10 distinct goods respectively. The checks used the actual buyer offer list. Existing depleted or private storage was not automatically overwritten.
- All 16 cardinal approaches to the four copied training fixtures admitted the guard's movement sweep. One scheduled watchman reached the lateral tile at a dummy, took the training swing posture and progressed from 5 to 10 melee XP at completion. The fixture footprint stopped movement into it.
- The full-state Ironshore replay in `tools.bench_skydive` produced identical Python, Blood and verified results at 1×, 4× and 8× after the desk-side rule was shared between runtimes. The adapter continued using the same general four-face search. This was a development check, with no long soak or release certification.
