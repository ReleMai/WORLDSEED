"""Time settlement physicalization within complete, disposable wilderness starts."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import cProfile
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_blood_living import compare
from tools.bench_blood_surface import trial as surface_trial


ARMS = ("python", "surface", "sites", "settlements")
KEYS = ("physical_s", "init_s", "total_s")


def _projection(system):
    """Include access and yard repairs that can differ from the persisted skeleton."""
    rows = [system.skeleton_for(uid).to_dict() for uid in system.active_settlement_ids]
    counts = {key: sum(len(row[key]) for row in rows)
              for key in ("roads", "parcels", "structures", "rooms", "pieces")}
    digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode())
    for mapping in (system.market_points, system.board_points, system._crossings):
        digest.update(repr(sorted(mapping.items())).encode())
    return counts, digest.hexdigest()


def trial(seed, arm, profile=None):
    from tools.blood_terrain import living
    from tools.blood_terrain.settlements import SiteSampler, road_batches
    from worldseed.systems.physicalization import SettlementPhysicalizationSystem

    original = SettlementPhysicalizationSystem.sync
    verify = arm == "verify"
    sites = arm in ("sites", "settlements", "verify")
    roads = arm in ("settlements", "verify")
    profiler = cProfile.Profile() if profile else None
    systems = []
    searches = []

    def physicalize(system, *args, **kwargs):
        systems.append(system)
        with ExitStack() as scope:
            if sites:
                fields = system.world.generator.environmental_fields
                if not isinstance(fields, SiteSampler):
                    raise AssertionError("settlement sampler was not installed")
                fields.verify = verify
                if roads:
                    searches.append(scope.enter_context(road_batches(system, fields, verify)))
            if profiler:
                return profiler.runcall(original, system, *args, **kwargs)
            return original(system, *args, **kwargs)

    with ExitStack() as scope:
        # living_batches scopes its sampler to sync and restores the generator.
        if sites:
            scope.enter_context(patch.object(living, "PotentialSampler", SiteSampler))
        scope.enter_context(patch.object(SettlementPhysicalizationSystem, "sync", physicalize))
        result = surface_trial(seed, "python" if arm == "python" else "surface")
    if profiler:
        profile.parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(str(profile.with_stem(f"{profile.stem}-{arm}")))

    if len(systems) != 1:
        raise AssertionError(f"expected one initial physicalization, got {len(systems)}")
    counts, digest = _projection(systems[0])
    result["output"]["counts"].update(counts)
    result["output"]["sha256"]["active_settlements"] = digest
    result["physical_s"] = result["stages_ms"]["settlement_physicalization"] / 1000
    result["road_batches"] = searches[0] if searches else {}
    if sites and counts["roads"] and not result["batches"]["native"]:
        raise AssertionError("no native settlement fields")
    if roads and counts["roads"] and not searches[0]["roads"]:
        raise AssertionError("no native settlement paths")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--verify", action="store_true", help="extra start with Python field and path checks")
    parser.add_argument("--profile", type=Path, help="write a separate sync profile per configuration")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--trial", choices=(*ARMS, "verify"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.trial:
        print(json.dumps(trial(args.seed, args.trial, args.profile)))
        return
    if args.profile:
        reference = trial(args.seed, "python", args.profile)["output"]
        for arm in ARMS[1:]:
            if trial(args.seed, arm, args.profile)["output"] != reference:
                raise AssertionError(f"profiled {arm} start differs")
        print("Matched all profiled starts")
        return
    report = compare(args.seed, args.rounds, args.verify, ARMS, KEYS, ("batches", "road_batches"), __file__)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
