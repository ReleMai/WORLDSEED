"""Exercise player entry and indoor storage on a private copy of a prepared settlement."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_market import _copy
from worldseed.entities.components import Position
from worldseed.systems.interiors import exit_reachable
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.ui.field_inspection import building_record


def check(sim):
    physical = sim.settlement_physicalization
    security = sim.property_security
    workplaces = {f for choices in SettlementPopulationBinder.WORK_FUNCTIONS.values() for f in choices}
    counts, failures = Counter(), []
    for town_id in physical.active_settlement_ids:
        skeleton = physical.skeleton_for(town_id)
        for site in skeleton.structures:
            if site.destroyed or site.function not in workplaces or site.function in {"animal_pen", "farm_field"}:
                continue
            if site.building_form == "street_stall":
                continue
            if skeleton.plan.version < 20 and site.function in {"logging_camp", "mine_site"}:
                continue
            door = next((d for d in security.doors_for_property(site.uid) if d.role == "entrance"), None)
            frontage = physical.frontage_for(site.uid, door.uid) if door else None
            if not frontage or not site.enclosed or not site.room_ids:
                failures.append((site.uid, site.function, "missing rooms or approach"))
                continue
            # Position the test visitor at the threshold, with permission.
            # Do not disable locks, synthesize storage or bypass the enter command.
            sim.entities.get(sim.player_id, Position).value = frontage
            sim._ensure_nearby_world(frontage)
            security.grant_guest_access(site.uid, "player", sim.clock.minute + 1)
            response = sim.interiors.enter(door.uid)
            plan = sim.interiors.current_plan()
            if not plan or plan.building_id != site.uid:
                failures.append((site.uid, site.function, response))
                continue
            stores = sim.property_storage.for_property(site.uid)
            primary = next((c for c in stores if c.uid == "property-storage:" + site.uid), None)
            fixture = next((f for f in plan.furniture if primary and f.uid == primary.interior_furniture_uid), None)
            approach = sim.interiors.fixture_use_position(plan, fixture)
            if not approach or primary.interior_space_id != plan.uid or not exit_reachable(plan, *approach):
                failures.append((site.uid, site.function, "unreachable primary store"))
            if not building_record(sim, site.uid, inside=True):
                failures.append((site.uid, site.function, "missing property record"))
            response = sim.interiors.exit()
            if sim.interiors.current_plan() is not None:
                raise AssertionError((site.uid, site.function, response))
            counts[site.function] += 1
    return {"entries": dict(sorted(counts.items())), "failures": failures}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    args = parser.parse_args()
    with _copy(args.base.resolve(strict=True), False) as (sim, _):
        result = check(sim)
        print(json.dumps(result, sort_keys=True))
        sys.exit(int(bool(result["failures"]) or not result["entries"]))
