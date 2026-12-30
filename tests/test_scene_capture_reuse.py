"""Immutable GPU art may be reused only after checking the current frame."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry, SettlementPieceDef
from worldseed.presentation.gpu_objects import capture_objects
from worldseed.presentation.live_gpu_scene import capture_live_scene
from worldseed.presentation.worldspace import VisualLayer, WorldCamera, WorldFoot
from worldseed.systems.exterior_memory import observe_exterior
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import RoofState, pos_key


class _Membership:
    def __init__(self, cell):
        self.allowed = pos_key(*cell)
        self.reads = []

    def __contains__(self, key):
        self.reads.append(key)
        return key == self.allowed


class CaptureReuseTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fixture = build_fixture('forest', self.registry, Path(tmp.name), width=640, height=480)
        self.addCleanup(fixture.close)
        self.sim = fixture.sim
        self.camera = WorldCamera(WorldFoot(256, 256, 0), 128, 128, 32)

    def test_same_camera_rechecks_sight_and_discovery_in_order(self):
        sim = self.sim
        a, b = (255, 256, 0), (257, 256, 0)
        observe_exterior(sim, {a, b})
        keys = [pos_key(x, y, 0) for y in range(254, 258) for x in range(254, 258)]
        for current, memory in ((a, b), (b, a)):
            sim._visible_tile_set = visible = _Membership(current)
            sim._discovered_tile_set = discovered = _Membership(memory)
            with patch.object(sim.world, 'prepared_tile_at', wraps=sim.world.prepared_tile_at) as tiles:
                frame = capture_live_scene(sim, self.camera)
            self.assertEqual(visible.reads, keys)
            self.assertEqual(discovered.reads, [k for k in keys if k != visible.allowed])
            self.assertEqual(frame.current_cells, {current})
            self.assertEqual(frame.remembered_cells, {memory})
            self.assertEqual([(p.x, p.y, p.z) for (p,), _ in tiles.call_args_list], [current])

    def test_repeated_cell_rechecks_plan_visibility_roof_variant_and_art(self):
        sim = self.sim
        cell = (256, 256, 0)
        key = pos_key(*cell)
        gate = SettlementPieceDef('core:town_gate_test', 'Gate', 'fence', 'structure', 'G',
                                  tags=('gate',), material='oak')
        plan = PhysicalizedSettlementCell(256, 256, 'village', structure_piece_id=gate.id, gate_span=1)
        pieces = sim.registry.settlement_pieces

        def capture():
            return capture_objects(sim, {cell}, self.camera)

        with (patch.dict(pieces, {gate.id: gate}),
              patch.object(sim.settlement_physicalization, 'cell_at', return_value=plan) as lookup):
            first, = capture()
            self.assertIs(first, capture()[0])
            self.assertEqual(lookup.call_count, 2)
            lookup.return_value = replace(plan, gate_span=2)
            self.assertEqual(capture()[0].variant, 2)
            pieces[gate.id] = replace(gate, layer='ground', material='stone', room_tags=('arch',))
            changed, = capture()
            self.assertEqual((changed.layer, changed.material, changed.tags),
                             (VisualLayer.LOW_DETAIL, 'stone', ('arch', 'gate')))
            self.assertEqual((first.variant, first.material, first.tags), (1, 'oak', ('gate',)))
            lookup.return_value = replace(plan, room_id='private', structure_piece_role='partition')
            self.assertEqual(capture(), ())
            lookup.return_value = plan
            sim.state.roofs[key] = RoofState('core:thatch_roof', *cell)
            self.assertEqual([row.kind for row in capture()], ['roof'])
            self.assertEqual(capture_objects(sim, set(), self.camera), ())
