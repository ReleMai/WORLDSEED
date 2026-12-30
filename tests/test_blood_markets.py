"""Exercise the same stock, treasury, travel and diplomacy owners in both engines."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.society import society_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.economy import EconomySystem
from worldseed.systems.factions import FactionSystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.migration import MigrationSystem
from worldseed.systems.regional_markets import BIDS, MANIFEST, calculate, competition
from worldseed.systems.state import (CaravanState, FactionState, HouseholdState, LivingWorldState,
                                     MigrationCohortState, RouteInfrastructureState, SettlementState, TradeRouteState)
from worldseed.ui.town_accounts import trade_outlook

ORE = 'core:iron_ore'
DAY = 1440


def fixture(registry):
    state = LivingWorldState()
    for i, uid in enumerate('ABC'):
        state.settlements[uid] = SettlementState(uid, uid, i, 0, i*512, 0, 100, 'c', 'r',
            'west' if uid != 'C' else 'east', wealth=5000, housing_capacity=104,
            stocks={ORE: 140 if uid != 'C' else 0})
    for f in ('west', 'east'):
        state.factions[f] = FactionState(f, f, 'c')
    for origin in 'AB':
        route = TradeRouteState(origin+'C', origin, 'C', 1, 1, 25, travel_minutes=720,
                                physical_route_id='road'+origin)
        state.trade_routes[route.uid] = route
        state.route_infrastructure[route.physical_route_id] = RouteInfrastructureState(route.physical_route_id)
    history = HistorySystem(state)
    seed = b'civ-demand-test'
    e = EconomySystem(state, registry, seed, history)
    e.update_prices()
    return SimpleNamespace(economy=e, state=state, migration=MigrationSystem(state, seed, history),
                           factions=FactionSystem(state, seed, history))


def exercise(sim):
    state, e = sim.state, sim.economy
    state.trade_routes['AC'].contested = True
    state.trade_routes['AC'].toll_copper = 5
    e._create_caravans(0)
    e.process_caravans(DAY)
    for uid in 'AB':
        state.settlements[uid].food_stress = 25
        state.settlements[uid].unemployment = 40
        state.households[uid] = HouseholdState(uid, uid, ['member'], days_short=5, hardship_score=55)
    with patch('worldseed.systems.migration.hash_u64', return_value=0):
        sim.migration.monthly_update(30*DAY)
    sim.factions.monthly_update(30*DAY)
    return state.to_dict()


class MarketTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def test_competing_bids_protect_stocks_budget_and_pending_cargo(self):
        sim = fixture(self.reg)
        s, e = sim.state, sim.economy
        s.trade_routes['AC'].danger = 70
        for minute in (0, 1):
            e._create_caravans(minute)
        ships = list(s.caravans.values())
        self.assertEqual([(c.origin, c.goods[ORE]) for c in ships], [('B', 25), ('A', 5)])
        self.assertEqual(sum(t.stocks[ORE] for t in s.settlements.values()) + sum(c.goods[ORE] for c in ships), 280)
        # Escort the second load so this test isolates settlement of both bills.
        for ship in ships:
            ship.guards = 20
        e.process_caravans(DAY)
        self.assertTrue(all(c.status == "arrived" for c in ships))
        self.assertEqual(sum(t.stocks[ORE] for t in s.settlements.values()), 280)
        self.assertEqual(sum(t.wealth for t in s.settlements.values()), 15000)

    def test_shortage_and_firm_orders_use_different_reserves(self):
        row = (120, 30, 110, 20, 75, 3, 8, 35, 5000, 10, 0, 12, 0, 0, -11)
        self.assertEqual(calculate(BIDS, [row]), (0, 0))
        qty, score = calculate(BIDS, [row[:2] + (40,) + row[3:]])
        self.assertEqual(qty, 35)
        self.assertGreater(score, 0)

    def test_road_closure_beds_in_transit_and_household_pressure(self):
        sim = fixture(self.reg)
        sim.state.route_infrastructure['roadA'].blocked = True
        exercise(sim)
        group, = sim.state.migration_cohorts.values()
        self.assertEqual((group.origin, group.count, group.route_id), ('B', 4, 'BC'))
        self.assertIn('work', group.reason)
        self.assertEqual([c.origin for c in sim.state.caravans.values()], ['B'])
        self.assertEqual(sim.migration._pressure(sim.state.settlements['A']), 25)

    def test_pending_beds_and_blocked_crossing_survive_a_reload(self):
        sim = fixture(self.reg)
        state = sim.state
        for name in "AB":
            state.settlements[name].food_stress = 80
        state.trade_routes["AC"].capacity = 2
        moves = state.migration_cohorts
        moves["workers"] = MigrationCohortState("workers", "B", "C", 2, "employment", 0, DAY, "gathering")
        with patch("worldseed.systems.migration.hash_u64", return_value=0):
            sim.migration.monthly_update(DAY)
            self.assertEqual(len(moves), 1)
            moves.clear()
            state.settlements = dict(reversed(list(state.settlements.items())))
            sim.migration.monthly_update(DAY)
        group, = moves.values()
        self.assertEqual((group.origin, group.count), ("A", 2))
        state.route_infrastructure["roadA"].blocked = True
        loaded = LivingWorldState.from_dict(state.to_dict())
        migration = MigrationSystem(loaded, b'civ-demand-test', HistorySystem(loaded))
        migration.process(group.arrive_minute)
        row = loaded.migration_cohorts[group.uid]
        self.assertEqual((row.status, loaded.settlements["C"].population), ("traveling", 100))
        loaded.route_infrastructure["roadA"].blocked = False
        migration.process(row.arrive_minute)
        self.assertEqual((row.status, loaded.settlements["C"].population), ("arrived", 102))

    def test_disputed_corridor_counted_once_and_delivery_cools_rivalry(self):
        sim = fixture(self.reg)
        state = sim.state
        state.trade_routes['CA'] = TradeRouteState('CA', 'C', 'A', 1, 0, 25,
                                                   physical_route_id='roadA', contested=True)
        state.trade_routes['AC'].contested = True
        self.assertEqual(competition(sim.factions, DAY), {('east','west'): -2})
        state.caravans['trade'] = CaravanState('trade', 'C', 'A', {ORE: 1}, 12, 0, DAY, 'arrived')
        self.assertEqual(competition(sim.factions, DAY), {('east','west'): -1})
        self.assertEqual(competition(sim.factions, 31*DAY), {('east','west'): -2})

    def test_invalid_quantity_falls_back_once_and_report_is_read_only(self):
        sim, reference = fixture(self.reg), fixture(self.reg)
        client = Mock()
        client.simulation.return_value = ((5000, 100, 5000, 20), 1)
        with markets_batches(sim, client) as stats:
            self.assertEqual(exercise(sim), exercise(reference))
        self.assertEqual((stats['errors'], client.simulation.call_count), (1, 1))
        before = sim.state.to_dict()
        lines = trade_outlook(sim.economy, sim.state.settlements['A'])
        self.assertIn('Food stress', lines[1])
        self.assertEqual(before, sim.state.to_dict())

    @unittest.skipUnless(sys.platform == 'win32' and LIBRARY.is_file(), 'optional Blood worker')
    def test_charter_round_trip_shares_cargo_with_workshops(self):
        from tests.test_dev80_freight import FreightTests
        def run():
            f = FreightTests()
            f.registry = self.reg
            f.setUp()
            return f
        py, native = run(), run()

        def both_legs(f):
            f.e.start_caravans(120)
            f.e.process_caravans(f.traveling()[0].arrive_minute)
            f.e.process_caravans(f.traveling()[0].arrive_minute)
            return f.state.to_dict()

        with terrain_worker(require_full=True) as client, markets_batches(native.sim, client, True) as stats:
            self.assertEqual(both_legs(native), both_legs(py))
        self.assertEqual(stats["verified"], 2)
        self.assertGreaterEqual(stats["manifest"], 3)
        self.assertFalse(stats["fallback"])

    def test_manifest_emergency_first_then_partially_funded_slots(self):
        choices = [(10, 10, 5, 1, 10, 38), (4, 7, 6, 4, 10, 38), (12, 12, 2, 1, 10, 38)]
        self.assertEqual(calculate(MANIFEST, choices), (2, 4, 2))

    @unittest.skipUnless(sys.platform == 'win32' and LIBRARY.is_file(), 'optional Blood worker')
    def test_settlement_and_road_replay(self):
        sim, reference = fixture(self.reg), fixture(self.reg)
        with terrain_worker(require_full=True) as client, markets_batches(sim, client, True) as stats, \
                society_batches(sim, client, True) as social:
            self.assertEqual(exercise(sim), exercise(reference))
        self.assertEqual((stats['errors'], stats['fallback']), (0, 0))
        self.assertEqual(stats['verified'], stats['batches'])
        self.assertTrue(all(stats[key] for key in ('bids', 'hardship', 'competition')))
        self.assertGreater(social['migration'], 0)
        group, = sim.state.migration_cohorts.values()
        self.assertEqual(group.count, 4)
