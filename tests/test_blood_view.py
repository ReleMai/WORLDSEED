"""Buffer parity can be tested without a window, GL context or GPU."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain import view, worker
from worldseed.presentation.gl_worldspace import GLWorldspaceRenderer


def _commands():
    bounds = (-3.125, 5.1, 128.3, 92.625)
    for visual, sway in (("actor:x", 0), ("feature:y", 0.5), ("ground", 0)):
        cmd = SimpleNamespace(visual_id=visual, bounds=bounds, sway_px=sway)
        for clip in ((0, 0, 128, 96), (3, 12, 28, 32), (140, 0, 1, 1), (4, 0, 0, 96)):
            yield cmd, clip


class ViewTests(unittest.TestCase):
    def setUp(self):
        self.work = list(_commands())
        self.renderer = SimpleNamespace(height=96, vbo=Mock())
        self.reference = GLWorldspaceRenderer._upload_quads

    def test_transport_rejects_partial_or_oversized_records(self):
        pipe = Mock()
        for bad in (b"", bytes(63), bytes((worker.MAX_QUADS+1)*64)):
            with self.assertRaises(ValueError):
                worker.TerrainClient(pipe).mesh(bad)
        pipe.send_bytes.assert_not_called()

    def test_short_buffer_disables_worker_before_upload(self):
        client = Mock()
        client.mesh.return_value = (bytes(95), 0)
        self.reference(self.renderer, self.work)
        expected = self.renderer.vbo.write.call_args
        self.renderer.vbo.reset_mock()
        with view.view_batches(client) as stats:
            for _ in range(2):
                GLWorldspaceRenderer._upload_quads(self.renderer, self.work)
            GLWorldspaceRenderer._upload_quads(self.renderer, [])
        self.assertEqual(self.renderer.vbo.write.call_args_list, [expected, expected])
        self.assertEqual((stats["fallback"], stats["errors"], client.mesh.call_count), (2, 1, 1))
        self.assertIs(GLWorldspaceRenderer._upload_quads, self.reference)

    def test_mismatch_never_writes_in_verification(self):
        client = Mock()
        client.mesh.return_value = (bytes(96*len(self.work)), 0)
        with view.view_batches(client, verify=True), self.assertRaises(AssertionError):
            GLWorldspaceRenderer._upload_quads(self.renderer, self.work)
        self.renderer.vbo.write.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_exact_vertices_for_empty_coverage_clips_and_sway(self):
        with worker.terrain_worker() as client, view.view_batches(client, verify=True) as stats:
            for coverage in (True, False):
                GLWorldspaceRenderer._upload_quads(self.renderer, self.work, coverage=coverage)
        self.assertEqual(stats["quads"], 2*len(self.work))
        self.assertEqual((stats["verified"], stats["errors"], stats["fallback"]), (2, 0, 0))
