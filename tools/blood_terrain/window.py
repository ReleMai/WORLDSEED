"""Change-only actor transport to a session-owned native position buffer."""
from array import array
import sys


class ResidentWindow:
    def __init__(self, client, verify=False):
        self.client = client
        self.verify = verify
        self.previous = None
        self.stats = dict(batches=0, full=0, deltas=0, sent=0, baseline=0, errors=0, fallback=0, verified=0)

    def activity(self, near, far, positions):
        count = len(positions) // 3
        if not count or len(positions) % 3 or positions.typecode != "i":
            raise ValueError("expected packed actor triples")
        rows = positions
        if self.previous is not None and len(self.previous) == len(positions):
            # The same ordinal always means the same place in this query.
            # Replacements with identical geometry require no data transfer.
            changes = array("i")
            old = self.previous
            for i in range(0, len(positions), 3):
                if (positions[i] != old[i] or positions[i+1] != old[i+1] or positions[i+2] != old[i+2]):
                    changes.extend((i//3, positions[i], positions[i+1], positions[i+2]))
            if 0 < len(changes) < len(positions):
                rows = changes
        delta = rows is not positions
        size = (count + 3) // 4
        values, elapsed = self.client.simulation(
            "ws_window_v1", array("i", (count, int(delta), near, far)), rows, size)
        if sys.byteorder == "little":
            tiers = values.cast("B")[:count]
        else:
            tiers = bytes((values[i//4] >> (8*(i%4))) & 255 for i in range(count))
        if len(tiers) != count or max(tiers) > 2:
            raise ValueError("invalid resident actor update")
        if self.verify:
            for i, tier in enumerate(tiers):
                x, y, z = positions[i*3:i*3+3]
                d = max(abs(x), abs(y), 96 * abs(z))
                if tier != (1 if d <= near else 2 if d <= far else 0):
                    raise AssertionError(f"stale actor geometry in slot {i}")
            self.stats["verified"] += 1
        self.previous = positions[:]
        self.stats["deltas" if delta else "full"] += 1
        self.stats["batches"] += 1
        # Compare actual payload and headers to the previous N protocol.
        self.stats["baseline"] += 5 + 8 + (len(positions) + count) * 4 + 8
        self.stats["sent"] += 14 + 16 + (len(rows) + size) * 4 + 8
        return tiers, elapsed
