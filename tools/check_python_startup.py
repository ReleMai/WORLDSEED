"""Reproduce the terrain/route crash without site packages, Blood, SDL or displays.

Run a fresh interpreter with -I -S -B -X faulthandler, optionally -X dev.
The fixture owns a temporary world. Never opens saves or the live game.
"""
from pathlib import Path
import sys
import unittest


def main():
    if not (sys.flags.isolated and sys.flags.no_site):
        raise SystemExit("Run with python -I -S -B -X faulthandler tools/check_python_startup.py")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tests.test_regional_transport_phase2 import RegionalTransportPhase2Tests
    case = "test_settlement_gateway_and_local_cells_consume_selected_route"
    print(sys.version, sys.flags, flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.TestSuite(RegionalTransportPhase2Tests(case) for _ in range(3))
    )
    libraries = sorted(m for m in sys.modules if m.startswith(("tools.blood_", "pygame", "moderngl")))
    if libraries:
        raise RuntimeError(f"Unexpected modules loaded in isolated process {libraries}")
    print("Isolated route checks complete", flush=True)
    return int(not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(main())
