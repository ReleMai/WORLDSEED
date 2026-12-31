# Working waterfronts and larger settlements

## Where to find them

Create a new world and try the capital start with seed `worldseed-market-0`. Silverhaven's shipyard has a street entrance at (−1093, 631). Walk east to the loading point at (−1079, 633). The ocean shipping lane begins one cell farther east. The town accounts in the visited settlement's register show population and housing. The atlas uses the same buildings and roads as the local map.

## What the survey owns

Settlement plan version 21 retains the existing terrain, hydrology, coast, regional competition and strategic road contracts. Previously saved settlements, including unexplored v20 settlements, keep their recorded survey version. Missing settlement metadata still selects v10. The save schema and geographic versions stay unchanged. No new random stream or save table is required.

- `civic_leagues.endow` scales founding shares by three for ordinary charters and two for capitals. It scales the founding stock and treasury before local withdrawals. Founding shares still determine rank, so a hamlet with more people stays a hamlet. The upper bounds are 525 people for non-capitals and 1,200 for capitals.
- `settlement_quarters` and `settlement_districts` extend the original faction and terrain profiles. Paired avenues are separate traversable polylines. Water, slope, reserves and walls can narrow or end them. Urban sites with limited accessible frontage retry clipped street runs once and favor small residential lots over duplicate workshops. The residential survey targets up to 360 home lots in a single region.
- `generation.active_households` can identify up to 180 existing residents including those already present, subject to housing and population. Their purses come from the town. Unrepresented residents remain in the regional ledger. Arrival at a port never adds extra people to the population.
- `ocean_routes.port_approach` supplies the exact prepared ocean endpoint. A district needs a connected dry deck of at least four cells, a path to the existing street network and a legal industrial parcel within 32 cells of the landing. The quay is a public work with a gangway, two porter positions and a sailor position. A destroyed quay blocks trade until repair. Natural landings without a suitable district keep the existing shipping rules.
- The shipyard uses an enclosed workshop with a carpenter bench, a stable property, a supply crate, interior storage and work hours. New shore workers bind to these plan IDs. `harbor_district.harbor_site(skeleton)` reads the live structures and returns `shipyard`, `dock`, `warehouse` and `pier`. The two positions are outdoor work points. A missing or destroyed facility suppresses the pair. No view or hover path performs the survey.
- The Blood building and construction adapters handle frontage, worksite searches, walls, fixtures and room geometry. Both accept v21 in the preview. Python owns the survey, lots, workforce selection, physical projection and existing save format. A native test compares the complete resulting waterfront plan against Python with fallback disabled by assertion.

## Bounded checks

On the same forest test profiles with founding prosperity 72, the v20 and v21 surveys produced the following counts. Structures include open works and market booths. Street cells count the union of all road polylines. All eight layouts passed `inspect_skeleton` with required resources enabled.

| Charter | Population v20 → v21 | Structures v20 → v21 | Street cells v20 → v21 | v21 housing |
|---|---:|---:|---:|---:|
| Hamlet | 17 → 51 | 32 → 45 | 451 → 912 | 84 |
| Village | 42 → 126 | 51 → 88 | 785 → 1,319 | 192 |
| Town | 122 → 366 | 83 → 177 | 1,693 → 4,344 | 544 |
| Capital | 509 → 1,018 | 223 → 416 | 3,530 → 8,795 | 1,438 |

The forest capital has room for its complete population. The island and the neighboring shore demonstrate how geography changes that outcome. A separate survey at Ashridge's regional anchor yielded 91 structures, housing for 232 people against a founding population of 156, and a dry pier at (-1922, 314). Its layout audit found no faults.

Silverhaven is a constrained island. Its plan contains 90 structures, 1,732 street cells and housing for 153 of the 1,018 residents. The active roster includes two dock porters, a sailor and a carpenter assigned to the shipyard. A cardinal passability search on the reloaded world found a 16-step route between the loading points. Both directions of the Ashridge sea lane were open. The new save began with zero commissioned vessels. An open lane alone does not demonstrate a shipment.

The 178 distinct targeted checks across the district work include `tests.test_harbor_district`, `test_blood_buildings`, `test_blood_settlements`, `test_blood_preview`, `test_ocean_routes`, `test_dev49_civilization_siting`, `test_dev50_settlement_access`, `test_dev80_plans`, `test_dev80_capitals`, `test_rc14_hydrology`, and the settlement foundation, population binding, profession yard and atlas suites. The new coverage exercises cache reload, order independence, isolation by water, quay destruction and repair, storage, crew assignments, housing, parallel streets, account visibility and full-plan native parity. Creating the disposable capital with the Python market fixture took 78.5 seconds in one run on a single pinned logical CPU. Both that save and a legacy v20 market save passed `tools/verify_save.py`.

## Limits and next checks

Terrain can restrict actual housing far below total population. In particular the Silverhaven example needs long-term monitoring for housing pressure, outbound migration and food imports. The survey counts physical rooms. It grants no extra beds for potential upper floors because a valid stair and landing must exist first. The fixed cap on named residents limits local load. A larger map increases startup work and the number of possible active workers. These generation and route checks do not measure live frame times or establish a 60 FPS result. The next playtest should follow commuting, unloading and resupply through rush hour in a constrained harbor and a large inland capital.
