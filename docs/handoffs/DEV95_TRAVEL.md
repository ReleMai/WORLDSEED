# Dev95 · Overland travel and frontier patrols

## Using the map

Open the world map and choose **Fast travel**. Click a direction once per neighboring hex. Zoom back below 64 cells across or choose **Local view** to resume on the ground at the player's real position. Escape returns to the parent atlas and retains its selection. Journal placement remains read-only. The existing survey gains hex outlines at 64 cells across, gold edging for known town centers and current, visible sprites. Right-click a sprite for local actions. Right-click ground to pin it.

## Authority and limits

- `world/hex_grid.py` assigns 120 tile centers per pointy hex. `ui/atlas_*.py` draws the existing survey, with current actors admitted from local indexes and checked again on click. At dense zoom, nearby sprites spread out on tethers and very crowded groups may require zooming in.
- `HexTravelCommand(actor,q,r)` returns a `Leg` on `TickResult.travel`. The command in `systems/hex_travel.py` uses `hex_path.py` for bounded local routing, then checks sight, passability and occupants on real cardinal steps. It advances one game minute per started four steps, plus one food per started 16 and one water per started eight. The clock and local simulation still apply normal costs. Travel stops on critical reserves, injury or a hostile interception. A detour is limited to 32 steps. Deep water, tolls and blocked routes may require local play.
- A non-owner stops adjacent to the actual gate and resumes locally. A player owning the settlement or ruling its faction may continue through a legal gate in travel mode. Solid walls remain solid. A wall without a visible gate prompts a local search.
- `hex_encounters.py` uses current sight, wildlife intent, district hostility and stealth. Approaching enemies stop at five tiles where possible. A close enemy already present stays in place. No free combat strike on handoff. Held sprint inputs clear across the travel overlay.
- `frontier_patrol.py` handles specialist blows, patrols, short-range challenges and guard clashes on the existing fixed AI tick. `frontier_raids.py` uses the same road trace as caravan trade. A successful raid physically transfers one commodity from cargo or market to the carrier. A surviving carrier must reach the loot tent to stock it. District cooldown is eight game hours. These encounters run in active local simulation.
- At melee range a patrol can take a wounded rival below 18 HP from the same district into custody. A raider, lookout or outrider must be within one step of the prison entrance. A guard or scout must be within one step of the stockade. The building must already be prepared with an accessible door and a vacant cell. The patrol uses `custody.hold`, preserves wounds and inventory, and reports the capture only if both actors were visible. Party members, active tactical combatants and the bounty captain are excluded. There is no distant prisoner transfer or escort simulation.
- No new travel history, route cache or save version. The district's `raided` minute, `parley`, ordinary NPC task and string `backstory["plunder"]` survive through existing serialization. New deterministic namespaces are `frontier-beat`, `frontier-clash` and `frontier-raid`.

## Verification

Bounded development checks passed for compilation, 69 map, travel, patrol, combat and wildlife tests, plus 68 caravan, encounter, party and walking integrations. New coverage is in `test_hex_travel`, `test_atlas_travel`, `test_frontier_patrol` and `test_ui_rc2.AtlasTravelNavigationTests`. A copied campaign ran ten travel commands and 70 further game minutes, reloaded at the same clock and position, and passed `tools/verify_save.py`. A real map right-click on a visible company member opened local context without moving the player or advancing time. These checks do not cover a full release soak.

The capture follow-up adds three patrol tests with generated prison and stockade layouts, including save round-trip, lock and capacity checks, distance, district membership, health and quest-target protection. Both `test_frontier_patrol` and `test_frontier_company` passed together.
