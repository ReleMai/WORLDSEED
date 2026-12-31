# Wound care, workshops and the Atlas

[Launch the Blood preview](../../RUN_WORLDSEED_BLOOD_PREVIEW.bat) · [Health](HEALTH_PANEL.md) · [Territory and weather](ATLAS_BORDERS.md) · [Public furnishings](FURNITURE.md)

## What to try

| Screen | How to use it | Preview |
| --- | --- | --- |
| Health | Open External Wounds or Internal Wounds. Right-click a wound mark, a wounded body row or the selected injury below the figure. For multiple injuries in one region, use the arrows to choose one first. | [Cut with supplies](../evidence/guild/wounds.png) · [No viable actions](../evidence/guild/care-empty.png) |
| Nutrition and Illness & Recovery | Review recent meals and recovery conditions. To take medicine for a symptomatic infection, use **Treat illness** on an herbal tonic in Inventory. | [Treatment rules](HEALTH_PANEL.md) |
| Inventory | The top strip shows slots, items, carried copper and separate gauges for weight and volume. Find, sort or filter the pack, inspect a stack and switch to Gear without leaving the window. | [Loaded pack](../evidence/guild/inventory.png) |
| Crafting → Workshops | Stand next to a station. Its illustrated sign shows one input and the main product. Missing inputs take priority. Wide windows show up to three ingredients per row. Hover over one to see its units. The scrollable order detail shows every requirement. | [Forge](../evidence/guild/forge.png) · [Compact loom](../evidence/guild/loom.png) |
| Atlas → Influence | Inspect known land to identify the controlling faction or confirmed wilderness. Gold borders separate authorities. Amber strokes show contested territory. Unexplored cells stay hidden. | [Controlled frontier example](../evidence/guild/claims.png) |
| Atlas → Weather | Turn on the six weather symbols and inspect a reading. Leave Influence on to compare conditions with the territory. | [Silverhaven](../evidence/guild/weather.png) |
| Public interiors and piers | Visit a newly furnished tavern, shrine, shipyard, fishery, barn or jail. Look for the keeper's counter, dice table, cargo fittings and storage. Existing furnished rooms retain their layouts. | [Taproom](../evidence/guild/inn.png) · [Furniture catalog](../evidence/guild/furniture.png) |

The previews are in-game panel renders and a contact sheet. They use prepared characters, inventories, workstation data and rooms. The four-territory example uses a synthetic survey to show several boundaries at once. A real region may show only one claimant.

## Design and maintenance

- Health keeps the clinical body illustration stable during hover. The cursor highlights the existing region. Right-click checks both the selected wound and carried supplies. The command checks the current record again. Untreated cuts and slashes with remaining severity can be bandaged even after bleeding stops. This shared care rule also applies to NPCs.
- `app.py` exposes treatment through the item action in both inventory interfaces. Consumption still belongs to `TreatDiseaseCommand`. The existing disease system chooses the most severe symptomatic infection. Inventory has no separate medicine ledger.
- `ui/guild_art.py` slices seven icon sheets and the frame once per cached size. The eight source sheets, 128 scaled icons and six frame sizes are bounded caches. `leatherwork.py` and `item_browser.py` keep the pack hit targets, transfer rules and quantity controls. The workshop header and signs reuse the existing navigation, station availability, order allocation and job queue.
- `ui/trade_signs.py` maps the 13 workstation profiles to their own artwork and trade vocabulary. These include the campfire, forge, carpenter's bench, millstone, bakery oven, butcher's table, tanning frame, loom, pottery wheel, brewery, herbalist's table, masonry bench and smoke rack. Station tabs and order controls use a consistent layout. Add a sign and art cell with each new core profile. Unknown profiles get the generic bench.
- The Atlas keeps the existing survey and travel hexes. Hexes crossing a regional control line split at that line. Missing information never proves wilderness. See the linked Atlas note for discovery and rendering limits.
- No new save fields, geography versions, independent simulation ledger or random streams. Item counts, wounds and room furnishings use existing persistence. Updated artwork applies to old interiors. Additional furniture appears when a room is first furnished and has enough clearance.

## Art and packaging

PixelLab reported 60.5 generations before the work and 38.5 afterward. Twelve small sheet requests plus one reusable frame consumed 22 generation credits. The sheets supply 30 interface illustrations and 20 fitted furniture cutouts. The source frame and interface sheets live in `worldseed/assets/guild`. Five source furniture sheets live in `tools/art/furniture`. See [Public furnishings](FURNITURE.md) for the export commands. The package manifest and Windows bundle verifier cover all 28 runtime art files in these two collections.

## Development evidence

- Compilation passed. The targeted runs contained 511 distinct passing tests across graphical UI and navigation, wounds, workshops, item art, packaging, Atlas, traffic, interiors, storage, taverns, harbors and GPU presentation. New coverage lives in `test_guild_panels`, `test_health_panel`, `test_atlas_borders` and `test_public_furnishings`.
- The first Windows gate caught a hard-coded selection color. The active inventory outline and diamond now use the theme accent. All 80 tests in the floating interaction group passed locally with the correction, including the retained selection check in `test_inventory_browser`.
- A hidden 1920 × 1080 main-game session on a GeForce RTX 4060 Ti with a disposable checkpoint and the Blood preview exercised Pack, Gear, all four health pages, wound actions, Weather and Influence. The SDL event tests separately exercised right-click, cancellation, stale wounds and consumption. Software captures covered compact windows and a 2560 × 1440 Atlas.
- A fresh capital generated two taverns with eight new fixtures. Preparing the floors again preserved all eight. Their IDs, types and coordinates matched after a save and reload, with zero state validation issues. A separate GPU check entered a generated tavern through the door, walked around the furniture and rendered 25 frames without altering the simulation during rendering. The capital and seven isolated interior databases passed `tools/verify_save.py`.
- These are targeted development checks. Manual play with a physical mouse, a changing frontier and a newly packaged release remain separate checks. No frame-rate claim follows from the short GPU session.
