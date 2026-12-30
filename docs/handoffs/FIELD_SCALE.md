# Fields, seed freight and dairy

## Growing real fields

In two v18 starts only 16 crops emerged across four prepared fields. The bottlenecks were a 25–68 seed founding grant shared among the crops, followed by planting at most one third of each remaining stock, capped at eight beds per parcel. The renderer was showing the actual planted cells.

New settlements use settlement-plan v19. Geography, hydrology and routing versions are independent. Saves pinned to v18 keep their original starting stock and first-row rules. A visit never upgrades those fields. Existing workers can still reap, purchase and plant on their empty cells.

* `generation.py` calls `farm_compounds.endow_farm` once for a new farming settlement with a real environmental survey. It tops up the founding grant across locally suitable species. The base seed budgets are 20 for a homestead, 84 for a hamlet, 248 for a village, 428 for a town and 696 for a city. Multiply by (60 + half the soil fertility + one fifth of founding prosperity) percent. Neither an initial harvest nor subsequent income is credited here.
* `sow_first_rows` consumes one actual seed per in-season planting on approved plowed cells nearest the entrance. Coverage depends on parcel fertility and founding prosperity, capped at 90%. It retains an eighth of available stock or one seed at that moment. Other buyers and workers can subsequently use that reserve. Roads, structures, containers, old soils, channels and player property are excluded. The existing `founding_fields_sown` flag prevents a second grant of plantings.
* New beds on surveyed land use `cultivation.sow(..., field=parcel)`, including player and NPC sowing. Soil nutrients and finite root and deeper water depend on measured wetness and fertility. Replanting retains depleted nutrients, water and disease. The farm readout shows the reserve. Previously stored soils and unsurveyed gardens default to zero deep capacity. The two additive integer fields on `SoilState` satisfy `0 <= subsoil_water <= subsoil_capacity <= 240`. No database schema bump or automatic terrain migration.
* `field_cycle.grow` charges stored root water before deeper reserves. Rain overflow can replenish the deep layer. A hot dry season can still kill an unworked planting. The optional Blood husbandry operation 6 mirrors the expanded calculation. Older operations remain available. Identical numeric packets share one calculation, then every distinct plot and soil receives its own result. Native verification compares the expanded outputs with Python.
* `field_weather.FieldWeather` groups identical integer climate inputs and advected front coordinates for one weather window. Each group reads the ordinary weather service. Local temperature, roof and season checks remain authoritative. Immutable climate surveys are warmed during preparation. Survey and group caches are transient and each capped at 8,192 entries. Custom weather, legacy generators and small beds keep the regular path.

## Working the land

A farmer can reserve a walk along up to four adjacent ripe plants. Each still needs its own movement, timed action, position, valid title, reservation and crop check. A single storage trip then carries the batch and recovered seed. The priority of seed saving no longer preempts urgent harvests. Water stored below healthy beds postpones unnecessary flask runs. Named labor and deposits still use `professions.py`, physical inventories, job reservations and the existing storage and commerce records.

If an appropriate parcel is empty and local seed is unavailable, the work planner can request up to 24 units through `caravan_orders.request_seed`. Scoring does not place an order. A pending order causes a wait and retry. Receipt at town stock still requires the worker's normal paid purchase. With no supply, route or funds a field may remain fallow. Neither a delivery nor a sale is guaranteed.

Herders and farmers use a pen job and a live adjacent domestic animal. They must have feed. Hunger and thirst after care must each be at most 50 for a product, and one animal can yield at most once per day. Cows give milk, hens give an egg and sometimes a feather (deterministic `molting-hen` namespace by animal and day), and sheep yield wool with a shears bonus. Pigs receive care only. No separate animal stock ledger is created.

The new items `core:milk` and `core:egg` have separate 64×64 icons from a single two-item PixelLab workbench sheet, without a paid generation. Both enter player cooking, NPC sales, storage and freight. Milk with barley meal produces grain porridge. Egg with cornmeal makes a griddle cake. These use existing finished-food IDs and real inputs in both recipes and settlement processes. Dynamic cooking also accepts milk in porridge, egg in broth and both in stew.

## Observed behavior and limits

A private village start using seed `worldseed-market-1` produced Mistfield, population 34, four parcels and **230 planted beds**. Moving only the observer to the farmer's workplace kept nearby work active. After 72 hours of full-policy offline advance, 58 beds were ripe. Nine more one-hour advances showed eight completed harvests, two deposits totaling 17 beans and eight seeds, and one output sale. The farmer's purse went from 15 to 30. The authority trace matched Python at all ten checkpoints in verified Blood mode with no reported kernel errors or fallback. This checks a real shift, not annual self-sufficiency. Offline growth uses the game's coarse cadence and need not equal hourly advancement.

A separate unassisted test ran only hourly crop inputs and growth for 120 hours on private copies of that start. Python, Blood and verification ended with matching crops and soils, 173 ripe plants and 57 at zero health after a dry spell. All 120 verification batches passed. The table reports elapsed CPU-side wall time for the first 30 hourly updates, with no rendering. The starting comparison already used v19 crops and the expanded water rules.

| Phase | Before grouping / packing | After |
| --- | ---: | ---: |
| Python weather inputs, mean | 6.19 ms | 0.59 ms |
| Python weather inputs, p95 | 13.52 ms | 1.22 ms |
| First weather input pass | 23.42 ms | 1.22 ms |
| Blood growth including transfer, mean | 1.08 ms | 0.60 ms |

The optimized native batch still cost more than direct Python growth (0.40 ms mean) at this size. Preparation absorbs initial climate sampling. These are sampled component costs, separate from whole-frame performance. Exact physical jobs remain local to active workers. Large fields can outpace a single farmer's harvesting capacity. Additional seasonal labor and irrigation infrastructure are promising next steps.

## Verification

`tests/test_field_scale.py` covers rank, paid planting, version pinning, owner exclusion, soil persistence and depletion, exact weather across fronts, native parity over hourly and coarse updates, seed ordering, harvest trips, pen-to-storage products, cooking and workshop consumption. The Windows DLL test skips where no native library is installed. A 205-test integration run and a separate 88-test generation run passed. Their coverage overlaps and includes historical version pins, market wards, deterministic layouts, item sprites, industry and caravan integration. Content audit and representative v19 save verification passed.

A bounded local check from the repository root is

```powershell
python -u tools/run_ci_check.py --name field-scale --timeout 180 -- python -u -m unittest -v tests.test_field_scale tests.test_blood_husbandry tests.test_market_wards tests.test_caravan_orders tests.test_item_asset_catalog
```
