"""Carry the exact damaged instance through a working smithy."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests import test_smithing
from tests.test_homestead_access import reload_engine
from worldseed.entities.components import Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import smith_repair as repair
from worldseed.systems.smith_shop import FURNACE, ANVIL, TROUGH, TONGS, HAMMER, ARMOR_HAMMER


class RepairTests(TestCase):
    def setUp(self):
        self.shop = shop = test_smithing.SmithyTests()
        self.addCleanup(shop.doCleanups)
        shop.setUp()
        self.act = shop.act
        shop.inv.items.clear()
        shop.inv.items.update({TONGS: 1, HAMMER: 1, ARMOR_HAMMER: 1, "core:coal": 5})

    @property
    def sim(self):
        return self.shop.sim

    def gear(self, iid, material="core:iron", condition=35):
        self.shop.inv.add(iid, 1)
        a = self.sim.artifacts.create(iid, "Test smith", self.sim.clock.minute, 87, material, origin="craft")
        a.condition = condition
        return a

    def lift(self, uid):
        self.act(FURNACE, "wait")
        self.act(FURNACE, "lift")
        self.assertEqual(self.shop.work["stage"], "carry")
        self.assertEqual(self.shop.work["repair"], uid)
        self.assertEqual(self.sim.state.player_held_tool, TONGS)

    def test_named_sword_roundtrip_reheat_and_identity(self):
        a = self.gear("core:iron_sword", "core:steel")
        a.name = "Snow on iron"
        a.components["blade"]["condition"] = 24
        a.components["maintenance"] = {"wear_remainder": 50}
        self.gear(a.base_item, condition=100)
        self.gear(a.base_item, "core:wood")
        self.sim.combat.ready_weapon(a.base_item, self.shop.inv, a.uid)
        snap = self.sim.state.to_dict()
        self.assertEqual(repair.candidates(self.sim), [a])
        self.assertEqual(snap, self.sim.state.to_dict())
        self.act(FURNACE, "heat_gear", a.uid, (0,))
        self.assertEqual(self.shop.inv.count(a.base_item), 2)
        self.assertEqual(self.sim.state.player_hand_artifact, "")
        self.assertEqual(a.owner, repair.WORK)
        snap = self.sim.state.to_dict()
        self.assertEqual(validate_sim_state(snap, player_inventory=self.shop.inv.items), [])
        for key, value in (("repair", "ghost"), ("item", "core:iron_bloom"), ("stage", "mold"),
                           ("count", 2), ("rid", "core:iron_helmet")):
            bad = deepcopy(snap)
            bad["smith_work"][key] = value
            self.assertIn("invalid smithing work", validate_sim_state(bad))
        self.lift(a.uid)
        self.shop.sim, self.shop.db = reload_engine(self, self.sim, self.shop.db)
        self.act(TROUGH, "finish")
        self.assertEqual(self.shop.work["stage"], "carry")
        self.act(ANVIL, "place")
        self.act(ANVIL, "pattern", "core:iron_helmet")
        self.assertEqual(self.shop.work["rid"], "")
        self.shop.work["heat"] = [0] * 16
        self.assertIn("cold", self.act(ANVIL, "repair", HAMMER))
        self.act(ANVIL, "lift")
        self.act(FURNACE, "heat")
        self.lift(a.uid)
        self.act(ANVIL, "place")
        self.assertIn("Repaired", self.act(ANVIL, "repair", HAMMER))
        self.assertFalse(self.shop.work)
        self.assertIn("mended", self.sim.state.mood_until)
        restored = self.sim.state.artifacts[a.uid]
        self.assertEqual((restored.owner, restored.condition), ("player", 100))
        self.assertEqual(restored.components["blade"]["condition"], 100)
        self.assertEqual(restored.components["maintenance"]["wear_remainder"], 0)
        self.assertEqual((restored.name, restored.quality, restored.material), (a.name, a.quality, a.material))
        self.assertEqual(restored.components["gear"], a.components["gear"])
        self.assertEqual(self.shop.inv.count(a.base_item), 3)

    def test_real_break_requires_matching_stock_and_cannot_duplicate(self):
        a = self.gear("core:iron_pick", condition=1)
        self.sim.combat.ready_weapon(a.base_item, self.shop.inv, a.uid)
        for _ in range(4):
            repair.wear_tool(self.sim, self.shop.inv, {"core:iron_ore": 3})
        self.assertEqual(self.shop.inv.count(a.base_item), 0)
        self.assertEqual(self.sim.state.player_held_tool, "")
        self.assertTrue(repair.broken(a))
        scraps = self.shop.inv.count("core:metal_scraps")
        self.assertGreater(scraps, 0)
        self.assertEqual(repair.candidates(self.sim), [a])
        self.assertIn("Bring", self.act(FURNACE, "heat_gear", a.uid))
        self.assertEqual(self.shop.inv.count("core:coal"), 5)
        iid = "core:iron_bloom"
        units = repair._stock(self.sim, a)[iid]
        self.assertGreaterEqual(self.sim.registry.items[iid].mass_g * units, self.sim.registry.items[a.base_item].mass_g)
        self.shop.inv.add(iid, units)
        for action in ("bank", "repair"):
            self.act(FURNACE, "heat_gear", a.uid)
            self.lift(a.uid)
            self.act(ANVIL, "place")
            self.shop.inv.remove(iid, units)
            self.assertIn("Need", self.act(ANVIL, "repair", HAMMER))
            self.shop.inv.add(iid, units)
            self.act(ANVIL, action, HAMMER)
            self.assertFalse(self.shop.work)
            self.assertEqual(self.shop.inv.count(a.base_item), int(action == "repair"))
        self.assertEqual(self.shop.inv.count(iid), 0)
        self.assertEqual(self.shop.inv.count("core:metal_scraps"), scraps)
        self.assertFalse(repair.candidates(self.sim))
        self.assertEqual((a.owner, a.condition), ("player", 100))

    def test_armor_and_capacity_rejections_are_atomic(self):
        a = self.gear("core:iron_helmet")
        self.sim.state.player_equipped_artifacts["head"] = a.uid
        self.assertNotIn(a, repair.candidates(self.sim))
        self.sim.state.player_equipped_artifacts.pop("head")
        self.act(FURNACE, "heat_gear", a.uid)
        self.lift(a.uid)
        self.act(ANVIL, "place")
        self.assertEqual(repair.hammer(self.sim, self.shop.work), ARMOR_HAMMER)
        self.assertIn("Use", self.act(ANVIL, "repair", HAMMER))
        self.shop.inv.add("core:stone", 200)
        for action in ("bank", "repair"):
            self.assertIn("Too heavy", self.act(ANVIL, action, ARMOR_HAMMER))
            self.assertEqual((a.owner, a.condition), (repair.WORK, 35))
        self.shop.inv.remove("core:stone", 200)
        self.act(ANVIL, "repair", ARMOR_HAMMER)
        self.assertEqual((a.owner, a.condition), ("player", 100))

    def test_armor_breaks_record_ownership(self):
        a = self.gear("core:iron_helmet", condition=1)
        self.shop.inv.remove(a.base_item, 1)
        self.sim.state.player_equipment["head"] = a.base_item
        self.sim.state.player_equipped_artifacts["head"] = a.uid
        self.sim.combat.resolve_player_hit(Vitals(hp=10000, blood=10000), "head", 64, "blunt", "melee", 30)
        self.assertIn(a, repair.candidates(self.sim))

    def test_dropped_tongs_return_damaged_item(self):
        sword = self.gear("core:iron_sword")
        self.act(FURNACE, "heat_gear", sword.uid)
        self.lift(sword.uid)
        plan = self.sim.interiors.current_plan()
        with patch("worldseed.systems.respawn.nearby_land_spawn", return_value=self.sim.player_pos):
            self.sim._handle_death("test")
        pile = plan.piles[-1]
        self.assertEqual(pile.items[sword.base_item], 1)
        self.assertEqual((sword.owner, sword.condition), (f"{plan.uid}:pile:{pile.uid}", 35))
        self.assertFalse(self.shop.work)
        self.assertFalse(self.shop.inv.count(sword.base_item))
