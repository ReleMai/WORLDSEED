# Blood kinship and inheritance

## Playing and inspecting

Open an introduced resident's profile and choose **Family**. The page follows every known parent, child and marriage link. Each entry names its connecting relative, including second parents, earlier spouses, siblings and more distant branches. Use the normal document controls to page and Esc to return to the selected profile tab. **Relations** now pages through all learned relationships. **Overview** shows the current career. The World Console person record also contains a **Family tree** section.

Undiscovered people have no exposed names or IDs in the tree. An unknown relative ends that branch until the player learns their identity. Reading a page never runs a simulation step, changes discovery, loads a region or creates relatives.

## State and lifecycle

- `worldseed/systems/family.py` groups living residents by town once every 30 days. Meetings consider up to three following neighbors in age order. New unions exclude close relatives sharing a parent or grandparent and people sharing the same recorded founding line. Partners must be living adults present in the same settlement. Mutual affection, trust, fear, shared interests, age and economic stress influence courtship.
- `family_links.py` assigns compound surnames from 24 roots and 24 endings using the town culture and lineage. It preserves named introductions, authored names and existing lineages. Children carry a parent's surname. Family links use resident IDs, so migration, changing work, aging and death leave the record intact. Sibling and grandparent ties also affect the existing social and defense logic.
- A couple needs a full year between births and cannot add more children if either already has four. Health, age, homelessness, town food stress and household hardship constrain births. Each child joins one real household, with a parental home only when that property has capacity. Existing budgets and paid deliveries stay intact when spouses live separately.
- The birth path limits represented living residents to the smaller of known housing capacity and 96 per settlement. Without a prepared capacity it uses 96. Ordinary aggregate population remains in the town ledger. Death records and family edges persist for named actors. The tree stores no transitive ancestor lists and consults no global NPC scan when opened. Named ancestry therefore grows with actual family records, including deaths.
- `family_estates.py` distributes the deceased's actual purse among the surviving spouse and the first living descendants on each branch, with one equal share per person. Any extra copper goes in stable order, spouse first. Without these heirs the system considers surviving parents, then siblings, then the town. A person with neither heirs nor a town retains their unclaimed purse. Transfers across household boundaries update expense and income history. Titles prefer resident heirs and follow existing settlement claims. Registered properties, doors, private storage, interiors, fittings and the owner's matching keys change hands together. No extra keys, goods, apartments or positions are created.
- Natural and illness deaths settle immediately. Combat bodies retain their purse for the existing 48-hour loot window. At the next qualifying family update, inheritance uses only what remains. Inventory and committed cargo stay with their existing owners and transfer rules. A surviving partner can remarry without losing earlier marriages.
- NPC save additions are `birth_minute` and `estate_minute` (default -1) plus `marriages` (partner ID to minute, default empty, -1 for an undated union). Existing NPC serialization captures these fields. Missing legacy dates remain unknown and pre-existing natural deaths are never paid again. The verifier rejects invalid dates and missing marriage references. Geography and schema versions are unchanged.
- The new RNG namespace is `lineage-surname`. Existing domains include `existing-spouse`, `marriage`, `birth`, `child`, `npc-death`, `grave-x` and `grave-y`. Founding and courtship use stable actor ordering. The original project models parenthood as a household relationship. The simulation does not model pregnancy, biological parentage or a player marriage command.

## Blood execution

`tools/blood_terrain/kinship.blood` exports `ws_kinship_v1` with three i32 slices. The header carries stage and purse. Stages 0 through 2 take twelve words per pair and return one marriage, courtship or birth decision per pair. Stage 3 takes stable heir ranks and returns the exact shares, including odd copper. `tools/blood_terrain/kinship.py` binds the kernel within `kinship_batches(sim, client, verify=False)`. Invalid replies fall back before the affected payment or decision is applied. Verification checks against `worldseed/systems/family_rules.py`. Python retains graph traversal, random draws, history, property authority and state writes. The existing society kernel handles mortality.

## Validation

Isolated Blood check, test and release DLL compilation passed. The integrated worker then passed 84 targeted tests using the bounded runner across these modules.

```text
tests.test_family_kinship
tests.test_civic_economy_social
tests.test_npc_spatial_lifecycle
tests.test_npc_living_ui
tests.test_physical_property_crime_profile
tests.test_blood_society
tests.test_household_economy
tests.test_dev71_households
tests.test_dev74_household_budget
tests.test_dev91_combat
```

The deterministic `tests.test_family_kinship.run_century` fixture exercises 400 family boundaries from 36 founders. Its saved state matched Python exactly across 766 verified native batches and 9,385 pair evaluations, with zero errors or fallbacks. It produced seven generations, 108 births, 47 new marriages, 55 deaths, 55 estate events and 89 living residents. The tests cover save round trips, older missing fields, discovery, narrow paging, repeated succession, no double payment, cash conservation and death by disease.

Five alternating runs after warmup, including the final snapshot, measured 101.75 ms median for the Python century and 138.38 ms for hybrid execution with verification off. The DLL itself took 1.74 ms median. Communication and packing cost more than they save for these small single-town batches. This measures the isolated family lifecycle. Gameplay FPS, complete world simulations and release certification need separate checks. The next performance opportunity is batching simultaneous courtship and birth decisions across towns.
