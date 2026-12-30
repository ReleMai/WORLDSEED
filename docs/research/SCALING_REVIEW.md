> Historical source for the [research index](BLOOD_RESEARCH.md). Proposals and quoted instructions describe the original review. Current behavior is documented in the [engine inventory](../handoffs/BLOOD_INVENTORY.md).

# WORLDSEED | Scaling a persistent sandbox

Engineering report • 29 December 2026 • [RC14 Dev91, 0fe328c](https://github.com/ReleMai/WORLDSEED/tree/0fe328cf2a56403e0f6bba892ee837c32ea00a3f)

**Decision.** Keep the custom simulation and GPU frontend. Fund three capabilities first — predictable frame times in crowds, bounded work as history grows, and durable transfers between detailed and aggregate simulation. Defer a language or engine migration until measured costs identify a specific reason.

This is a source review with historical measurements. All new targets below are proposed engineering gates. No Dev91 benchmark, hardware certification or capacity claim is implied. Local files report Dev64 with extensive changes. Use current upstream main for implementation while preserving local work.

## 1 / What success would look like

A merchant buys grain in a town the player has never seen. A militia requisitions the horses. Freight stalls, a bakery cuts shifts, and a temple opens its stores in exchange for political support. A player can buy a replacement team, rob the wagon, join the temple, organize the bakers or do nothing. Each intervention changes who holds the goods, who is owed money and which people know what happened.

When the player finally arrives, the same wagon, grain, debt, empty stalls and witnesses must exist. Rendering a crowd is only one part of that promise. The hardest problem is keeping one consistent history across scale changes, saves and player interventions.

### Proposed acceptance targets

| Workload | First milestone | Longer-term stretch |
|---|---|---|
| Native Windows GPU, 1920 × 1080 | 300 visible moving people, p95 frame ≤33.3 ms, p99 ≤50 ms | 500 visible, p95 ≤16.7 ms on agreed hardware |
| Active conflict | 200 combatants plus 100 civilians, report simulation time debt and hit correctness | 500 combatants with formations, pursuit and retreats |
| Distant economy | 100 towns, 100,000 aggregate residents, 1,000 shipments in flight | 1,000 towns and a million aggregate residents |
| Stable local scene | 10× distant population at fixed local load changes ordinary p95 frame time by ≤10% | Same test across 10× realized towns, including boundary spikes |
| Content | 1 million valid, separately searchable recipe variants, warm first page p95 ≤50 ms | Several million, 200 professions and 300 practiced skills |
| World objects | 1 million persisted instances across cold regions with bounded resident working set | Separate 1 million building records test with sparse edits |
| Persistence | No lost or duplicated transfers after forced interruption, autosave main-thread pause p95 ≤10 ms | Warm region entry without visible waiting at normal travel speed |

Targets are independent until a combined test passes. Publish CPU, GPU, driver, memory, storage, build, seed, workload, resolution, zoom and power settings. Separate visible people, fully simulated actors, drawn sprites, aggregate population, possible variants and actual persistent instances. A sprite benchmark cannot certify AI capacity. A million unique combinations cannot certify a million authored designs.

## 2 / Evidence and first interventions

Paths are relative to worldseed/ unless noted. These are source observations. Measure time shares before ranking optimizations by speed.

| Evidence in Dev91 | Risk at scale | First intervention |
|---|---|---|
| presentation/worldspace_adapter.py and live_gpu_scene.py reserve 256 actor slots including the player. Exterior NPCs, creatures and bodies share capacity. Overflow can raise an exception. | A dense lawful scene can fail before rendering. | Test the boundary and implement deterministic, bounded submission in batches. Keep every target and hit test correct. |
| presentation/gl_worldspace.py limits commands to 4,096, textures to 4,096 px per edge and texture cache to 128 MiB by default, 256 MiB maximum. gl_atmosphere.py uses eight lights. | Equipment layers, shadows and buildings consume the same frame budget. | Count commands by pass, cache churn, texture uploads, clipping and draw groups. Establish the next bottleneck before raising any limit. |
| ui/gpu_terminal.py scales the outdoor camera using viewport area divided by 1,600 and a 28 px floor. | Higher resolution can enlarge sprites more than the view. Hundreds may overlap or be hidden. | Benchmark actual visible counts, occlusion, picking and legibility at normal zoom and a proposed wider zoom. |
| systems/ai.py tick_update uses a local index. Hourly decision_update calls _indexed_npcs, which iterates the NPC dictionary and reindexes entries. | Local ticks may scale well while hour changes stall. | Count visits per tier. Maintain membership on spawn, movement, migration, death and reload. Test a due-actor index against the existing order. |
| systems/economy.py daily_update scans all households per living settlement to exclude people already fed. | The counting step grows with towns × households. | Group consumed member counts once per boundary. Preserve same-minute and settlement semantics, including empty towns. |
| sim/engine.py has separate live and offline paths. Offline logistics recheck dynamically created travel at coarse boundaries. | Delays, ordering and duplicate effects can hide during long jumps. | Record due time, processed time and policy. Preserve existing cadence until an explicit contract change is tested. |
| persistence/database.py save_state serializes the supplied simulation into a single JSON payload. Other world data already has separate tables. | Snapshot construction and encoding can grow with total history even when little changed. | Profile extraction, encoding, SQL, commit and backup separately. Pilot partitioning one measured large domain. |
| content/registry.py reads whole JSON catalogs. systems/crafting.py discovered_recipes scans all recipes even when few are known. | Startup, memory, filtering and UI latency grow with catalog size. | Index known IDs in stable display order and page results. Keep older IDs valid. |

**Historical context.** [Dev87 measurements](https://github.com/ReleMai/WORLDSEED/blob/0fe328c/docs/handoffs/DEV87.md) on an RTX 4060 Ti at 2560 × 1392 recorded market street median/p95 of 79.3/118.3 ms and bazaar 32.8/35.7 ms over 48 movement frames each. Display wait and frame limiting were included. The street p95 was about 3.6× a 30 FPS budget. These measurements cannot predict Dev91 performance or identify a CPU/GPU split.

**Content baseline.** At this revision the base JSON files contain 667 item rows, 376 recipe rows, 327 settlement processes, 40 structures and 33 species. [Dev91](https://github.com/ReleMai/WORLDSEED/blob/0fe328c/docs/handoffs/DEV91.md) documents 145 disciplines and 12 attributes. These are source counts, excluding any extra packs and runtime variations.

## 3 / Make crowds playable

1. **Measure a real frame.** Extend profiling.py with fixed-size counters. Time input, simulation, spatial query, snapshot, sorting, clipping, uploads, GPU execution where available, presentation wait and frame limit separately. Avoid synchronous GPU readback. Track input-to-visible response, missed deadlines, memory peaks and allocation stalls.
2. **Reuse stable work.** Cache static street and building geometry by projection version, plan identity and damage revision. Keep light, discovery, weather, door state and occlusion fresh. Invalidate affected cells and neighbors on changes. Prove a cached view never leaks a hidden room or person.
3. **Batch repeated art.** Group compatible sprite layers into atlas pages and reuse pose data across people. Preserve painter order, occlusion, shadows and equipment. Prototype instancing only when submission is measured expensive. Keep selection, combat and interaction independent from optional visual details.
4. **Handle crowd pressure.** Compare 0, 100, 255, 256, 300 and 500 non-player candidates with player, bodies, animals and caravans counted separately. Include a crowded doorway, market, rain, fire, night, indoors and combat. An overflow must have an explicit tested policy. Never silently erase attackers or lose input targets.
5. **Share travel work.** Reuse destination and district paths with local avoidance and deterministic doorway queues. Invalidate on fire, damaged crossings, changed locks and blocked streets. Check actor permission at the actual door. Measure stuck time, replans, queue fairness and evacuation completion.
6. **Keep clocks separate.** Interpolate movement visually. Preserve absolute-minute simulation and action durations. If combat needs finer resolution, model bounded engagement events with stable ordering and explicit conversion to world time. Never multiply work output or damage with FPS.

For a 33.3 ms frame, start with a provisional serial budget of 6 ms simulation, 8 ms scene preparation, 5 ms submission/UI, 10 ms graphics and 4.3 ms headroom. Measure overlap and actual end-to-end time. Do not add independently measured percentiles and call the sum a measured frame.

## 4 / Simulate beyond the player's knowledge

**Discovery and existence are independent.** A town can trade, practice a religion, fight and collapse for years before the player learns its name. Infinite unexplored geography cannot all run exact AI on a finite machine.

| State | What advances | What survives |
|---|---|---|
| Immediate A, normally within 64 cells | Detailed movement, injuries, inventory, actions, locks and collision | Individuals and exact physical changes |
| Nearby B, normally within 256 cells | Less frequent intentions, scheduled travel and obligations | Identities, reservations and deadlines |
| Regional C and distant realized D | Cohorts, production, shipments, institutions, politics and war at relevant boundaries | Accounts, strategic positions, notable people, events and deltas |
| Unvisited but causally connected | Promote bounded neighbors through actual routes, expeditions, migration or military contact during planning | Hidden regional records, dependencies and timestamps |
| Untouched E | Deterministic potential only | Seed and pinned generation contracts |

Use a bounded planning frontier with explicit region, travel-distance and per-boundary work limits. Prevent a caravan from recursively creating an infinite chain of partners. Before a new region can affect a committed neighbor, reconcile incoming events in chronological order. Never backdate new exports into closed accounts. On first contact, build plausible local history from versioned initial conditions and recorded boundary events. Respect already established facts. Clearly label reconstructed history internally.

Keep simulation priority tied to causal relevance. A distant siege involving a player's business needs scheduled updates even without a camera. A silent wilderness does not. A world map, UI query or hover must never trigger preparation. Prepare ahead on authorized startup/background paths and expose loading honestly if travel outruns preparation.

### Promotion and demotion contract

- At a stable boundary, transfer a represented person, labor slot, stock, injury, claim and active order from an aggregate into exact records once. Keep the same settlement, roads, structure and crossing IDs.
- On departure, reconcile completed activity, outstanding promises, cargo, casualties and health. Retain individual exceptions for named, encountered, injured or obligated people and creatures while relevant. Do not add returned inventory to a ledger that already owns it.
- Record stable transfer IDs and completion status across retries. Compact only after a durable checkpoint and safe replay boundary. Test 100 repeated entries, including a save in transit, with zero population, goods, money or injury drift.
- Keep the existing safe versus full offline distinction. Test each against its own promised effects. Compare exact and aggregate paths for invariants and documented approximation bounds, never assume identical tactical battles.

## 5 / Connect the sandbox through shared records

| Domain | Extend existing owners | Consequences and proof |
|---|---|---|
| Markets and businesses | economy, workshops, workshop_accounts, employment, household_budget, market_exchange | Give a shop a real premises, operator, accounts, inventory, payroll and orders. Inputs and wages limit production. Insolvency creates unpaid claims. Test sale, inheritance, theft, foreclosure and closure. |
| Trade and transport | route_planner, caravan_freight, caravan_trade, ports | Match a bounded set of reachable partners by expected delivered margin, risk, spoilage and capacity. Reserve goods, load, travel, deliver and settle once. A flooded bridge affects the same wagon visible locally. |
| Territory and property | territory, settlement plans, law, property_intrusion | Separate parcel ownership, tenancy, rights of passage and political control. A player claim needs surveyed bounds, a recognized basis or contested occupation, and a dispute process. Conquest need not erase private title. |
| Guilds, gangs and factions | factions, civics, governance, institutions, law | Share membership, charter, leadership, dues, treasury, access rights, obligations and reputation. Give gangs concealment, coercion and enforcement risk. Let players found, recruit, resign, split and inherit leadership. |
| Politics and faith | ReligionState, ReligiousInstitutionState, councils and households | Track doctrine, adherents, clergy, resources and legitimacy. Teachings shape food demand, work calendars, charity and alliances. Schisms require disagreement, supporters and organization. Test a minority faith surviving a change in ruler. |
| War and combat | factions, combat, projectiles, route infrastructure and trauma | Muster real workers and equipment, reducing labor at home. Consume provisions, route reinforcements, resolve morale, wounds, prisoners and retreat. Carry siege damage back to the same physical plans. |

### One transaction test worth building first

A player-owned mill reserves 80 of 100 grain units. A caravan loads 80. Ten spoil and 15 are stolen. The mill receives 55. The ledger must explain 20 still at origin + 55 delivered + 15 held by thieves + 10 spoiled = 100. Reservations never count as another pile. Payments, deposits, wages and losses must balance according to the contract. Repeat with a closed bridge, war, an interrupted save and a player intercept. No duplicate delivery, payment, rumor or theft.

Use one authoritative transition per domain. Changes can create bounded follow-up work with stable IDs and due times. Preserve inventory transfers and price updates in their existing ownership domains. Give players a traceable explanation such as “Flour rose because two grain deliveries missed the market after the ford closed.” Reveal only information they could have learned.

## 6 / Detailed bodies and meaningful combat

SpeciesDef already exposes body, organs, attacks and harvest parts. Build from these and the existing trauma, npc_trauma, hunting, combat, recovery and remains modules.

- **Shared anatomy.** Give each species a versioned template with left/right parts where appropriate, joints, tissue layers, organs, protective structures, blood supply and functional dependencies. Cover human, quadruped, bird, fish and exceptional body plans. Validate missing organs, invalid links and harvest yields.
- **Individual state.** A healthy individual references the template plus deterministic traits. Persist deviations such as scars, fractures, lost parts, illness, treatment and disability. Retain permanent effects after wound history compaction. An anonymous cohort carries health distributions until an individual is represented.
- **Resolution.** Use direction, stance, reach, armor coverage, material and impact to choose plausible affected structures. Apply wounds once through the owning system. Derive locomotion, grip, vision, stamina and work ability from functioning parts. Keep existing HP compatibility explicit to prevent double damage.
- **Recovery.** Schedule meaningful treatment, deterioration and recovery boundaries only for affected actors. A distant injured smith can lose workdays, require care and return with reduced grip. Preserve identity and impairment across region changes.
- **Player interaction.** Inspect regions, symptoms and equipment coverage according to knowledge. Make examination an action with time and skill costs. Treatment consumes real supplies. A carcass cannot yield an already removed part.
- **Proof.** Run every registered species through template validation, targeted damage, healing, save/reload, distant advancement and death. Compare equivalent player and NPC cases. A crowd of healthy actors must allocate no per-organ mutable graph per frame.

## 7 / Millions of useful creations

### Count three things independently

1. **Authored definitions** have IDs, validation, translations, visual assets and balance costs. Every new item definition still requires its own PNG and unique matching sprite tag.
2. **Valid designs** combine a process, permitted materials, components, dimensions and techniques. Resolve them lazily. Reject impossible combinations and canonicalize equivalent choices. Cosmetic renames do not count as distinct recipes.
3. **Physical instances** have a location, owner, condition and relevant history. Stack interchangeable units. Split only when condition, provenance or a transaction requires it. Save custom designs once and reference them from instances.

For illustration, 100 process families × 20 material options × 10 shapes × 10 fittings × 5 treatments yields 1 million candidates **before** compatibility checks. Publish the number after validation and deduplication. A million individually authored recipes would additionally require a large content and testing program.

### Crafting, professions and skill books

- Compile indexes by output, required material tags, worksite, skill and known process. Query the smallest candidate sets first. Page results and cache bounded previews by inventory, tools, workstation and knowledge revision. Keep discovery and failed experiments on command paths.
- Use a stable design fingerprint over canonical component IDs, dimensions, process version and meaningful choices. Store maker identity, quality and wear on the object. Pin old design interpretations across rule changes.
- Extend the same exact profession workflow to hundreds of occupations. Define required capabilities, training, tools, inputs, workplace, duration, wages, risks and outputs. Give each profession at least one actual customer or downstream use. Named workers replace aggregate labor.
- Link each skill to practice actions, failure consequences, prerequisites, NPC use, teachers and measurable outcomes. Store only relevant progress per actor. Audit unreachable skills, free training loops and duplicated effects across complementary skills.
- Separate a book's text and edition from its physical copy and a reader's learning. Support chapters, diagrams, glossaries, notes, translations, damage, loans, copying and provenance. Reading takes time, comprehension depends on language and prior skill, and exercises require practice. Opening a panel grants nothing.
- Example: a damaged smithing manual teaches a joint through a diagram. A translator can clarify the caption. A missing leaf can be restored from a library copy. The player tries the joint at a real bench. Quality changes durability, resale and repair options. A guild may certify the result.

### Custom construction

Represent a blueprint as versioned local geometry, rooms, connections, material specifications and work phases. Validate parcel rights, footprint, terrain, structural support, street access, exits, storage, utilities where modeled and routing before committing. Reserve labor and stock. Materialize partial work, damage and repairs through stable IDs. A new inn provides only the beds, jobs and storage actually built. Treat a million building records as a storage and spatial-index workload, never as a list to traverse for each view.

## 8 / Saves, streaming and long-world reliability

- Measure database pages, resident memory, object counts, dirty bytes, checkpoint duration and reload time as worlds grow. Separate disposable terrain caches from irreplaceable state.
- Pilot dirty records for one domain. Use stable IDs, explicit deletion markers and revision checks. Commit related records, player state and clock atomically. Never allow both legacy and new representations to become writable authorities.
- Load representative schema-3 worlds with safe defaults. Plan an explicit migration if the format changes. Verify rollback on interruption, cache deletion, deterministic rebuild and the repository save verifier. Preserve every pinned geography and plan version.
- Keep nearby partitions resident with a margin to prevent repeated eviction at boundaries. Pin active obligations. Archive low-value history as summaries while preserving title, lineage, named injuries, contracts and causal references.
- Prefer a single deterministic simulation writer. Background work can prepare immutable data or process independent jobs. Validate revisions and merge in stable simulation order. Drop stale results. Test different job completion orders. Introduce native code only after repeatable profiling and parity tests justify the build cost.

## 9 / Delivery order and stop conditions

| Phase | Deliverable | Evidence needed to proceed |
|---|---|---|
| 0 | Reproducible Dev91-or-newer performance baseline | Actual gameplay traces, fixture counts, state checks and ranked costs |
| 1 | Remove measured global scans and crowd failures | Matching outcomes, bounded operation counts, no overflow or hidden-actor leakage |
| 2 | Smooth movement, scene reuse and crowd pathing | Native 300-person market, doorway fairness, weather, combat and autosave traces |
| 3 | Durable transfers, partition pilot and hidden neighboring towns | Interrupted transfers recover cleanly, repeated transitions conserve assets, hidden events stay hidden |
| 4 | Shared anatomy and tactical-to-strategic combat | Species coverage and a battle crossing the active boundary with reconciled casualties |
| 5 | Scalable design catalog, learning and player construction | Valid design count, bounded queries and a completed custom order from book to sale |
| 6 | Businesses, organizations, faith, governance and war | Connected multi-town scenario with player interventions and an independent control run |
| 7 | Combined release hardening | Opted-in long soaks, growth curves, full suite, Windows package and hands-on playtest |

Each phase contains multiple work units. Reorder optimizations after measurement. Avoid starting several state migrations at once.

**First integrated demonstration.** Two towns, one initially unknown, one grain route, a workshop, a temple and a contested crossing. Let the player learn from a manual, erect a shop, hire a worker and commission a shipment. Interrupt the route, wound the carrier and change territorial control while the player is away. Return through the market, inspect the accounts, find the same injured carrier and verify the political and price consequences. Repeat with no intervention and compare. This tests the architecture before scaling content production.

**Release evidence.** Use bounded targeted checks in ordinary sessions. Run the manual full workflow and explicitly authorized long simulations at the appropriate milestone. Record seeds, population tiers, event backlog, save growth, cash and goods residuals, injury counts, stuck actors, frame percentiles and crashes. Keep failed runs visible. A passing short benchmark does not establish long-world stability.

See the [subsequent baseline](../handoffs/ENGINE_BASELINE.md) and [first implementation](../handoffs/ENGINE_PHASE1.md).
