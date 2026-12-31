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
        self._audit_move(pays_toll=True)

    def test_job_move_across_own_post_is_exempt(self):
        self._audit_move(pays_toll=False)

    def _audit_move(self, *, pays_toll):
        temp, db, _, _, entities, pid, sim = generated_markets(test_v090.V090Tests().make_sim)
        self.addCleanup(temp.cleanup)
        self.addCleanup(db.close)
        state = sim.state
        # With balanced populations the western faction controls the post.
        # Exercise both directions on the same generated road.
        left, right = state.settlements.values()
        origin, destination = (right, left) if pays_toll else (left, right)
        family = "family:origin"
        worker = NPCState("npc:robin", "Robin", 26, "mason", [], origin.x, origin.y, 0, origin.uid,
                          origin.faction_id, family_uid=family, wealth=10, children=["npc:child"],
                          inventory={"core:bread": 1})
        child = NPCState("npc:child", "Kit", 9, "child", [], origin.x + 1, origin.y, 0, origin.uid,
                         origin.faction_id, family_uid=family, wealth=2, parents=[worker.uid])
        state.npcs.update({n.uid: n for n in (worker, child)})
        sim.npcs.rebuild_spatial_index()
        # Existing aggregate sites. Control spare beds, sorting demand, food and
        # household hardship. The route, risk, travel time and toll are generated.
        # Balance the two catchments so both factions retain their side of
        # the frontier. In v13 the eastern capital otherwise controls both
        # ends of this road, so there is no customs post or toll to collect.
        destination.population = origin.population = min(origin.population, destination.population)
        destination.market_load = 20
        destination.stocks["core:bread"] = 100
        for town in (origin, destination):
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
        before = origin.population + destination.population

        def cash():
            return sum(n.wealth for n in state.npcs.values()) + origin.wealth + destination.wealth + sum(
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
        self.assertEqual(origin.population + destination.population + cohort.count, before)
        self.assertEqual(cash(), initial_cash)
        self.assertGreater(route.toll_copper, 0)
        self.assertEqual(account.total_spent, route.toll_copper if pays_toll else 0)
        self.assertEqual(account.total_spent, sim.route_planner.route_toll(
            route.physical_route_id, origin.faction_id))
        checkpoint()
        sim.clock.minute = state.clock_minute = cohort.arrive_minute
        sim.migration.process(cohort.arrive_minute)
        self.assertEqual(state.route_infrastructure[route.physical_route_id].traffic, 1)
        self.assertEqual(origin.population + destination.population, before)
        self.assertEqual(worker.inventory, {"core:bread": 1})
        self.assertEqual(worker.home_id, child.home_id)
        self.assertEqual(worker.employer_id, destination.uid)
        self.assertEqual(state.properties[worker.home_id].settlement_id, destination.uid)
        checkpoint()
        for day in (3, 4):
            sim.clock.minute = state.clock_minute = day * 1440
            sim.households.daily_update(sim.clock.minute)
            sim.economy._build_labor_pool(destination)
            sim.employment.daily_update(sim.clock.minute)
        self.assertEqual(account.total_income, worker.employment["rate"] * 4)
        self.assertEqual(destination.market_load, 12)
        self.assertEqual(cash(), initial_cash)
        checkpoint()
