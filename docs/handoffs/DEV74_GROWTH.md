# Dev74 · Village growth and public works

## What changes in play

Households can fill the last few beds in a town and see a new residence appear along an existing street. A farming town with grain, seven daily market samples below three bread and no working bakery can commission a bakery instead. The construction record names the building and actual public cost. A full village may still stall when it cannot afford the work, has no available crew, lacks a suitable lot or needs the supplies to feed itself.

[Banished's developers](https://shiningrocksoftware.com/game/) describe a settlement where inventory, labor, construction, trade and food choices interact. WORLDSEED implements this with existing public stock, labor reservations and physical plans. The project checks below are game balance decisions. No external solver or new world-generation pass is needed.

- A settlement with at most four spare beds prioritizes housing. An active v12 plan can add at most four lots at most once per 30 days. A project needs at least twelve residents, food stress below 25, one market food unit per resident and a treasury covering twice its 36-copper cost. Three free workers, twelve wood and six stone fund construction. One dressed block substitutes for two loose stones, following the existing masonry process. No commodity is withheld from households or workshops between checks.
- Each property receives its upkeep bill in one stable season per four-season year. Previously, billing every season depleted all three test treasuries before their towns filled. Municipal accounts distinguish payments to public owners from total rent flow. The balance includes actual upkeep, public rent, taxes, guard pay and construction or expedition spending during the civic update. It excludes later faction deductions.
- The existing monthly foundation roll can act at 180 residents or when a village of at least 60 fills 90% of its beds. Local construction takes priority. A group of 12 people or a tenth of the population, whichever is larger, leaves only for an unoccupied prepared site in an already realized neighboring region. The source transfers the full population and funds its workers at the same 55% share as normal labor, plus 120 copper, 20 wood, 15 stone equivalents, ten wheat seed and at least 40 wheat. The source must keep 120 copper and wheat for half its original population. The child inherits copies of law and knowledge. Its physical housing awaits ordinary site activation.

## Ownership and bounds

The monthly settlement lifecycle invokes develop_town. It checks at most 24 vacant 7×7 frontage candidates against terrain, existing land use, roads, actors, structures, storage, crops, piles, animal homes, carcasses, fluids and fires. A successful addition uses the existing parcel, room, door and road planners. Physicalization indexes only the accepted lot and refreshes settlement population, property, security, storage and household bindings. Construction is instantaneous at the monthly boundary. The new civic-upkeep-season RNG namespace distributes bills. Existing found-colony, colony-dir and colony namespaces control the expedition.

SettlementState.development stores at most four completed additions to an existing plan. Missing values load as an empty list. The verifier checks order, parent, rank, counts, structure links and fingerprints. The generated base cache excludes these additions. On a cache miss, the saved original population rank preserves the same base geometry when the current population crosses a rank threshold. Reloading a lot collects no payment. No geography, plan version or save schema bump.

## Evidence

The bounded regression group passed 48 checks in 16.6 seconds. It included tests.test_dev74_growth (12 checks), tests.test_civic_economy_social, tests.test_physical_property_crime_profile, tests.test_settlement_population_bindings, tests.test_settlement_generation_foundation and tests.test_v041.EconomyHardeningTests. The growth tests include a full street connectivity and capacity audit after four additions, inventory conservation including chests and outdoor piles, a blocked lot, mixed masonry, deterministic replay, cache deletion across a rank change, legacy decoding, verifier rejection, foundation funding and a prepared-site refusal.

Three independent SQLite backups of prepared village starts ran 48 consecutive 30-day full-policy offline advances each, equivalent to twelve 120-day WORLDSEED years. The harness used tools.audit_village_life.copy_world, left starting supplies and population untouched, saved each final copy and checked db.verify(). Each verification returned no issues. Before the upkeep and masonry adjustments all three trials produced zero buildings. The revised trials produced six residences.

| Seed | Town | Starting residents / beds | Final residents / beds | New homes | Final public copper |
| --- | --- | --- | --- | --- | --- |
| forest-village | Greenmarch | 26 / 68 | 68 / 68 | 0 | 484 |
| mill-road | Mistbrook | 37 / 68 | 77 / 76 | 2 | 0 |
| rainford | Froststead | 28 / 68 | 80 / 84 | 4 | 332 |

Greenmarch ran out of wood. Mistbrook exhausted its treasury and finished one resident over capacity. Froststead reached the lot cap. A separate high-density probe selected the most populous offered site for forest-village, region (2,4), using the normal generator and intact starting stock. Hollowmarch grew from 134 residents and 124 beds to 136 and 136 after four months, adding three homes. Its save verified cleanly.

A separate SQLite replay saved Mistbrook at month 30, after its first new home and population growth from 37 to 67 crossed the village rank boundary. Two independent backups loaded with and without access to the generated settlement cache. Both kept the original village footprint and rank, 72 beds, identical plan fingerprint and structure IDs, and all 91 property containers and their contents. The geometric audit and both re-saved database checks returned no issues.

These trials exercise the offline economy. Continuous local NPC play uses a different update cadence. They did not produce an organic bakery or daughter settlement. Controlled tests cover those branches. The next useful check is a multi-town trade trial across several eligible prepared neighboring sites, including promotion of a daughter settlement and a newly opened bakery's actual bread deliveries.
