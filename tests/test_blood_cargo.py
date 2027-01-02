"""The same load must survive every inventory boundary, including a Python reload."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_rc5_gameplay as fixtures
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CargoCommand, ReadyWeaponCommand, MoveCommand, ClearReadyWeaponCommand
from worldseed.systems import hauling
from worldseed.systems.cargo_rules import freight
from worldseed.systems.cargo_state import Cargo, cargo_errors, ground, held, slots
from worldseed.systems.regional_markets import HANDLING
from worldseed.systems.state import LivingWorldState

ORE = "core:iron_ore"


class HandTests(unittest.TestCase):
    def make(self, *, mining=False):
        # Keep room for the loose chip and the full crusher yield.
        gear = ({ORE:2, "core:wood":2, "core:plant_cordage":1,
                 "core:sledgehammer":1, "core:iron_pick":1, "core:oak_bucket":1} if mining else
                {ORE:3, "core:wood":8, "core:plant_cordage":3,
                 "core:iron_bloom":1, "core:iron_pick":1,
                 "core:oak_bucket":1, "core:copper_coin":60})
        td, db, reg, world, entities, actor, sim = fixtures.RC5GameplayTests().make_sim(
            seed=b"engine-house", gen_version=4, items=gear)
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        for dx,dy in ((0,0),(1,0),(0,1)):
            world.set_terrain(sim.player_pos.moved(dx,dy),"core:grass")
        sim._discover(sim.player_pos)
        return sim

    def cycle(self, sim):
        s, a = sim.state, sim.player_id
        inv = sim.entities.get(a, Inventory)
        def act(*args, **kw):
            now = sim.clock.minute
            sim.execute(CargoCommand(a,*args,**kw))
            self.assertGreater(sim.clock.minute,now,sim.log[-1].message)
        act("build","cart")
        cart, = s.carts.values()
        act("build","crate")
        load, = s.cargo.values()
        act("pack",load.uid,item=ORE,count=3)
        self.assertEqual(inv.count(ORE),0)
        sim.execute(ReadyWeaponCommand(a,"core:iron_pick"))
        sim.execute(CargoCommand(a,"lift",load.uid))
        self.assertIsNone(held(s))
        sim.execute(ClearReadyWeaponCommand(a))
        act("lift",load.uid)
        self.assertLess(hauling.speed(s,sim.registry),.62)
        sim.execute(ReadyWeaponCommand(a,"core:iron_pick"))
        self.assertFalse(s.player_held_tool or s.player_readied_weapon)
        act("load",load.uid,cart.uid)
        act("pull",cart.uid)
        p = sim.player_pos
        sim.execute(MoveCommand(a,1,0))
        self.assertEqual(sim.player_pos,p.moved(1,0))
        self.assertEqual((cart.x,cart.y),(p.x,p.y))
        act("park",cart.uid)
        act("unload",load.uid,cart.uid)
        self.assertIs(held(s),load)
        sim.execute(CargoCommand(a,"drop",load.uid,x=400))
        self.assertIs(held(s),load)
        act("drop",load.uid,x=p.x,y=p.y)
        self.assertEqual(load.holder,ground(p))
        self.assertFalse(list(cargo_errors(s.to_dict())))
        self.assertEqual(LivingWorldState.from_dict(s.to_dict()).cargo,s.cargo)
        act("unpack",load.uid,item=ORE,count=3)
        self.assertEqual(inv.count(ORE),3)
        self.assertFalse(load.items)
        return s.to_dict(),inv.items,sim.clock.minute

    def test_cart_roundtrip(self):
        self.cycle(self.make())

    @unittest.skipUnless(sys.platform=="win32" and LIBRARY.is_file(),"optional Blood worker")
    def test_native_handling(self):
        reference = self.cycle(self.make())
        sim = self.make()
        rows = [(n%21,n*53%91001,n*97%75000,n*43%70000,n%2500,n%1871,n%115) for n in range(4096)]
        with terrain_worker(require_full=True) as client, markets_batches(sim,client,True) as stats:
            self.assertEqual(sim.economy.regional_calculation(HANDLING,rows),freight(rows))
            self.assertEqual(self.cycle(sim),reference)
        self.assertGreater(stats["handling"],len(rows))
        self.assertEqual(stats["verified"],stats["batches"])
        self.assertEqual(stats["errors"]+stats["fallback"],0)

    def test_heavy_load_and_malformed_save(self):
        sim = self.make()
        s = sim.state
        n = 40000//sim.registry.items[ORE].mass_g
        load = Cargo("cargo:1","barrel",ground(sim.player_pos),{ORE:n})
        s.cargo[load.uid] = load
        s.player_attributes["strength"] = 1
        sim.execute(CargoCommand(sim.player_id,"lift",load.uid))
        self.assertIsNone(held(s))
        self.assertIn("heavy",sim.log[-1].message)
        sim.execute(CargoCommand(sim.player_id,"unpack",load.uid,item=ORE,count=n-1))
        self.assertIn("heavy",sim.log[-1].message)
        self.assertEqual(load.items,{ORE:n})
        from worldseed.sim.commands import DropCommand
        inv=sim.entities.get(sim.player_id, Inventory)
        for item, count in list(inv.items.items()):
            sim.execute(DropCommand(sim.player_id,item,count))
        for count in (n//2, n-n//2-1):
            sim.execute(CargoCommand(sim.player_id,"unpack",load.uid,item=ORE,count=count))
            sim.execute(DropCommand(sim.player_id,ORE,count))
        self.assertEqual(load.items,{ORE:1})
        sim.execute(CargoCommand(sim.player_id,"lift",load.uid))
        self.assertIs(held(s),load)
        s.cargo["cargo:2"] = Cargo("cargo:2","crate","player")
        self.assertTrue(list(cargo_errors(s.to_dict())))

    def test_bulk_processing_and_wagon(self):
        sim = self.make(mining=True)
        s, a = sim.state, sim.player_id
        inv = sim.entities.get(a, Inventory)
        self.assertTrue(hauling.bulky_yield(sim,"boulder",ORE,3,sim.player_pos))
        rock, = s.cargo.values()
        sim.execute(ReadyWeaponCommand(a,"core:sledgehammer"))
        sim.execute(CargoCommand(a,"chip",rock.uid))
        self.assertEqual(inv.count(ORE),5)
        self.assertFalse(s.cargo)
        sim.execute(ClearReadyWeaponCommand(a))
        self.assertTrue(hauling.bulky_yield(sim,"bundle","core:wheat",4,sim.player_pos))
        bundle, = s.cargo.values()
        sim.execute(CargoCommand(a,"lift",bundle.uid))
        wagon = SimpleNamespace(uid="train",wagons=1,near=True)
        with patch("worldseed.systems.caravan_trade.visible_caravans",return_value=[wagon]):
            sim.execute(CargoCommand(a,"load",bundle.uid,"train"))
            self.assertEqual(bundle.holder,"train")
            sim.execute(CargoCommand(a,"unload",bundle.uid,"train"))
            self.assertIs(held(s),bundle)
        p = sim.player_pos
        sim.execute(CargoCommand(a,"drop",bundle.uid,x=p.x,y=p.y))
        sim.execute(CargoCommand(a,"thresh",bundle.uid))
        self.assertEqual(inv.count("core:wheat"),4)
        self.assertFalse(s.cargo)

    def test_team_payment_and_slot_limits(self):
        from worldseed.systems.state import SettlementState
        sim = self.make()
        s, a = sim.state, sim.player_id
        sim.execute(CargoCommand(a,"build","cart"))
        v, = s.carts.values()
        self.assertEqual(slots(v),3)
        town = SettlementState("port","Port",0,0,0,0,60,"c","r","f",livestock_species_ids=["core:cow"])
        s.settlements[town.uid] = town
        s.visited_settlements.append(town.uid)
        before = town.wealth
        with patch.object(sim.npc_commerce,"market_position",return_value=sim.player_pos):
            # A species preference alone cannot provide a team.
            self.assertEqual(hauling.operate(sim,CargoCommand(a,"team",v.uid))[0],0)
            self.assertEqual(town.wealth,before)
            from worldseed.systems.state import CreatureState
            s.creatures["ox"] = CreatureState("ox","core:cow",1,2,0,78,domestic=True,
                                               pen_id="pen",settlement_id=town.uid)
            minutes, _ = hauling.operate(sim,CargoCommand(a,"team",v.uid))
            self.assertGreater(minutes,0)
            self.assertEqual(slots(v),6)
            self.assertEqual(town.wealth,before+60)
            self.assertEqual(sim.entities.get(a,Inventory).count("core:copper_coin"),0)
            self.assertEqual(hauling.operate(sim,CargoCommand(a,"team",v.uid))[0],0)
        for n in range(6):
            uid = f"cargo:test{n}"
            s.cargo[uid] = Cargo(uid,"crate",v.uid)
        s.cargo["test"] = Cargo("test","barrel","player")
        self.assertEqual(hauling.operate(sim,CargoCommand(a,"load","test",v.uid))[0],0)
        self.assertFalse(list(cargo_errors(s.to_dict())))
        s.cargo["test"].holder = v.uid
        self.assertTrue(list(cargo_errors(s.to_dict())))

    def test_working_team_needs_real_care_and_a_clear_stall(self):
        from worldseed.systems.state import CreatureState, SettlementState
        from worldseed.systems.water_pails import FULL, EMPTY
        from worldseed.ui.cargo_menu import _rows
        from worldseed.presentation.caravan_art import visible_carts

        sim = self.make()
        s, actor = sim.state, sim.player_id
        inv = sim.entities.get(actor,Inventory)
        sim.execute(CargoCommand(actor,"build","cart"))
        cart, = s.carts.values()
        start = sim.player_pos
        town = SettlementState("port","Port",0,0,0,0,60,"c","r","f",livestock_species_ids=["core:cow"])
        s.settlements[town.uid] = town
        s.visited_settlements.append(town.uid)
        s.creatures["ox"] = ox = CreatureState("ox","core:cow",1,2,0,78,domestic=True,
                    pen_id="pen",settlement_id=town.uid,hunger=64,thirst=48,last_product_day=7)

        def act(action):
            return hauling.operate(sim,CargoCommand(actor,action,cart.uid))[0]

        with patch.object(sim.npc_commerce,"market_position",return_value=start):
            self.assertEqual(act("team"),5)
            before = s.to_dict()
            rows = _rows(SimpleNamespace(sim=sim,player_id=actor))
            self.assertTrue(any(ox.name in label and "Thirst" in label for label,_ in rows))
            self.assertFalse(list(visible_carts(sim,set())))
            self.assertEqual(len(list(visible_carts(sim,{(cart.x,cart.y,cart.z)}))),1)
            self.assertEqual(s.to_dict(),before)
            self.assertEqual(act("feed_ox"),0)
            inv.add("core:barley",1)
            self.assertEqual(act("feed_ox"),3)
            self.assertEqual((inv.count("core:barley"),ox.hunger),(0,32))
            buckets = inv.count(EMPTY)
            inv.add(FULL,1)
            s.player_held_tool = FULL
            self.assertEqual(act("water_ox"),2)
            self.assertEqual((ox.thirst,inv.count(FULL),inv.count(EMPTY),s.player_held_tool),
                             (0,0,buckets+1,EMPTY))
            s.player_held_tool = ""
            self.assertEqual(act("pull"),1)
            ox.thirst = 90
            sim.execute(MoveCommand(actor,1,0))
            self.assertEqual((sim.player_pos,cart.work),(start,0))
            ox.thirst = 5
            sim.execute(MoveCommand(actor,1,0))
            self.assertEqual(sim.player_pos,start.moved(1,0))
            self.assertEqual((ox.x,ox.y,cart.distance),(start.x+1,start.y,1))
            self.assertEqual(act("park"),1)
            self.assertEqual((ox.x,ox.y),(cart.x,cart.y))
            sim.settlement_population.active_pens["pen"] = (frozenset({(1,2)}),["ox"])
            for i in range(4):
                uid = f"cargo:{i}"
                s.cargo[uid] = Cargo(uid,"crate",cart.uid)
            self.assertEqual(act("release_ox"),0)
            del s.cargo["cargo:3"]
            self.assertEqual(act("release_ox"),5)
            self.assertIs(s.creatures["ox"],ox)
            self.assertEqual((ox.x,ox.y,ox.last_product_day,slots(cart)),(1,2,7,3))

    def test_bucket_and_crusher(self):
        from worldseed.systems.state import FluidCell, StructureInstance, pos_key
        sim = self.make(mining=True)
        inv = sim.entities.get(sim.player_id,Inventory)
        s, a, p = sim.state, sim.player_id, sim.player_pos
        key = pos_key(p.x,p.y,p.z)
        s.fluids[key] = FluidCell(p.x,p.y,p.z,"water",5)
        sim.execute(ReadyWeaponCommand(a,"core:oak_bucket"))
        self.assertTrue(hauling.operate(sim,CargoCommand(a,"fill",x=p.x,y=p.y))[0])
        self.assertEqual(s.player_held_tool,"core:water_bucket")
        self.assertNotIn(key,s.fluids)
        self.assertTrue(hauling.operate(sim,CargoCommand(a,"pour",x=p.x,y=p.y))[0])
        self.assertEqual(s.fluids[key].amount,5)
        self.assertEqual(inv.count("core:oak_bucket"),1)
        self.assertFalse(inv.count("core:water_bucket"))
        sim.execute(ClearReadyWeaponCommand(a))
        self.assertTrue(hauling.bulky_yield(sim,"boulder",ORE,3,p))
        rock, = s.cargo.values()
        self.assertEqual(hauling.operate(sim,CargoCommand(a,"crush",rock.uid))[0],0)
        x = p.x+1
        s.structures[pos_key(x,p.y,p.z)] = StructureInstance("core:ore_crusher",x,p.y,p.z)
        self.assertEqual(hauling.operate(sim,CargoCommand(a,"crush",rock.uid))[0],5)
        self.assertEqual(inv.count(ORE),7)
        self.assertFalse(s.cargo)

    def test_completed_vein_splits_into_one_chip_and_a_physical_boulder(self):
        from worldseed.core.rng import hash_u64
        from worldseed.core.coords import WorldPos
        from worldseed.entities.components import Position
        from worldseed.sim.commands import GatherCommand
        sim = self.make(mining=True)
        x = next(x for x in range(64) if hash_u64(sim.seed,"ore-boulder",x,0,-1)%2==0)
        face = WorldPos(x,0,-1)
        a = sim.player_id
        sim.entities.get(a,Position).value = face.moved(-1,0)
        sim.world.set_terrain(sim.player_pos,"core:cave_floor")
        sim.world.set_terrain(face,"core:iron_vein")
        sim._discover(sim.player_pos)
        inv = sim.entities.get(a,Inventory)
        inv.add("core:steel_pick",1)
        sim.execute(ReadyWeaponCommand(a,"core:steel_pick"))
        sim.execute(GatherCommand(a,1,0))
        self.assertEqual(sim.world.tile_at(face).terrain_id,"core:cave_floor")
        self.assertEqual(inv.count(ORE),3)
        rock, = sim.state.cargo.values()
        self.assertEqual(rock.holder,ground(face))
        self.assertGreaterEqual(rock.items[ORE],2)
        sim.execute(ClearReadyWeaponCommand(a))
        sim.execute(CargoCommand(a,"lift",rock.uid))
        self.assertIs(held(sim.state),rock)
