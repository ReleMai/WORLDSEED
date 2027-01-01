"""Prepare all playable player poses in one worker request before the first frame."""
from array import array
from contextlib import contextmanager
from itertools import chain
from unittest.mock import patch

from worldseed.presentation import clip_phases, player_clips


def native_cells(client, specs):
    flat = list(chain.from_iterable(specs.values()))
    # Each row has a start, a source frame count and an output clock length.
    words = sum(flat[2::3])
    cells, elapsed = client.simulation('ws_poses_v1', array('i', [1]), array('i', flat), words)
    return list(cells), elapsed


@contextmanager
def pose_batches(client, verify=False):
    data = player_clips.catalog()
    specs = clip_phases.specifications(data)
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0, cells=0)
    try:
        cells, ns = native_cells(client, specs)
        table = clip_phases.phase_table(specs, cells, data['columns'])
    except (OSError, EOFError, ValueError, TypeError, OverflowError, RuntimeError):
        if verify:
            raise
        stats.update(errors=1, fallback=1)
        yield stats
        return
    if verify:
        if table != player_clips.phase_index():
            raise AssertionError('Blood animation frames differ from Python')
        stats['verified'] = 1
    stats.update(batches=1, dll_ns=ns, cells=len(cells))
    with patch.object(player_clips, 'phase_index', lambda: table):
        yield stats
