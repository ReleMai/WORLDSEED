"""Window-free checks against the GPU renderer's bounded command and clip contracts."""
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.market_gpu import gpu_counts, gpu_settings, monitor_gpu
from worldseed.presentation.gl_worldspace import FrameReport, SpriteCommand, pixel_clip


def _sprite(uid, clips=((0, 0, 5, 5),)):
    return SpriteCommand(uid, uid, 1, bytes(4), 1, 1, (0, 0, 5, 5), clips)


class MarketGpuTests(unittest.TestCase):
    def setUp(self):
        self.upload = Mock()
        self.renderer = SimpleNamespace(_upload_quads=self.upload, bank=SimpleNamespace(evictions=4))
        self.term = SimpleNamespace(
            _world_renderer=self.renderer, _snapshot=SimpleNamespace(interior=False, actors=()),
            _precipitation_report=FrameReport(1, 1, 2, 1, 2, 8, 1))
        monitor_gpu(self.term)

    def draw(self, commands):
        work = [(cmd, clip) for cmd in commands for rect in cmd.clip_rects
                if (clip := pixel_clip(rect, 100, 100))]
        self.term._world_commands = commands
        self.renderer._upload_quads(work)
        self.upload.assert_called_with(work, coverage=False)
        self.term._world_report = FrameReport(len(commands), 3, 2 * len(work), 1, 3, 16, len(work))

    def test_only_submitted_actor_sprites_count_and_split_clips_count_once(self):
        sprites = (
            _sprite('actor:npc:hidden', ((-5, -5, -1, -1),)),
            _sprite('actor:npc:1', ((0, 0, 3, 5), (3, 0, 5, 5))),
            _sprite('actor:body:2'), _sprite('actor:gpu-viewer'), _sprite('actor:creature:3'),
            _sprite('actor:caravan:id:leader:0'), _sprite('actor:caravan:id:ox:0'),
            _sprite('actor:caravan:id:wagon:0'), _sprite('actor:fallen:npc:4'),
            _sprite('sun-shadow:cast:actor:npc:1'))
        self.draw(sprites)
        counts = gpu_counts(self.term)
        self.assertEqual(counts, gpu_counts(self.term))
        self.assertEqual(counts['visible_people'], 2)
        for kind in ('npcs', 'bodies', 'creatures', 'player', 'caravan_people',
                     'caravan_oxen', 'wagons', 'fallen_poses'):
            self.assertEqual(counts['visible_' + kind], 1, kind)
        self.assertEqual(counts['draw_commands'], 10)
        self.assertEqual(counts['submitted_sprites'], 9)
        self.assertEqual(counts['submitted_quads'], 10)
        self.assertIs(self.term._world_commands, sprites)

    def test_coverage_and_evictions_are_frame_local(self):
        self.renderer._upload_quads([(_sprite('roof'), (0, 0, 5, 5))], coverage=True)
        self.renderer.bank.evictions += 2
        self.draw((_sprite('actor:npc:1'),))
        self.renderer.bank.evictions += 3
        wet = gpu_counts(self.term)
        self.assertEqual(wet['texture_evictions'], 5)
        self.assertEqual(wet['texture_uploads'], 2)
        self.assertEqual(wet['cover_draw_calls'], 1)
        self.draw(())
        dry = gpu_counts(self.term)
        self.assertEqual(dry['visible_people'], 0)
        self.assertEqual(dry['texture_evictions'], 0)
        self.assertEqual(dry['texture_uploads'], 1)
        self.assertEqual(dry['cover_draw_calls'], 0)

    def test_actual_scale_can_exceed_zoom(self):
        term = self.term
        term.width, term.height = 1920, 1080
        term._tile_px, term._reduced_motion = 28, False
        term._gl = SimpleNamespace(info={'GL_RENDERER': 'mock'})
        term._native_pg = SimpleNamespace(display=SimpleNamespace(get_driver=lambda: 'test'))
        term._snapshot.camera = SimpleNamespace(width_px=1500, height_px=800, scale=32)
        settings = gpu_settings(term)
        self.assertEqual((settings['zoom_px'], settings['effective_tile_px']), (28, 32))
        self.assertIsNone(settings['vsync_effective'])
