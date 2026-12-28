"""Founding, public life and conservation in plan version 13."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from tools.audit_settlement_layouts import synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems import civic_leagues as civic
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.illumination import outdoor_light
from worldseed.systems.npc_schedule import daily_schedule
from worldseed.systems.state import LivingWorldState
from worldseed.systems.town_arrivals import watch_target
from worldseed.ui.town_accounts import town_accounts


class Provinces(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        # Put two villages on opposite sides of a language boundary. An
        # uninhabited site with a higher score must not become their seat.
        world, base, _ = synthetic_fixture(self.registry, "mining", 80, version=13)
        self.sites = {(x, y): replace(base, region_x=x, region_y=y, uid=f"region:{x}:{y}",
                      settlement_present=y == 0, settlement_anchor=(x*512+256, y*512+256),
                      settlement_score=60+8*x+12*y, carrying_capacity=68, route_value=55)
                      for x in (2, 3) for y in (0, 1)}
        self.planner = SimpleNamespace(version=13, world=world,
                        plan=lambda x, y, persist: self.sites[x,y])
        self.gen = ProceduralSocietyGenerator(b"districts", self.registry, self.planner)

    def test_seat_independent_of_approach_or_local_language(self):
        rural = self.gen.settlement_for_cell(2, 0)
        city = self.gen.settlement_for_cell(3, 0)
        self.assertEqual(city[-1], rural[-1])
        self.assertEqual("3,0", city[-1].seat_region)
        self.assertNotEqual(city[2].uid, rural[2].uid)
        self.assertEqual(city, self.gen.settlement_for_cell(3, 0))
        self.assertEqual(rural, self.gen.settlement_for_cell(2, 0))
        self.assertGreaterEqual(city[0].population, 300)
        self.assertLess(rural[0].population, 180)
        self.assertGreater(city[0].wealth, rural[0].wealth)
        self.assertIn("tech:steelmaking", city[0].knowledge)
        self.assertIn("mining", rural[0].resource_specializations)
        self.assertGreater(rural[0].stocks["core:iron_ore"], city[0].stocks["core:iron_ore"])
        for row in (city, rural):
            self.assertFalse(set(row[0].stocks) - self.registry.items.keys())
        self.sites[2,0] = replace(self.sites[2,0], settlement_present=False)
        self.assertFalse(self.gen.settlement_for_cell(3, 0)[0].is_capital)

    def test_aggregate_promotion_preserves_all_money_and_goods(self):
        town, _, _, _, _ = self.gen.settlement_for_cell(3, 0)
        state = LivingWorldState()
        state.settlements[town.uid] = town
        self.gen.prepare_hinterland(state, town)
        self.assertEqual(2, len(state.settlements))
        self.assertFalse(state.npcs)
        peer = state.settlements["settlement:2:0"]
        before = state.to_dict()
        self.gen.prepare_hinterland(state, town)
        self.assertEqual(before, state.to_dict())
        stock, wealth = dict(peer.stocks), peer.wealth
        people = self.gen.promote_residents(state, peer)
        self.assertEqual(wealth, peer.wealth + sum(n.wealth for n in people))
        self.assertEqual(stock, peer.stocks)

    def test_imports_can_be_smithed_and_used_for_extraction(self):
        from worldseed.systems.economy import EconomySystem
        from worldseed.systems.history import HistorySystem
        state = LivingWorldState()
        town = self.gen.settlement_for_cell(3, 0)[0]
        state.settlements[town.uid] = town
        economy = EconomySystem(state, self.registry, self.gen.seed, HistorySystem(state))
        town.stocks = {"core:iron_ore": 2, "core:coal": 1, "core:wood": 2, "core:fiber": 1}

        def run(process):
            proc = self.registry.settlement_processes["core:"+process]
            return economy._run_process(town, proc, proc.workers)

        self.assertEqual(1, run("iron_smelt"))
        self.assertEqual(0, town.stocks["core:iron_ore"])
        self.assertEqual(1, town.stocks["core:iron_bloom"])
        self.assertEqual(1, run("npc_tagged_iron_pick"))
        self.assertEqual(0, town.stocks["core:iron_bloom"])
        self.assertEqual(1, town.stocks["core:iron_pick"])
        self.assertEqual(0, run("npc_tagged_iron_pick"))
        ore = self.registry.settlement_processes["core:iron_mining"]
        self.assertEqual(130, economy._production_bonus(town, ore))

    def test_guards_fill_all_shifts_and_rotate(self):
        town, locals_, *_ = self.gen.settlement_for_cell(3, 0)
        reserve = self.gen.representatives_for_settlement(town, 60)
        for n in reserve:
            n.occupation = "unemployed"
        civic.staff_watch(town, locals_, reserve, self.gen.seed)
        guards = [n for n in locals_ + reserve if n.occupation == "guard"]
        self.assertGreaterEqual(len(guards), 13)
        self.assertEqual({0, 480, 960}, {b.start_minute for n in guards
            for b in daily_schedule(n, self.gen.seed) if b.activity == "guard"})
        posts = SimpleNamespace(watch_posts={town.uid: (WorldPos(0,0), WorldPos(9,9))})
        self.assertTrue(any(watch_target(posts,n,town,self.gen.seed,0) !=
                            watch_target(posts,n,town,self.gen.seed,90) for n in guards))

    def test_council_responds_to_food_stress_without_creating_workers(self):
        city = self.gen.settlement_for_cell(3, 0)[0]
        state = LivingWorldState()
        state.settlements[city.uid] = city
        city.food_stress = 100
        civic.council_session(state, city)
        self.assertEqual(100, sum(city.council.values()))
        self.assertGreater(city.council["commons"], city.council["craft"])
        pool = {"general": 200, "miner": 10}
        civic.allocate_civic_labor(city, pool)
        self.assertEqual(210, sum(pool.values()))
        self.assertGreater(pool["general"], 0)
        self.assertGreater(pool["guard"], 0)
        self.assertGreater(pool["farmer"], pool["smith"])
        state.discovered_settlements.append(city.uid)
        self.assertEqual([], town_accounts(state, city))
        state.visited_settlements.append(city.uid)
        saved = state.to_dict()
        self.assertIn("Granary Circle", "\n".join(town_accounts(state, city)))
        self.assertEqual(saved, state.to_dict())
        self.assertEqual(city, LivingWorldState.from_dict(saved).settlements[city.uid])

    def test_legacy_town_and_tool_wear(self):
        self.planner.version = 12
        legacy = self.gen.settlement_for_cell(3, 0)[0]
        self.assertFalse(legacy.founding_population)
        self.assertFalse(legacy.is_capital)
        self.planner.version = 13
        town = self.gen.settlement_for_cell(2, 0)[0]
        town.labor_pool = {"miner": 6}
        proc = SimpleNamespace(occupation="miner", inputs={}, recipe_id="")
        view = SimpleNamespace(stocks={"core:steel_pick": 1})
        self.assertEqual(0, civic.equipment_bonus(view, proc))
        civic.use_tools(view, 12, self.gen.seed, {})
        self.assertEqual({"core:steel_pick": 1}, view.stocks)
        town.stocks = {"core:steel_pick": 1, "core:iron_pick": 1}
        self.assertGreater(civic.equipment_bonus(town, proc), 0)
        for day in range(1, 31):
            civic.use_tools(town, day, self.gen.seed, {})
        self.assertEqual(0, sum(town.stocks.values()))
        self.assertEqual(0, civic.equipment_bonus(town, proc))

    def test_street_lamp_follows_the_clock_and_obstruction(self):
        p = WorldPos(20, 22, 0)
        lamp = SimpleNamespace(fixture_piece_id="core:street_lantern")
        physical = SimpleNamespace(cell_at=lambda q: lamp if q == p else None)
        def light(minute, visible=True):
            return outdoor_light(None, minute, p, physicalization=physical,
                            ambient_light=200, clear_line=lambda a,b: visible)
        self.assertEqual(light(720), light(1080, False))
        self.assertGreater(light(1080), light(720))
        self.assertEqual(light(360), light(720))
