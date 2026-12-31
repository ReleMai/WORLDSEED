# Ore grades from vein to forge

[Mine to harbor](MINE_TO_HARBOR.md) · [Specialist contracts](SPECIALIST_CREWS.md) · [Powered drainage](POWERED_DRAINAGE.md)

## What to try

Mine iron or copper. The loose pieces and any boulder from the same face start with the same grade. Open inventory to see how many pieces belong to each grade. The first displayed grade is the next marked piece that will leave the stack. Cargo and trade windows also identify marked lots.

Put a boulder down. Under **Hands & cargo**, chip it with a held pick or sledgehammer, or place it beside an ore crusher. The table shows how each method processes three pieces of grade 65 ore.

| Method | Game minutes | Yield |
| --- | ---: | --- |
| Pick | 18 | 3 at grade 65 |
| Sledgehammer | 9 | 3 at grade 65 |
| Ore crusher | 5 | 5 at grade 77 |

Crushing adds 12 grade points up to 100 and recovers two extra pieces once per boulder. Chipping preserves the existing grade. A failed attempt leaves the load untouched. A filled crate or barrel uses the ordinary cargo transfer rules.

| Grade | Name | Price factor in grade-aware trades |
| --- | --- | ---: |
| 1–39 | Lean | 80% |
| 40–69 | Standard | 100% |
| 70–89 | Rich | 120% |
| 90–100 | Bonanza | 150% |

Price factors apply per piece before the marked runs are added together. Other existing price rules still apply. Unassayed stock uses the ordinary price and grade 50 in a furnace charge. Bulk route planning still uses commodity prices.

## Material flow

- Each mined face receives a stable signal from the ore type, local four-by-four lode, exact face and depth. Experienced miners select cleaner pieces. Water at the worker's feet reduces the result. A miner must successfully remove material from a real face before the carried ore receives a grade.
- Marked pieces leave the stack from highest grade to lowest, followed by ordinary stock. Moving two rich pieces leaves the remaining lean pieces unchanged. A charge uses the quantity-weighted average of its actual ore inputs. An unfinished order holds the selected pieces until completion. Washing iron or making copper granules carries that grade forward.
- Smelting changes the existing heat's purity by half the grade rounded down, less 25. A grade of 50 therefore preserves the legacy result. Rich feed also lifts the quality ceiling. The metal batch records the input grade alongside carbon, temperature and purity. The existing metal treatment and forging rules consume that batch.
- Named smiths, physical workplace stores, artisan orders and bulk town smelters use the same calculations. A bulk order pools only charges containing marked material. Three grade 90 pieces and one ordinary piece supply two iron charges at grade 80. Any further ordinary charges remain ordinary. Batch metadata is retired when metal is spent. The grade system creates no additional town production.

## Ownership, persistence and native boundary

`worldseed/systems/ore_quality.py` owns ore-specific labels, face sampling and charge selection. The historical `meal_grades` save key already stores sparse counts by holder, item and grade. Ore, washed fragments and copper granules reuse those transfers through workers, stores, cargo, markets, unfinished crafts and ships. The physical inventory owns quantity. Grading adds at most 101 grade keys per marked stack and empty rows disappear. Metal continues to use `MetalBatchState`.

The existing verifier now rejects orphaned ore holders and marked counts above physical stock. SQLite verification checks the separate player inventory. Old saves without grades need no migration. New deterministic hash domains are `ore-lode` and `ore-face`. Furnace rolls retain `smelt-copper` and `smelt-iron`. No geography or schema version changes are required.

Blood `ws_industry_v1` mode 5 implements assay, chipping, crusher concentration and recovery, and copper and iron furnace calculations. `worldseed.systems.industry.ore` is the integer Python reference. Inputs are operation, local mineral signal or charge grade, depth, skill, water, base purity and carbon. Outputs are grade, extra recovery, purity and metal quality. Python still owns deterministic spatial hashes, furnace rolls, locations, permissions, inventories, transfers and persistence. Inventory inspection is read-only.

## Checks and limits

`tests.test_ore_grades` covers mixed stock, successful and blocked processing, crate transfers, read-only inventory details, metal grades, reserved orders, physical and aggregate production, named smith sales, miner deposits, shipping, malformed holders and saved stock ceilings. Native parity compares 7,290 boundary rows and the full resulting states for an autonomous mining trip and a player mining, crushing and smelting sequence. Both native replays require zero worker errors and fallback calls.

On Windows with Python 3.14, the two final groups passed 84 and 68 tests respectively. That includes all 12 new grade tests. The native runs matched Python with no fallback or worker errors.

```powershell
python -u tools/run_ci_check.py --name ore-materials --timeout 160 -- py -3.14 -X faulthandler -u -m unittest -v tests.test_ore_grades tests.test_phase4_miners tests.test_property_and_meals tests.test_blood_cargo tests.test_blood_industry tests.test_workplace_logistics tests.test_crafted_item_lifecycle tests.test_crafting_quality_progression tests.test_crafting_expansion
python -u tools/run_ci_check.py --name ore-economy --timeout 165 -- py -3.14 -X faulthandler -u -m unittest -v tests.test_specialist_crews tests.test_phase4_professions tests.test_blood_harbor tests.test_dev70_workshops tests.test_blood_fleets tests.test_dev75_exchange tests.test_economy_routines_transactions tests.test_npc_production_economy
```

A disposable SQLite save with grade 37 and 84 lots on the player and town, plus a grade 64 boulder, survived reload and passed `tools/verify_save.py`. The test fixtures establish these flows. Long-run metal stock growth and player-observed price balance still need a longer village study.
