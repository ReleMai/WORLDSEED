"""Crew members are real, paid people from one town's counted workforce."""
from types import SimpleNamespace as Obj
import sys
import unittest

from tests.test_dock_crews import harbor, act
from tests.test_blood_fleets import market, money, start
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import crew_watch, ocean_trade, dock_work, employment
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.regional_markets import SEAWATCH, calculate
from worldseed.systems.fleet_state import valid_fleet
from worldseed.systems.state import LivingWorldState, NPCState, HouseholdState
from worldseed.ui.town_accounts import town_accounts

NATIVE = sys.platform == "win32" and LIBRARY.is_file()


class ShipHouseholds(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    @unittest.skipUnless(NATIVE, "optional Blood worker")
    def test_native_watches_food_water_storm_and_injury(self):
        sim = market(self.reg)
        rows = [(role, hour, hp, need, need, need, rank, storm, food, 1-food)
                for role in range(3) for hour in (0,4,11,12,16,23)
                for hp in (14,15,100) for need in (0,29,30,34,35,100)
                for rank in (0,10) for storm in (0,54,55,100) for food in (0,1)]
        with terrain_worker(require_full=True) as client, markets_batches(sim,client,True) as stats:
            self.assertEqual(sim.economy.regional_calculation(SEAWATCH,rows),calculate(SEAWATCH,rows))
            self.assertEqual(stats["seawatch"], len(rows))
            self.assertEqual((stats["errors"],stats["fallback"]), (0,0))
        self.assertEqual(calculate(SEAWATCH, [(0,0,100,35,30,0,5,20,1,1)]),
                         (1,1,1,1,7,4))
        self.assertEqual(calculate(SEAWATCH, [(1,6,50,60,40,50,4,0,0,1)]),
                         (0,42,0,1,0,0))

    def ready(self, *, local=False, residents=True):
        sim = harbor(self.reg, carts=False) if local else market(self.reg)
        sim.economy.world = Obj(settlement_plan_version=21)
        state = sim.state
        town = state.settlements["A"]
        town.stocks.update({"core:bread": 24,"core:clean_water":24})
        if residents:
            for role in (("mate", "boatswain") if local else ("captain","mate","boatswain")):
                home = "family:"+role
                uid = "crew:"+role
                actor = NPCState(uid,role.title()+" Reed",24,
                                 "sailor" if role == "captain" else "unemployed",
                                 [],0,5,0,town.uid,town.faction_id,wealth=0,family_uid=home)
                state.npcs[uid] = actor
                state.households[home] = HouseholdState(home,town.uid,[uid])
                if local:
                    sim.npcs._index_npc(actor)
        return sim

    def test_every_role_walks_to_pier_and_observer_cannot_see_unknown_names(self):
        sim = self.ready(local=True)
        state = sim.state
        old = tuple(state.npcs)
        town = state.settlements["A"]
        ship = start(sim)
        self.assertEqual(old,tuple(state.npcs))
        self.assertEqual(len(set(ship.enlisted.values())),3)
        self.assertEqual(ship.enlisted["captain"],"sailorA")
        self.assertEqual(ship.captain,"")
        for role, uid in ship.enlisted.items():
            sailor = state.npcs[uid]
            self.assertEqual(sailor.tasks[0]["kind"],"move")
            self.assertEqual(sailor.tasks[-1]["action"],"dock_signon")
            self.assertFalse(crew_watch.sailing(sailor))
            self.assertIn(uid,state.households[sailor.family_uid].member_uids)
            act(sim,sailor,10)
            self.assertTrue(crew_watch.sailing(sailor))
            self.assertNotIn(sailor,sim.npcs.nearby_npcs(sim.player_pos))
            self.assertEqual(sailor.tasks[0]["post"],role)
            self.assertTrue(valid_fleet(state.to_dict()))
        self.assertEqual(ship.captain,"sailorA")
        state.visited_settlements = state.discovered_settlements = ["A"]
        mate = state.npcs[ship.enlisted["mate"]]
        self.assertNotIn(mate.name,str(town_accounts(state,town)))
        state.introduced_npcs = state.discovered_npcs = [mate.uid]
        before = state.to_dict()
        report = str(town_accounts(state,town))
        self.assertIn(mate.name,report)
        self.assertIn("Household of",report)
        self.assertIn("on watch",report)
        self.assertEqual(before,state.to_dict())
        # A missing watch cannot let an otherwise fully staged ship depart.
        mate.tasks.clear()
        ship.yard_minutes = 0
        ship.handled = sum(ship.goods.values())
        self.assertFalse(dock_work.ready(sim.economy,ship,60))
        self.assertEqual(mate.tasks[-1]["action"],"dock_signon")
        act(sim,mate,70)
        self.assertTrue(dock_work.ready(sim.economy,ship,120))

    def journey(self, sim):
        state, e = sim.state, sim.economy
        money_before = money(state)
        town = state.settlements["A"]
        population = town.population
        ship = start(sim)
        self.assertEqual(town.population, population)
        self.assertEqual(town.labor_pool["sailor"],3)
        self.assertEqual(len(ship.enlisted),3)
        self.assertEqual(ship.enlisted["captain"],ship.captain)
        self.assertEqual(town.stocks["core:clean_water"],12)
        self.assertEqual(town.stocks["core:bread"],12)
        crew = [state.npcs[u] for u in ship.enlisted.values()]
        for actor in crew:
            self.assertIn(actor.uid,state.households[actor.family_uid].member_uids)
            self.assertEqual(actor.inventory["core:clean_water"],4)
            actor.hunger,actor.thirst=70,65
        sim.storm=85
        e.process_caravans(60)
        self.assertTrue(ship.held)
        for actor in crew:
            self.assertLess(actor.hunger,70)
            self.assertLess(actor.thirst,65)
            self.assertEqual(actor.inventory["core:clean_water"],3)
            self.assertEqual(actor.routine_phase,"on_watch")
            self.assertGreater(actor.skill_xp["seamanship"],0)
            self.assertEqual(actor.metabolism["active_hours"],1)
        snapshots=[state.to_dict()]
        self.assertEqual(LivingWorldState.from_dict(snapshots[-1]).to_dict(), snapshots[-1])
        e.process_caravans(60)
        self.assertEqual(snapshots[-1],state.to_dict())
        sim.storm=0
        for minute in range(120,421,60):
            e.process_caravans(minute)
            snapshots.append(state.to_dict())
        self.assertEqual(ship.port,"C")
        self.assertEqual(money_before,money(state))
        for actor in crew:
            self.assertTrue(crew_watch.sailing(actor))
            self.assertGreater(actor.wealth,0)
            self.assertEqual(actor.wealth,state.households[actor.family_uid].total_income)
        town.stocks["core:wood"]=0
        ocean_trade.dispatch(e,480,{})
        for minute in range(540,901,60):
            e.process_caravans(minute)
            snapshots.append(state.to_dict())
        self.assertEqual((ship.port,ship.captain,ship.wages),("A","",{}))
        self.assertEqual(ocean_trade.reserve_crews(state),{})
        self.assertEqual(money_before,money(state))
        self.assertFalse(any(crew_watch.sailing(n) for n in crew))
        self.assertTrue(all(valid_fleet(s) for s in snapshots))
        return snapshots

    def test_aggregate_promotion_debits_slots_provisions_and_owner(self):
        self.journey(self.ready(residents=False))

    @unittest.skipUnless(NATIVE, "optional Blood worker")
    def test_live_crew_native_matches_full_voyage(self):
        sim = self.ready()
        reference = self.journey(self.ready())
        with terrain_worker(require_full=True) as client, markets_batches(sim,client,True) as stats:
            self.assertEqual(self.journey(sim),reference)
            self.assertGreater(stats["seawatch"],3)
            self.assertEqual((stats["errors"],stats["fallback"]), (0,0))

    def test_bad_bindings_and_unfunded_wages(self):
        sim = self.ready()
        ship = start(sim)
        state = sim.state
        captain = state.npcs[ship.captain]
        def check(change):
            raw=state.to_dict()
            change(raw["merchant_ships"][ship.uid],raw)
            self.assertFalse(valid_fleet(raw))
        check(lambda v,s:v["enlisted"].update(mate=captain.uid))
        check(lambda v,s:v["enlisted"].pop("captain"))
        check(lambda v,s:s["npcs"][captain.uid]["tasks"][0].update(post="boatswain"))
        check(lambda v,s:v["wages"].update(unknown=10))
        check(lambda v,s:v["wages"].update({captain.uid:-1}))
        check(lambda v,s:s["npcs"][captain.uid].update(tasks=[]))
        check(lambda v,s:s["households"].pop(captain.family_uid))
        sim.owner.wealth=0
        outstanding=dict(ship.wages)
        crew_watch.settle(state,ship,240)
        self.assertEqual(ship.wages,outstanding)
        sim.owner.wealth=1
        crew_watch.settle(state,ship,300)
        self.assertEqual(sim.owner.wealth,0)
        self.assertEqual(sum(ship.wages.values()),sum(outstanding.values())-1)
        crew_watch.settle(state,ship,300)
        self.assertEqual(sum(ship.wages.values()),sum(outstanding.values())-1)

    def test_seaman_is_not_billed_fed_or_hired_again_ashore(self):
        sim = self.ready()
        ship = start(sim)
        state = sim.state
        actor = state.npcs[ship.captain]
        self.assertFalse(employment.available(actor))
        homes = HouseholdEconomySystem(state,sim.economy.seed,self.reg,sim.economy)
        family = state.households[actor.family_uid]
        self.assertIsNone(homes._carrier(family,actor.home_id))
        self.assertEqual(crew_watch.unbilled(state,1440)["A"],3)
        actor.hunger=55
        homes._consume_food(family,1440)
        self.assertEqual(actor.hunger,55)
        self.assertEqual(crew_watch.unbilled(state,1440)["A"],2)
        self.assertEqual(family.ledger[-1]["needed"],0)
        self.assertEqual(homes.household_wealth(family),actor.wealth)

    def test_inherited_title_does_not_pay_oneself_and_old_fields_are_optional(self):
        sim = self.ready()
        ship = start(sim)
        state = sim.state
        actor = state.npcs[ship.captain]
        ship.owner_uid = actor.uid
        actor.wealth=10
        family = state.households[actor.family_uid]
        before = money(state)
        self.assertTrue(valid_fleet(state.to_dict()))
        crew_watch.settle(state,ship,60)
        self.assertNotIn(actor.uid,ship.wages)
        self.assertEqual(money(state),before)
        self.assertEqual(family.total_income,0)
        legacy = market(self.reg)
        vessel = start(legacy)
        raw = legacy.state.to_dict()
        for field in ("enlisted","wages","watch_minute"):
            del raw["merchant_ships"][vessel.uid][field]
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.merchant_ships[vessel.uid],vessel)

    def test_unfit_crew_holds_passage_until_a_hand_can_steer(self):
        sim = self.ready()
        ship = start(sim)
        for uid in ship.enlisted.values():
            sim.state.npcs[uid].hp = 14
        sim.economy.process_caravans(60)
        self.assertTrue(ship.held)
        self.assertEqual(ship.progress,0)
        sim.state.npcs[ship.enlisted["mate"]].hp = 70
        sim.economy.process_caravans(120)
        self.assertGreater(ship.progress,0)
