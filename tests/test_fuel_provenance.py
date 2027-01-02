"""Fuel grades follow actual material through harvest, transfer and consumption."""
from unittest import TestCase
from unittest.mock import patch

from tests import test_blood_cargo as cargo
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.sim.commands import (CargoCommand, DropCommand, ExcavateShaftCommand, GatherCommand,
                                     PickupCommand, ReadyWeaponCommand, TendFireCommand)
from worldseed.systems import meal_quality as ledger, ore_quality as quality
from worldseed.systems.ore_quality import COAL, WOOD
from worldseed.systems.state import LivingWorldState


class FuelTests(TestCase):
    def setUp(self):
        self.sim = cargo.HandTests.make(self,mining=True)
        self.actor = self.sim.player_id
        self.inv = self.sim.entities.get(self.actor, Inventory)
        self.state = self.sim.state

    def check_stock(self):
        self.assertEqual(ledger.validate(self.state.to_dict(), self.inv.items), [])

    def test_coal_requires_a_pick_consumes_one_face_and_survives_transfer(self):
        sim = self.sim
        face = WorldPos(6, 0, -2)
        sim.entities.get(self.actor, Position).value = face.moved(-1, 0)
        sim.world.set_terrain(sim.player_pos, "core:cave_floor")
        sim.world.set_terrain(face, "core:coal_seam")
        sim._discover(sim.player_pos)
        sim.execute(GatherCommand(self.actor, 1, 0))
        self.assertEqual(sim.world.tile_at(face).terrain_id, "core:coal_seam")
        self.assertEqual(self.inv.count(COAL), 0)
        sim.execute(ReadyWeaponCommand(self.actor, "core:iron_pick"))
        grade = quality.mined_grade(sim, self.inv, face, COAL)
        sim.execute(GatherCommand(self.actor, 1, 0))
        qty = self.inv.count(COAL)
        self.assertGreaterEqual(qty, 3)
        self.assertEqual(sim.world.tile_at(face).terrain_id, "core:cave_floor")
        sim.execute(GatherCommand(self.actor, 1, 0))
        self.assertEqual(self.inv.count(COAL), qty)
        self.assertEqual(list(ledger.portions(self.state, "player", COAL, 99)), [(grade, qty)])
        sim.execute(DropCommand(self.actor, COAL, 2))
        self.assertEqual(self.inv.count(COAL), qty - 2)
        self.assertEqual(list(ledger.portions(self.state, "player", COAL, 99)), [(grade, qty-2)])
        self.check_stock()
        sim.execute(PickupCommand(self.actor, item_id=COAL))
        self.assertEqual(self.inv.count(COAL), qty)
        loaded = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(list(ledger.portions(loaded, "player", COAL, 99)), [(grade, qty)])
        self.check_stock()

    def test_seam_skill_and_selected_crafted_pick_affect_coal(self):
        sim, iid = self.sim, "core:iron_pick"
        positions = [WorldPos(x, 0, -2) for x in range(32)]
        values = [quality.assay(None, sim.seed, pos, COAL, 2, 0, 3) for pos in positions]
        self.assertGreater(len(set(values)), 5)
        pos = positions[values.index(min(values))]
        self.assertGreater(quality.assay(None, sim.seed, pos, COAL, 8, 0, 3), min(values))
        self.inv.add(iid, 1)
        marks = []
        for material, q in (("core:copper", 20), ("core:steel", 99)):
            tool = sim.artifacts.create(iid, "player", 0, quality_hint=q,
                                        material_override=material, origin="craft")
            sim.execute(ReadyWeaponCommand(self.actor, iid, tool.uid))
            self.assertEqual(self.state.player_hand_artifact, tool.uid)
            marks.append(quality.mined_grade(sim, self.inv, pos, COAL))
        self.assertGreater(marks[1], marks[0])

    def test_timbers_from_a_real_tree_and_legacy_stock_remain_distinct(self):
        sim = self.sim
        source = sim.player_pos.moved(1, 0)
        old = self.inv.count(WOOD)
        self.inv.add("core:stone_axe", 1)
        sim.execute(ReadyWeaponCommand(self.actor, "core:stone_axe"))
        def tree(pos, *args, **kwargs):
            return "core:oak_tree" if pos == source else None
        with patch.object(sim.resources, "_base_feature", side_effect=tree):
            sim.execute(GatherCommand(self.actor, 1, 0))
            self.assertEqual(sim.resources.feature_at(source).stage, "stump")
        qty = self.inv.count(WOOD) - old
        self.assertGreater(qty, 0)
        q = quality.mined_grade(sim, self.inv, source, WOOD)
        self.assertEqual(list(quality.runs(self.state, "player", WOOD, old+qty)), [(q,qty), (50,old)])
        self.inv.add("core:brush", 1)
        sim.execute(TendFireCommand(self.actor, "torch"))
        self.assertEqual(self.inv.count(WOOD), old + qty - 1)
        self.assertEqual(list(ledger.portions(self.state, "player", WOOD, 99)), [(q,qty-1)])
        self.check_stock()

    def test_shaft_consumes_graded_ladder_wood_and_yields_real_coal(self):
        sim = self.sim
        below = sim.player_pos.moved(0, 0, -1)
        sim.world.set_terrain(below, "core:coal_seam")
        ledger.mark(self.state, "player", WOOD, 2, 80)
        sim.execute(ReadyWeaponCommand(self.actor, "core:iron_pick"))
        sim.execute(ExcavateShaftCommand(self.actor))
        self.assertEqual(sim.world.tile_at(below).terrain_id, "core:shaft")
        self.assertIsNone(ledger.next_grade(self.state, "player", WOOD))
        self.assertEqual(self.inv.count(COAL), 3)
        self.assertTrue(ledger.next_grade(self.state, "player", COAL))
        self.check_stock()

    def test_building_supply_is_spent_once_even_in_a_mixed_stack(self):
        self.inv.add(WOOD, 4)  # Six timbers, five of them graded.
        old = self.inv.count(WOOD)
        ledger.mark(self.state, "player", WOOD, 5, 70)
        self.sim.execute(CargoCommand(self.actor, "build", "crate"))
        spent = old - self.inv.count(WOOD)
        self.assertGreater(spent, 0)
        self.assertEqual(sum(n for _, n in ledger.portions(self.state, "player", WOOD, 99)), max(0, 5-spent))
        self.check_stock()

    def test_reject_orphan_materials_and_counts_larger_than_the_stack(self):
        ledger.mark(self.state, "missing", COAL, 1, 70)
        self.assertIn("unknown material grade holder: missing", ledger.validate(self.state.to_dict()))
        ledger.move(self.state, {COAL: 1}, "missing", "player")
        self.assertIn("material grade count exceeds inventory: player core:coal",
                      ledger.validate(self.state.to_dict(), self.inv.items))
