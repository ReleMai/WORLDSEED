"""Controlled vacancy on current generated terrain and a real trade road."""
from pathlib import Path
import unittest

from tests import test_v090
from tests.market_fixture import generated_markets
from worldseed.entities.components import Inventory
from worldseed.persistence.database import WorldDatabase
from worldseed.systems.state import LivingWorldState, NPCState


class HiringRoadTests(unittest.TestCase):
    def test_market_toll_cargo_occupancy_pay_and_activity_reconcile(self):
        temp, db, _, _, entities, pid, sim = generated_markets(test_v090.V090Tests().make_sim)
        self.addCleanup(temp.cleanup)
        self.addCleanup(db.close)
        state = sim.state
        west, east = state.settlements.values()
        family = "family:west"
        worker = NPCState("npc:robin", "Robin", 26, "mason", [], west.x, west.y, 0, west.uid,
                          west.faction_id, family_uid=family, wealth=10, children=["npc:child"],
                          inventory={"core:bread": 1})
        child = NPCState("npc:child", "Kit", 9, "child", [], west.x + 1, west.y, 0, west.uid,
                         west.faction_id, family_uid=family, wealth=2, parents=[worker.uid])
        state.npcs.update({n.uid: n for n in (worker, child)})
        sim.npcs.rebuild_spatial_index()
        # Existing aggregate sites. Control spare beds, sorting demand, food and
        # household hardship. The route, risk, travel time and toll are generated.
        # Balance the two catchments so both factions retain their side of
        # the frontier. In v13 the eastern capital otherwise controls both
        # ends of this road, so there is no customs post or toll to collect.
        east.population = west.population
        east.market_load = 20
        east.stocks["core:bread"] = 100
        for town in (west, east):
            town.housing_capacity = town.population + 8
            sim.civics.ensure_settlement(town.uid)
            sim.economy._build_labor_pool(town)
        sim.households.sync()
        account = state.households[family]
        account.days_short = 3
        minute = 2 * 1440
        sim.clock.minute = state.clock_minute = minute
        sim.economy.update_prices()
        sim.economy._ensure_routes(minute)
        before = west.population + east.population

        def cash():
            return sum(n.wealth for n in state.npcs.values()) + west.wealth + east.wealth + sum(
                f.treasury for f in state.factions.values())

        def checkpoint():
            db.save_state(turn=sim.turn, tile_deltas={}, player_id=pid, position=sim.player_pos,
                          inventory=dict(entities.get(pid, Inventory).items), sim_state=state.to_dict())
            self.assertEqual(db.verify(), [])
            reopened = WorldDatabase.open(Path(db.path))
            try:
                saved = LivingWorldState.from_dict(reopened.load_sim_state())
                self.assertEqual(saved.npcs[worker.uid].employment, worker.employment)
                self.assertEqual(saved.npcs[worker.uid].migration_uid, worker.migration_uid)
                self.assertEqual(saved.migration_cohorts, state.migration_cohorts)
            finally:
                reopened.close()

        initial_cash = cash()
        sim.employment.daily_update(minute)
        cohort, = state.migration_cohorts.values()
        route = state.trade_routes[cohort.route_id]
        self.assertEqual(cohort.arrive_minute, minute + route.travel_minutes)
        self.assertGreater(route.travel_minutes, 0)
        self.assertEqual(west.population + east.population + cohort.count, before)
        self.assertEqual(cash(), initial_cash)
        self.assertEqual(account.total_spent, route.toll_copper)
        self.assertGreater(account.total_spent, 0)
        checkpoint()
        sim.clock.minute = state.clock_minute = cohort.arrive_minute
        sim.migration.process(cohort.arrive_minute)
        self.assertEqual(state.route_infrastructure[route.physical_route_id].traffic, 1)
        self.assertEqual(west.population + east.population, before)
        self.assertEqual(worker.inventory, {"core:bread": 1})
        self.assertEqual(worker.home_id, child.home_id)
        self.assertEqual(worker.employer_id, east.uid)
        self.assertEqual(state.properties[worker.home_id].settlement_id, east.uid)
        checkpoint()
        for day in (3, 4):
            sim.clock.minute = state.clock_minute = day * 1440
            sim.households.daily_update(sim.clock.minute)
            sim.economy._build_labor_pool(east)
            sim.employment.daily_update(sim.clock.minute)
        self.assertEqual(account.total_income, worker.employment["rate"] * 4)
        self.assertEqual(east.market_load, 12)
        self.assertEqual(cash(), initial_cash)
        checkpoint()
