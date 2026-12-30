"""Reproduce the terrain/route crash without site packages, Blood, SDL or displays.

Run a fresh interpreter with -I -S -B -X faulthandler, optionally -X dev.
The fixture owns a temporary world. Never opens saves or the live game.
"""
import argparse
from pathlib import Path
import sys
import unittest


def check_libraries():
    libraries = sorted(m for m in sys.modules if m.startswith(("tools.blood_", "pygame", "moderngl")))
    if libraries:
        raise RuntimeError(f"Unexpected modules loaded in isolated process {libraries}")


def check_seasons(base):
    """Repeat the longer failing Python arm on a private copy, without importing the preview."""
    from tools.bench_market import _copy
    from tools.market_trace import authority
    from worldseed.persistence.validation import validate_sim_state
    check_libraries()
    with _copy(base.resolve(strict=True), False) as (sim, _):
        for season in range(5):
            if season:
                summary = sim.advance_offline(30 * 1440, policy="full")
                if (summary["days"], summary["months"]) != (30, 1):
                    raise AssertionError(summary)
            check_libraries()
            issues = validate_sim_state(sim.state.to_dict())
            if issues:
                raise AssertionError(issues[:8])
            print("season", season, sim.clock.minute, authority(sim), flush=True)


def main():
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Run with python -I -S -B -X faulthandler tools/check_python_startup.py")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    parser = argparse.ArgumentParser(description=__doc__)
    cases = parser.add_mutually_exclusive_group()
    cases.add_argument("--season-base", type=Path, help="Closed disposable market fixture for a four-season replay")
    cases.add_argument("--properties", action="store_true", help="Run the property tests in their original order")
    args = parser.parse_args()
    print(sys.version, sys.flags, flush=True)
    if args.season_base:
        check_seasons(args.season_base)
        return 0
    if args.properties:
        from tests import test_property_storage_casing
        check_libraries()
        suite = unittest.defaultTestLoader.loadTestsFromModule(test_property_storage_casing)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        check_libraries()
        return int(not result.wasSuccessful())
    from tests.test_regional_transport_phase2 import RegionalTransportPhase2Tests
    case = "test_settlement_gateway_and_local_cells_consume_selected_route"
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.TestSuite(RegionalTransportPhase2Tests(case) for _ in range(3))
    )
    check_libraries()
    print("Isolated route checks complete", flush=True)
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
