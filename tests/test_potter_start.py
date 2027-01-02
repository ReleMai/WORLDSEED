"""Village potters work, store goods and sleep in a real persistent cabin."""
import unittest
from unittest.mock import patch

from tests.test_dev90_workshop import street
from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from tests.test_wheel import trace
from worldseed.entities.components import Inventory
from worldseed.sim.commands import StoreCommand, UseInteriorFurnitureCommand
from worldseed.systems import kilns, pottery, workshop_home, workshop_start
from worldseed.systems.interiors import exit_reachable, placement_clear


class PotterStartTests(unittest.TestCase):
    def test_village_home_and_work_survive_reload(self):
        sim, db = prepared_engine(self)
        sim.state.player_origin = "potter"
        sim.state.player_crafting_discovery_enabled = True
        sim.entities.get(sim.player_id, Inventory).items.clear()
        town, _ = street(sim)
        workshop_start.begin(sim)
        plan = sim.interiors.current_plan()
        site = sim.state.homesteads[plan.building_id]
        self.assertEqual(plan.owner_uid, "player")
        self.assertTrue(sim.homestead.completed(plan.building_id))
        self.assertEqual(len(plan.rooms), 1)
        for turn in range(4):
            rotated = workshop_home._interior(dict(site, orientation=turn), workshop_start.POTTER_TRADE)
            self.assertTrue(exit_reachable(rotated, 2850, 2950))
            for fixture in rotated.furniture:
                self.assertTrue(placement_clear(rotated, fixture.rect, fixture.uid), fixture)
        saved, db = reload_engine(self, sim, db)
        self.assertEqual(saved.state.player_origin, "potter")
        self.assertIn(town.uid, saved.state.visited_settlements)
        self.assertIn(town.uid, saved.state.discovered_settlements)
        self.assertEqual(saved.state.player_languages[town.culture_id], 100)
        self.assertIn("core:throw_clay_pot", saved.state.player_discovered_recipes)
        self.assertEqual(saved.interiors.current_plan().furniture, plan.furniture)
        ids = {f.piece_id: f.uid for f in plan.furniture}
        self.assertEqual(set(ids), {"core:single_bed_piece", "core:house_chest_piece", pottery.WHEEL, pottery.KILN})
        for uid in ids.values():
            self.assertTrue(saved.interiors.furniture_in_reach(uid))
            self.assertEqual(saved.interiors.furniture_use_status(uid), "available")
        inv = saved.entities.get(saved.player_id, Inventory)
        self.assertEqual(inv.count(pottery.CLAY), 6)
        chest = saved.interiors.container_for_furniture(ids["core:house_chest_piece"])
        self.assertEqual(chest.owner, "player")
        iid = "core:wheel_salt_dish"
        contacts = tuple(trace(saved, iid).contacts)
        with patch.object(saved, "_post_action"), \
                patch.object(pottery, "crack_risk", return_value=0):
            saved.execute(UseInteriorFurnitureCommand(saved.player_id, ids[pottery.WHEEL], "throw", iid, contacts))
            self.assertEqual(saved.state.unfired_vessel["id"], iid)
            self.assertEqual(inv.count(pottery.CLAY), 5)
            saved.execute(UseInteriorFurnitureCommand(saved.player_id, ids[pottery.KILN], "fire"))
            self.assertEqual(inv.count(iid), 0)
        saved, _ = reload_engine(self, saved, db)
        inv = saved.entities.get(saved.player_id, Inventory)
        chest = saved.interiors.container_for_furniture(ids["core:house_chest_piece"])
        saved.advance_offline(kilns.CYCLE)
        self.assertEqual(kilns.slots(saved, ids[pottery.KILN])[0]["stage"], "Ready")
        with patch.object(saved, "_post_action"):
            saved.execute(UseInteriorFurnitureCommand(saved.player_id, ids[pottery.KILN], "collect", "0"))
            self.assertEqual(inv.count(iid), 1)
            saved.execute(StoreCommand(saved.player_id, iid, 1, chest.uid))
            self.assertEqual(chest.items, {iid: 1})
        with self.assertRaises(ValueError):
            workshop_start.begin(saved)
