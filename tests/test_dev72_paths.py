"""Movement failures observed on the generated rainford village route."""
from types import SimpleNamespace
import unittest

from tests import test_npc_production_economy as production
from worldseed.core.coords import WorldPos
from worldseed.systems.free_movement import _advance_npc_one_step
from worldseed.systems.npc_water import _banks


class VillageApproachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()

    def setUp(self):
        self.f = production.NPCProductionEconomyTests().fixture("farmer", "core:field_wheat")

    def test_replan_finishes_interrupted_last_half_step(self):
        f = self.f
        f.ai.continuous_motion_enabled = True
        n = f.npc
        n.fx, n.fy = .24, .5
        n.tasks = [dict(kind="move", x=0, y=0, physical_path=True, exact=True)]
        f.ai.execute_tick(n, f.town, 540, WorldPos(0, 0))
        self.assertEqual(n.tasks[0]["_local_path"], [[0, 0]])
        self.assertEqual(n.fx, .24)
        sim = SimpleNamespace(npcs=f.ai, clock=SimpleNamespace(minute=540))
        for _ in range(5):
            _advance_npc_one_step(sim, n, .05, 1.8)
        self.assertEqual((n.fx, n.fy), (.5, .5))
        self.assertFalse(n.tasks)

    def test_local_door_reachable_around_isolated_shortcut(self):
        f = self.f
        n = f.npc
        n.tasks = [dict(kind="move", x=30, y=0, physical_path=True, exact=True)]
        f.world.is_passable = lambda p: abs(p.x - 24) + abs(p.y) != 1
        for minute in range(540, 790, 5):
            f.ai.execute_tick(n, f.town, minute, WorldPos(0, 0))
            self.assertTrue(f.world.is_passable(WorldPos(n.x, n.y)))
            if not n.tasks:
                break
        self.assertEqual((n.x, n.y), (30, 0))
        self.assertFalse(n.tasks)

    def test_fresh_bank_excludes_standing_cells_blocked_by_trees(self):
        f = self.f
        f.world.prepared_tile_at = lambda p: SimpleNamespace(terrain=SimpleNamespace(
            tags=("freshwater",) if (p.x, p.y) == (3, 0) else ()))
        f.professions.resources = SimpleNamespace(blocks_movement=lambda p: (p.x, p.y) != (3, 1))
        bank = next(_banks(f.professions, f.npc, f.town))
        self.assertEqual((bank.use_x, bank.use_y), (3, 1))
        f.professions.resources.blocks_movement = lambda p: True
        self.assertFalse(list(_banks(f.professions, f.npc, f.town)))
