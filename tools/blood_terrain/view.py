"""Generate vertex buffers only from already authorized, clipped draw commands."""
from __future__ import annotations

from contextlib import contextmanager
from struct import Struct
from unittest.mock import patch

from tools.blood_terrain.worker import MAX_QUADS
from worldseed.presentation import gl_worldspace as gl

_QUAD = Struct("<8d")


def _pack(work, height, coverage):
    pack = _QUAD.pack
    rows = []
    for command, clip in work:
        if (command.sway_px == 0 if coverage else gl._crop_in_mesh(command)):
            x, y, w, h = clip
            rows.append(pack(*command.bounds, x, height - y - h, x + w, height - y))
        else:
            rows.append(pack(*command.bounds, 0, 0, -1, 0))
    return b"".join(rows)


@contextmanager
def view_batches(client, verify=False):
    original = gl.GLWorldspaceRenderer._upload_quads
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0, quads=0)
    disabled = False

    def upload(renderer, work, *, coverage=False):
        nonlocal disabled
        if not work:
            return
        if disabled or len(work) > MAX_QUADS:
            stats["fallback"] += 1
            return original(renderer, work, coverage=coverage)
        try:
            vertices, ns = client.mesh(_pack(work, renderer.height, coverage))
            if len(vertices) != 96 * len(work):
                raise ValueError("incomplete mesh")
        except (RuntimeError, OSError, EOFError, ValueError):
            if verify:
                raise
            stats["errors"] += 1
            disabled = True
            stats["fallback"] += 1
            return original(renderer, work, coverage=coverage)
        if verify:
            reference = b"".join(
                gl.clipped_vertex_bytes(cmd.bounds, clip, renderer.height)
                if (cmd.sway_px == 0 if coverage else gl._crop_in_mesh(cmd))
                else gl.vertex_bytes(cmd.bounds) for cmd, clip in work)
            if vertices != reference:
                raise AssertionError("Blood vertex positions or texture coordinates differ")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["quads"] += len(work)
        stats["dll_ns"] += ns
        renderer.vbo.write(vertices)

    with patch.object(gl.GLWorldspaceRenderer, "_upload_quads", upload):
        yield stats
