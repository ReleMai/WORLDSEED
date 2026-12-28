# Dev88 · Housing, work kits and household goods

## Player flow

- Examine a visible building from its wall or door, use Look on its shell, or choose Housing indoors. The Owner, Work and Belongings tabs show evidence about that property. Long inventories page with Previous and Next or Page Up and Page Down. Esc returns to the parent selection. The indoor right-click exit was removed. Walk through the entrance to leave.
- Introduce yourself and ask a resident about home and work. An owner can report rent, capacity, occupancy and value. A resident can identify their trade, tool and workplace. Entry records the building type and finish. Entering without permission still uses existing trespass rules. An unidentified owner remains anonymous.
- Inspect a workstation or inspect or open reachable storage. Belongings keeps dated observations. A lock without a key conceals the contents. Browsing the notebook never watches later stock changes. Reinspect a container to refresh the record.
- A reachable unlocked bookshelf with a manual offers **Study a recipe book here**. Study uses the existing reading, language, literacy and recipe discovery paths. Reading does not move the book. Normal theft and storage rules still govern taking it.

## State and contracts

- `systems/housing.py`, `ui/housing_window.py`, `app.py`, the shared widgets and simulation commands implement the tabs, conversation and investigation. `AskHomeCommand` and `InvestigateFurnitureCommand` resolve current actors and furniture in simulation. The existing property intelligence record adds optional `household_notes` and `storage_notes`. Each property keeps at most 128 inspected storage records and overwrites earlier observations of the same object.
- `npc_equipment.py`, the population binder and family system outfit newly active people and previously overlooked residents. Each item occupies a reserved carried inventory unit. Available stock is issued first, with a one-time founding allowance for remaining gaps. A saved `outfitted` stage separates child clothing from adult work equipment. Loss does not reset this allowance. Capacity constraints still apply. New grip art covers the additional held implements.
- `household_goods.py` supplies small personal items to eligible empty furniture and practical manuals to bookcases during generated floor preparation. The one-time stock allowance uses the existing settlement-to-storage transfer and capacity checks. Modern generated floors can also have one loose low-value find at a reachable furnishing. Player-built homes are excluded. An optional `household_supplied` flag prevents repeat visits and reloads from restocking a floor.
- Each manual is a named `BookState` attached to a real book stack. `ReadBookCommand.shelf_uid` identifies the furnishing, with an empty value retaining carried-book behavior. The metadata follows ordinary storage, theft, drop, pickup and multi-unit market transfers. A manual teaches its authored recipe without bypassing tool, input or workstation requirements.
- Existing schema and generation versions are unchanged. Missing fields load with empty records, stage zero and unsupplied floors. Validation checks flags and observation shapes. Deterministic namespaces are `household-effects`, `household-loose` and `household-manual`. No frame-time settlement or population scans were added.

## Checks and limits

- Ten focused tests in `tests/test_dev88_homes.py` cover trade kit coverage, carried inventory, observation privacy, keys and walls, literacy, ownership transfer, one-time supply, legacy defaults and terminal and graphical navigation.
- Bounded related runs passed 72 equipment and trade tests, 117 storage and interior tests, and a 137-test UI and security run with seven skips. These groups overlap. The focused tests were rerun after the final shelf check.
- A controlled copy of an existing city had 72 active residents with upper and lower clothing and a hand item. The probe introduced a resident, asked about home, inspected nearby furnishings, learned Potted Meat from a bookcase and saved the result. The resulting checkpoint passed `verify_save.py`. The scripted positioning isolated these interactions from walking.
- An earlier combined run also including the wider UI suite ended with a native pygame fault in hydrology during test setup. The focused groups above ran separately. Wider navigation validation belongs to the integrated build. No full release or long-run economy test was performed for this change.
