"""Local water ownership, leases, delivery and narrow village paths."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests import test_npc_production_economy as production
from tests.test_phase4_professions import fixture_piece
from worldseed.core.coords import WorldPos
from worldseed.systems.npc_equipment import NPCEquipmentSystem, starting_equipment_stock
from worldseed.systems.npc_water import WATER, draw_tasks
from worldseed.systems.state import CropPlot, LivingWorldState
from worldseed.ui.npc_activity import activity_label


class WaterTrips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()

    def setUp(self):
        self.f = production.NPCProductionEconomyTests().fixture("farmer", "core:field_wheat")

    def well(self):
        self.f.physical._skeleton.pieces.append(
            fixture_piece("well-id", "core:stone_well_piece", "well-house", 3, 3))

    def finish(self, task, minute):
        f = self.f
        row = f.state.activity_reservations[task["reservation_uid"]]
        f.npc.x, f.npc.y = row.use_x, row.use_y
        f.activities.progress(row.uid, f.npc.uid, minute)
        self.assertEqual(f.activities.progress(row.uid, f.npc.uid, minute+25), "completed")
        return row

    def test_well_lease_draw_carry_water_exactly_once(self):
        self.well()
        f = self.f
        f.state.crops["8,8,0"] = plot = CropPlot("core:wheat",8,8,0,0,moisture=20)
        task = f.professions.plan_work(f.npc, f.town, 540)[-1]
        self.assertEqual(task["action"], "draw_well_water")
        self.assertFalse(f.professions.complete_water(f.npc,f.town,task,541))
        other = deepcopy(f.npc)
        other.uid = "other"
        self.assertFalse(draw_tasks(f.professions, other, f.town, 541, "drink"))
        replay = deepcopy(task)
        self.finish(task, 545)
        self.assertTrue(f.professions.complete_water(f.npc,f.town,task,570))
        self.assertFalse(f.professions.complete_water(f.npc,f.town,replay,571))
        self.assertEqual(f.npc.inventory[WATER], 1)
        self.assertEqual(plot.moisture, 20)
        f.npc.tasks = f.professions.plan_work(f.npc, f.town, 575)
        before = f.state.to_dict()
        self.assertIn("Hauling",activity_label(f.npc))
        self.assertEqual(before, f.state.to_dict())
        saved = LivingWorldState.from_dict(before)
        self.assertEqual(saved.npcs[f.npc.uid].inventory[WATER], 1)
        task = f.npc.tasks[-1]
        self.assertFalse(f.professions.complete_farm(f.npc,f.town,task,580))
        row = self.finish(task,585)
        self.assertTrue(f.professions.complete_farm(f.npc,f.town,task,610))
        self.assertEqual(row.metadata["water_used"],1)
        self.assertEqual(plot.moisture,55)
        self.assertEqual(f.npc.work_hours_today,1)
        self.assertNotIn(WATER,f.npc.inventory)
        self.assertNotIn(WATER,f.home.items)
        self.assertNotIn(WATER,f.town.stocks)

    def test_no_free_water_when_dry_or_rain_during_the_trip(self):
        f = self.f
        f.state.crops["8,8,0"] = plot = CropPlot("core:wheat",8,8,0,0,moisture=20)
        task = f.professions.plan_work(f.npc, f.town, 540)[-1]
        self.finish(task,545)
        self.assertFalse(f.professions.complete_farm(f.npc,f.town,task,570))
        self.assertEqual(plot.moisture,20)
        f.npc.inventory[WATER] = 1
        task = f.professions.plan_work(f.npc, f.town, 575)[-1]
        self.finish(task,580)
        plot.moisture = 72
        f.professions.complete_farm(f.npc,f.town,task,605)
        self.assertEqual(f.npc.inventory[WATER],1)
        self.assertEqual(plot.moisture,72)

    def test_destroyed_well_cannot_supply_water(self):
        self.well()
        f = self.f
        task = draw_tasks(f.professions, f.npc, f.town, 540, "drink")[-1]
        self.finish(task,545)
        f.npc.thirst = 90
        f.physical.structure_by_id = lambda uid: SimpleNamespace(destroyed=True)
        self.assertFalse(f.professions.complete_water(f.npc,f.town,task,570))
        self.assertEqual(f.npc.thirst,90)

    def test_drink_only_fresh_prepared_bank_or_carried_flask(self):
        f = self.f
        f.npc.thirst = 90
        tags = {(1,0):("water_source","saltwater"),(40,-1):("freshwater",)}
        f.world.prepared_tile_at = lambda p: SimpleNamespace(
            terrain=SimpleNamespace(tags=tags.get((p.x,p.y),())))
        f.ai.generate_plan(f.npc,f.town,540,"drink")
        task = f.npc.tasks[-1]
        self.assertEqual(task["action"],"drink_freshwater")
        row = self.finish(task,545)
        self.assertEqual((row.x,row.y),(40,-1))
        self.assertTrue(f.professions.complete_water(f.npc,f.town,task,570))
        self.assertEqual(f.npc.thirst,45)
        self.assertNotIn(WATER,f.npc.inventory)
        f.npc.tasks = []
        f.npc.inventory[WATER] = 1
        f.ai.generate_plan(f.npc,f.town,575,"drink")
        f.ai.execute_tick(f.npc,f.town,580,WorldPos(0,0))
        self.assertEqual(f.npc.thirst,45)
        f.ai.execute_tick(f.npc,f.town,585,WorldPos(0,0))
        self.assertLess(f.npc.thirst,45)
        self.assertNotIn(WATER,f.npc.inventory)

    def test_oncoming_walkers_pass_only_when_side_lane_unlocks(self):
        f = self.f
        a = f.npc
        b = deepcopy(a)
        b.uid = "other"
        f.state.npcs[b.uid] = b
        a.x, b.x = 2,3
        for n, goal in ((a,6),(b,0)):
            n.tasks = [dict(kind="move",x=goal,y=0,exact=True,physical_path=True)]
        f.ai.rebuild_spatial_index()
        f.world.is_passable = lambda p: (0 <= p.x <= 6 and p.y == 0) or (p.x,p.y) == (1,1)
        f.ai.property_security = SimpleNamespace(
            blocks_actor=lambda p,uid,minute: p.y == 1 and minute < 550)
        for minute in range(540,625,5):
            for n in (a,b):
                if n.tasks:
                    f.ai.execute_tick(n, f.town, minute, WorldPos(0,0))
                self.assertNotEqual((a.x,a.y),(b.x,b.y))
                self.assertTrue(f.world.is_passable(WorldPos(n.x,n.y)))
            if minute < 550:
                self.assertEqual((a.x,b.x),(2,3))
        self.assertEqual((a.x,b.x),(6,0))

    def test_sealed_frontage_rechecked_without_exhaustive_path_search(self):
        f = self.f
        f.npc.tasks = [dict(kind="move", x=6, y=0, physical_path=True)]
        checks = []
        def passable(p):
            checks.append(p)
            return abs(p.x-6)+abs(p.y) > 1
        f.world.is_passable = passable
        f.ai.execute_tick(f.npc, f.town, 540, WorldPos(0,0))
        self.assertLessEqual(len(checks), 6)
        self.assertEqual(f.npc.x, 0)
        f.world.is_passable = lambda p: True
        f.ai.execute_tick(f.npc, f.town, 541, WorldPos(0,0))
        self.assertGreater(f.npc.x, 0)

    def test_no_water_retries_after_other_needs_and_pays_for_market_supply(self):
        f = self.f
        f.npc.hunger = 90
        f.npc.thirst = 100
        f.ai.generate_plan(f.npc,f.town,540,"drink")
        self.assertEqual(activity_label(f.npc),"Waiting for water")
        self.assertEqual(f.ai.select_utility_goal(f.npc,f.town,560)[0],"eat")
        self.assertEqual(f.npc.thirst,100)
        self.assertEqual(f.ai.select_utility_goal(f.npc,f.town,630)[0],"drink")
        f.town.stocks[WATER] = 1
        f.ai.generate_plan(f.npc,f.town,630,"drink")
        cash = f.npc.wealth + f.town.wealth
        old = f.npc.wealth
        for minute in range(630,675,5):
            if f.npc.tasks:
                f.ai.execute_tick(f.npc,f.town,minute,WorldPos(0,0))
        self.assertLess(f.npc.thirst,100)
        self.assertLess(f.npc.wealth,old)
        self.assertEqual(f.npc.wealth+f.town.wealth,cash)
        self.assertEqual(f.town.stocks.get(WATER,0),0)
        self.assertNotIn(WATER,f.npc.inventory)

    def test_waterskin_issued_once_and_not_used_up_by_water_delivery(self):
        self.well()
        f = self.f
        f.npc.assigned_process_id = "core:draw_settlement_water"
        registry = f.professions.registry
        equipment = NPCEquipmentSystem(f.state,registry)
        f.town.stocks = starting_equipment_stock([f.npc],registry)
        self.assertEqual(f.town.stocks["core:waterskin"],1)
        equipment.provision_settlement(f.town)
        self.assertEqual(equipment.provision_settlement(f.town),0)
        self.assertEqual(f.town.stocks.get("core:waterskin",0),0)
        f.npc.tasks = f.professions.plan_work(f.npc,f.town,540)
        carried = False
        stored = False
        for minute in range(540,715,5):
            if not f.npc.tasks:
                break
            f.ai.execute_tick(f.npc,f.town,minute,WorldPos(0,0))
            carried |= f.npc.inventory.get(WATER,0) == 4
            stored |= f.home.items.get(WATER,0) == 4
        self.assertTrue(carried and stored)
        self.assertEqual(f.npc.inventory["core:waterskin"],1)
        self.assertEqual(f.town.stocks.get(WATER,0) + f.home.items.get(WATER,0)
                         + f.npc.inventory.get(WATER,0),4)
