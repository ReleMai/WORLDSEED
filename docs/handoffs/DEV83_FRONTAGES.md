# Dev83 streets, entrances and planted fields

## Plan authority

Settlement plan v15 routes streets toward terrain, trade links and useful frontages. Once all lots exist, `settlement_streets.finish` removes unused one- and two-wide street ends, preserves route endpoints, working lanes, doors and surveyed gates, and updates parcel road references. Unbound exits prefer the actual town approaches. This bounded pass runs during plan generation. Stored versions 1–14 stay pinned, including v14 base fingerprints. Route generation and world geography are unchanged.

`settlement_frontages.additional_entrance` checks both landings and a bounded street path for public and trade buildings. Each additional opening and threshold belongs to the existing structure. A gated service court has two fence arms abutting its wall and a connected path from the rear door through the gate. Cramped sites keep a single entrance or an unfenced service entrance. Fixtures, storage and clutter avoid doorways. New infill may include a second service path when the rebuilt plan has two distinct exterior doors.

`BuildingShell.entrances` and `door_uids` share primary-first order. `door_side_at(cell)` and `frontage_for(structure_id, door_uid)` identify the specific approach. The primary door remains the default. Each physical piece owns its security key while room, property, work, inventory and ownership links remain shared. No new random stream is used.

## Fields and saves

A farm's service lane separates contiguous crop parcels. `field_at(pos)` reads the active parcel on a plowed cell and excludes gates, lanes, fences and fixtures. The farm menu shows plowed plots and allows planting without an extra till operation.

The v15 first activation uses at most one third of available in-season seed stock per parcel, capped at eight seeds per parcel. Production and harvest follow the existing CropPlot and SoilState systems. Insufficient seed, occupied ground and an off-season activation can leave fields empty. The optional schema-3 boolean `SettlementState.founding_fields_sown` defaults to false and prevents a second initial sowing. Ordinary farmers retain responsibility for subsequent planting. The save verifier checks the flag's type.

## Verification

- 93 distinct targeted tests passed across settlement, access, workshop, property, growth, farming and version cases. A generated two-door mill test crosses a furnished room both ways using real player movement. It checks locked and unlocked entry, shared storage objects, the same room plan and exact exit landings.
- The 25-case v15 layout audit, 45-case size matrix and 24 rough coast cases passed. Early runs encountered native Python access violations. The affected checks passed on repeat, using isolated bytecode paths for clean checks.
- A disposable Greenrest survey accommodated 558 residents for a population of 523. It had 24 multi-door buildings, four attached gated yards, 646 connected defense cells, no wet streets and no indoor furnishings adjacent to an exterior door.
- A test settlement paid 16 seeds for 16 actual plots. The crops and flag survived SQLite reload and `tools/verify_save.py` passed. These checks cover targeted development behavior.
