# Dev82 · Merchants at the gates

Start a new Capital or Village world to see the new streets. Earlier towns keep their recorded geometry. The caravan artwork and leader conversations also work with previously saved shipments.

## Streets and blocks

The v14 planner keeps the same regional road graph, culture, resource sites and common. At foundation, `settlement_quarters` uses the stable `settlement-quarters-v14` domain, settlement identity, morphology and local culture to choose among terraces, a long spine, staggered crossroads, paired courts and a crescent. Buildable ground guides the major axis. Street lengths and offsets vary within each profile. Farmers get the first chance to reserve land, and streets can only attach to the surveyed network.

`Districts.lots` moves the market and watch between sectors and allocates housing across four bands on each axis. In cramped cities, narrow street-facing houses take precedence over larger plots. Auxiliary inns, bakeries, workshops and weaving houses serve the same settlement economy. Capacity still comes from accepted buildings, never the target population. A constrained site can have outlying homes or a shortage of beds.

The survey and frontage lists are temporary. Gates, buildings, parcels and streets use existing stable plan records. No new save schema, recurring economic batch or per-frame planning is involved. Materialized gates retain their span position for live art and observed memory, so side gates keep an open road and adjoining lanes share one overhead beam. Gate starts prefer staffed approaches with a clear view. Detailed notes cover [survey and diversion](DEV82_WALLS.md), [wagon art](DEV82_ART.md) and [conversations and transactions](DEV82_DIALOGUE.md).

## Checked generation

Three independent capital starts were surveyed on prepared terrain. For each, one connected perimeter included four three-lane gates and eight towers. No local street intersected a solid defense, no wall or street cell lay in water, and the scheduled roads kept their regional bindings.

| Capital | Seed text | Residents | Housing | Perimeter cells |
| --- | --- | ---: | ---: | ---: |
| Greenrest | carters | 523 | 559 | 646 |
| Ironmarch | copper | 427 | 440 | 588 |
| Ironford | lantern | 408 | 444 | 590 |

The equal-size and small-site regressions check street diversity, population capacity, housing distribution, gate appearance and reproducibility. The 73-test generation and caravan group, 194-test integration group, 134-test settlement and profession group, 25-case layout audit, content and visual audits and 120-day single-seed simulation passed. Coastal stress cases include deliberately unbuildable ground. Between those extremes and the sample worlds, the planner must favour a legal site over guaranteed housing.

A Windows interpreter exited during concurrent world generation and a test fixture's production-site search. The complete affected 194-test group passed in isolation. The failure has no confirmed cause. A separate broader UI selection exceeded its time budget, with the targeted navigation, live rendering and dialogue groups passing. These are development checks. Extended campaign and full release validation remain separate.
