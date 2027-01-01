"""Yard actions spend one real stock and charge the ordinary game clock."""
from types import SimpleNamespace as Box
from unittest import TestCase

from tests import test_dev71_water as water
from tests import test_property_storage_casing as storage
from tests.test_phase4_professions import fixture_piece
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import YardSupplyCommand
from worldseed.systems import yard_work as yard
from worldseed.systems.container_profiles import building_storage_profile
from worldseed.systems.npc_water import draw_tasks, well_stations
from worldseed.systems.state import pos_key


class YardWork(TestCase):
    @classmethod
    def setUpClass(cls):
        storage.PropertyStorageCasingTests.setUpClass()
        cls.registry = storage.PropertyStorageCasingTests.registry
        water.WaterTrips.setUpClass()

    def test_only_drinking_uses_finite_barrel_water(self):
        trip = water.WaterTrips()
        trip.setUp()
        f = trip.f
        f.physical._skeleton.pieces.append(fixture_piece("barrel",yard.BARREL,"shop",3,3))
        f.town.stocks[yard.WATER] = 1
        f.npc.thirst = 80
        self.assertFalse(well_stations(f.professions,f.npc,f.town))
        task = draw_tasks(f.professions,f.npc,f.town,540,'drink')[-1]
        self.assertEqual(f.town.stocks[yard.WATER],1)
        trip.finish(task,545)
        self.assertTrue(f.professions.complete_water(f.npc,f.town,task,570))
        self.assertEqual((f.town.stocks[yard.WATER],f.npc.thirst),(0,25))
        self.assertFalse(f.professions.complete_water(f.npc,f.town,task,571))
        self.assertFalse(yard.drink(f.town))

    def test_player_uses_only_visible_adjacent_supply(self):
        p = WorldPos(0,0,0)
        goal = p.moved(0,-1)
        town = Box(stocks={yard.WATER:1})
        inv = Inventory()
        inv.add(yard.WOOD,2)
        vitals = Box(thirst=60)
        visual = self.registry.settlement_pieces
        fixture = yard.BARREL
        sim = Box(player_id=7,player_pos=p,combat_active=lambda:False,
                  interiors=Box(player_presence=lambda:None),
                  state=Box(settlements={'town':town}),
                  entities=Box(get=lambda actor,cls:vitals if cls is Vitals else inv),
                  settlement_physicalization=Box(cell_at=lambda pos:Box(structure_id='',settlement_id='town'),
                      shell_at=lambda pos:None,piece_def_at=lambda pos:visual[fixture]),
                  visible_tiles_set={pos_key(0,-1,0)})
        command = YardSupplyCommand(7,goal,fixture)
        self.assertGreater(yard.use(sim,command)[0],0)
        self.assertEqual(vitals.thirst,5)
        self.assertEqual(yard.use(sim,command)[0],0)
        fixture = yard.PILES[0]
        self.assertEqual(yard.use(sim,command)[0],0)
        command = YardSupplyCommand(7,goal,fixture)
        self.assertGreater(yard.use(sim,command)[0],0)
        self.assertEqual((town.stocks[yard.WOOD],inv.count(yard.WOOD)),(1,1))
        fixture = yard.BLOCK
        self.assertEqual(yard.adjacent_bonus(sim),8)
        sim.visible_tiles_set.clear()
        self.assertEqual(yard.adjacent_bonus(sim),0)

    def test_trade_shelves_and_crates(self):
        self.assertIn("core:flour",building_storage_profile("bakery").stock)
        self.assertIn("core:flax",building_storage_profile("weavery").stock)
        state,town,physical,_,_,_,stores,*_ = storage.PropertyStorageCasingTests()._fixture()
        crates = [c for c in state.containers.values() if c.profile_id == 'core:supply_crate']
        self.assertTrue(crates)
        seen = set()
        for c in crates:
            structure = physical.structure_by_id(c.property_id)
            # Market counters have a separate rotating assortment of trade goods.
            if structure.function != "market":
                seen.add(structure.function)
                self.assertFalse(set(c.items)-set(building_storage_profile(structure.function,structure).stock))
            c.items.clear()
        self.assertTrue(seen)
        stores.sync_active()
        self.assertTrue(all(not c.items for c in crates))
