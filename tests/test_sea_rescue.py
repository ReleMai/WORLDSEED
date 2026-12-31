"""Prove that relief ships need real hands and stock, sail out and tow back."""
from unittest import TestCase, skipUnless

from tests import test_ship_households as voyage
from tests.test_blood_fleets import start, money, ORE, BREAD
from tools.blood_terrain.worker import terrain_worker
from tools.blood_terrain.markets import markets_batches
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import ocean_trade, sea_rescue
from worldseed.systems.regional_markets import calculate, RESCUE
from worldseed.systems.fleet_state import valid_fleet
from worldseed.systems.state import LivingWorldState
from worldseed.systems.meal_quality import mark, next_grade


class SeaRescue(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def ready(self):
        sim = voyage.ShipHouseholds.ready(self)
        s, e = sim.state, sim.economy
        mark(s, "A", ORE, 1, 82)
        ship = start(sim)
        e.process_caravans(60)
        self.assertGreater(ship.progress,0)
        self.assertEqual(next_grade(s,ship.uid,ORE),82)
        for uid in ship.enlisted.values():
            s.npcs[uid].hp = 10
        return sim, ship

    def replay(self, sim, victim):
        s, e = sim.state, sim.economy
        town = s.settlements["A"]
        people = town.population
        ore = town.stocks[ORE] + victim.goods[ORE]
        copper = money(s)
        ocean_trade.dispatch(e, 90, sim.merchants)
        boat, = [ship for ship in s.merchant_ships.values() if ship.rescue_for]
        self.assertEqual(boat.rescue_for, victim.uid)
        self.assertTrue(boat.enlisted)
        self.assertFalse(set(boat.enlisted.values()) & set(victim.enlisted.values()))
        self.assertEqual(town.population, people)
        self.assertEqual(town.labor_pool["general"],0)
        self.assertTrue(valid_fleet(s.to_dict()))
        self.assertIn("No unassisted", sea_rescue.dispatch(e,90))
        frames = []
        for minute in range(120, 601,60):
            sim.storm = 47 if boat.towing and not any(x["merchant_ships"][boat.uid]["held"]
                                                       for x in frames) else 0
            e.process_caravans(minute)
            if sim.storm:
                self.assertTrue(boat.held)
            raw = s.to_dict()
            self.assertTrue(valid_fleet(raw))
            self.assertEqual(LivingWorldState.from_dict(raw).to_dict(),raw)
            e.process_caravans(minute)
            self.assertEqual(raw,s.to_dict())
            self.assertEqual(money(s),copper)
            frames.append(raw)
            if not victim.destination:
                break
        self.assertTrue(any(v["merchant_ships"][boat.uid]["towing"] for v in frames))
        self.assertEqual(boat.rescues,1)
        self.assertEqual((boat.port, victim.port), ("A","A"))
        self.assertEqual(ore,town.stocks[ORE])
        self.assertEqual(next_grade(s,town.uid,ORE),82)
        self.assertEqual((victim.escrow,victim.commission,victim.deliveries),(0,0,0))
        self.assertEqual(ocean_trade.reserve_crews(s),{})
        return frames

    def test_rescue_refunds_a_failed_export_without_duplicate_goods(self):
        self.replay(*self.ready())

    def test_grounded_ship_needs_an_open_lane_hands_and_wood(self):
        sim, victim = self.ready()
        e, s = sim.economy, sim.state
        town = s.settlements["A"]
        for uid in victim.enlisted.values():
            s.npcs[uid].hp = 100
        victim.condition = 22
        sim.storm = 91
        e.process_caravans(120)
        self.assertTrue(sea_rescue.disabled(s,victim))
        def check():
            before = s.to_dict()
            self.assertIn("No available",sea_rescue.dispatch(e,121))
            self.assertEqual(before,s.to_dict())
        check()
        sim.storm = 0
        sim.opened = False
        check()
        sim.opened = True
        town.labor_pool["general"] = 0
        check()
        town.labor_pool["general"] = 1
        town.stocks["core:wood"] = 0
        check()

    def test_return_tow_credits_the_actual_buyer_once(self):
        sim = voyage.ShipHouseholds.ready(self)
        state,e = sim.state,sim.economy
        ship = start(sim)
        e.process_caravans(300)
        home, buyer = state.settlements["A"],state.settlements["C"]
        buyer.stocks[BREAD] = 190
        buyer.prices[BREAD],home.prices[BREAD] = 1,30
        mark(state,"C",BREAD,3,95)
        # Keep the final hand out of a second paid charter until the call.
        home.labor_pool["general"] = 0
        ocean_trade.dispatch(e,1440,sim.merchants)
        home.labor_pool["general"] = 1
        self.assertEqual(ship.destination,home.uid)
        self.assertGreaterEqual(ship.goods[BREAD],3)
        ship.condition = 10
        copper = money(state)
        self.assertIn("mustered",sea_rescue.dispatch(e,1441))
        # The foreign port call has already provisioned these sailors.
        delivery = home.stocks.get(BREAD,0)+ship.goods[BREAD]
        for tick in range(1500,2700,60):
            e.process_caravans(tick)
            self.assertTrue(valid_fleet(state.to_dict()))
            if not ship.destination:
                break
        self.assertEqual((ship.deliveries,ship.port),(2,"A"))
        self.assertEqual(home.stocks[BREAD],delivery)
        self.assertEqual(state.meal_grades["A"][BREAD],{"95":3})
        self.assertEqual(money(state),copper)
        self.assertEqual(ship.escrow,0)
        self.assertEqual(sum(v.rescues for v in state.merchant_ships.values()),1)

    def test_bad_bindings_rejected(self):
        sim, victim = self.ready()
        sea_rescue.dispatch(sim.economy,90)
        s = sim.state
        boat, = [ship for ship in s.merchant_ships.values() if ship.rescue_for]
        for key,value in (("rescue_for", boat.uid),("rescue_for","missing"),("towing",1),
                          ("lane","sea:bad"),("rescues",-1),("helm_until",True)):
            raw = s.to_dict()
            raw["merchant_ships"][boat.uid][key] = value
            self.assertFalse(valid_fleet(raw))

    @skipUnless(voyage.NATIVE, "optional Blood worker")
    def test_rescue_boundaries_and_native_roundtrip(self):
        expected = self.replay(*self.ready())
        sim, victim = self.ready()
        rows = [(elapsed,storm,hull,skill,casualty,load,open_,tow)
                for elapsed in (0,1,60,1000000) for storm in (0,44,45,54,55,99,100)
                for hull in (0,1,100) for skill in (0,5,10) for casualty in (0,10,100)
                for load in (0,24,48) for open_ in (0,1) for tow in (0,1)]
        with terrain_worker(require_full=True) as client, markets_batches(sim,client,True) as stats:
            self.assertEqual(sim.economy.regional_calculation(RESCUE,rows), calculate(RESCUE, rows))
            self.assertEqual(self.replay(sim,victim),expected)
            self.assertGreater(stats["rescue"],len(rows))
            self.assertEqual((stats["fallback"],stats["errors"]),(0,0))
