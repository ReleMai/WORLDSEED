"""Differential and failure tests for scoped NPC work and market batches."""
from array import array
from dataclasses import replace
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tests import test_crafting_expansion_economy as crafting
from tests import test_dev70_workshops as workshops
from tests import test_seasonal_work as seasonal
from tools.blood_terrain.labor import labor_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems.professions_supply import WorkshopSupply


class _Fixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workshops.LocalLaborTests.setUpClass()

    def fixture(self):
        f = workshops.LocalLaborTests().fixture()
        f.town.stocks = {"core:wood": 1}
        return f


class LaborFallbackTests(_Fixtures):
    def test_market_index_preserves_overlapping_tags_and_retained_catalysts(self):
        registry, cache = seasonal.catalog(), {}
        recipe = seasonal.recipe(input_tags={"wood": 2, "hard": 2})
        recipe.tool_qualities = {}
        market = {"ash": 2, "oak": 2, "unrelated": 900}
        for quantity in range(5):
            npc = SimpleNamespace(inventory={"ash": quantity}, home_id="", workplace_id="")
            raw = WorkshopSupply(registry, npc, [], market)
            indexed = WorkshopSupply(registry, npc, [], market, tagged=cache)
            self.assertEqual(indexed.requirements(None, recipe), raw.requirements(None, recipe))
        self.assertEqual(cache, {"hard": ("ash",), "wood": ("ash", "oak")})

    def test_job_pressure_cannot_reopen_private_work_or_zero_demand(self):
        f = self.fixture()
        proc = f.economy.registry.settlement_processes["core:woodcraft"]
        good = proc.priority_good
        f.economy.targets[good] = 80
        f.town.stocks = {good: 0}
        pressure = {good: 7}
        job = replace(proc, recipe_id="", inputs={"core:stone": 1, "core:wood": 2})
        quote = f.economy._job_demand
        self.assertEqual(quote(f.town, job, pressure), (87, 12, False))
        self.assertEqual(quote(f.town, replace(job, named_only=True), pressure), (87, 0, False))
        self.assertEqual(quote(f.town, replace(job, knowledge="unknown"), pressure), (87, 0, False))
        f.town.stocks[good] = 81
        self.assertEqual(quote(f.town, job, pressure), (-1, 0, False))
        f.town.stocks[good] = 79
        self.assertEqual(quote(f.town, job, pressure), (8, 0, False))

    def test_workshop_quotes_expire_on_error_and_inventory_changes(self):
        f = self.fixture()
        with self.assertRaisesRegex(RuntimeError, "cancelled"):
            with f.professions.labor_quotes(f.town):
                quotes = f.professions._labor_quotes
                supply = quotes.supply(f.npc, [f.home])
                self.assertIs(supply, quotes.supply(f.npc, [f.home]))
                self.assertFalse(supply.owned.get("core:wood"))
                raise RuntimeError("cancelled")
        self.assertIsNone(f.professions._labor_quotes)
        f.home.items["core:wood"] = 3
        with f.professions.labor_quotes(f.town):
            fresh = f.professions._labor_quotes.supply(f.npc, [f.home])
            self.assertEqual(fresh.owned["core:wood"], 3)

    def test_midnight_groups_only_live_adults_and_keeps_town_storage_separate(self):
        f = self.fixture()
        for name, age, alive in (("young", 15, True), ("gone", 30, False), ("peer", 16, True)):
            f.state.npcs[name] = replace(f.npc, uid=name, settlement_id="second", age=age, alive=alive)
        other = replace(f.home, uid="second-store", settlement_id="second")
        f.state.containers[other.uid] = other
        contexts = f.economy._labor_contexts()
        self.assertEqual(contexts[f.town.uid], f.economy._labor_supply_context(f.town))
        workers, stores = contexts["second"]
        self.assertEqual([n.uid for n in workers[f.npc.occupation]], ["peer"])
        self.assertEqual(stores[other.property_id], [other])
        other.items["core:wood"] = 8
        self.assertEqual(stores[other.property_id][0].items["core:wood"], 8)

    def test_bad_native_shortage_plan_is_rejected_before_job_assignment(self):
        f = self.fixture()
        jobs = [f.economy.registry.settlement_processes["core:woodcraft"]]
        before = f.state.to_dict()
        expected = f.economy._labor_demand(f.town, jobs, {})
        client = Mock()
        client.simulation.return_value = (array("i", [5, 6, 1]), 1)
        with labor_batches(f, client) as stats:
            self.assertEqual(f.economy._labor_demand(f.town, jobs, {}), expected)
        self.assertEqual(stats["errors"], 1)
        self.assertEqual(before, f.state.to_dict())

    def test_surplus_deposit_has_stable_item_order_and_excludes_inputs(self):
        f = self.fixture()
        f.npc.inventory = {"core:wood": 1, "core:nuts_and_bolts": 1}
        f.professions.supports_physical_work = Mock(return_value=True)
        f.professions._process_for = Mock(return_value=SimpleNamespace(
            id="core:test", inputs={"core:wood": 1},
            outputs={"core:nuts_and_bolts": 1, "core:iron_bloom": 1, "core:wood": 1}))
        f.professions.OUTPUT_TAGS = {}
        storage = object()
        f.professions._output_storage = Mock(return_value=storage)
        f.professions._deposit_tasks = Mock(return_value=[])
        f.professions.plan_work(f.npc, f.town, 480)
        f.professions._deposit_tasks.assert_called_once_with(
            f.npc, storage, ["core:iron_bloom", "core:nuts_and_bolts"], "core:test")

    def test_ineligible_or_missing_offer_uses_python_without_retrying_worker(self):
        for invalid in (0, 1, 2):
            f, client = self.fixture(), Mock()
            client.simulation.return_value = (array("i", [invalid]), 1)
            f.economy._best_work_offer = Mock(side_effect=AssertionError("retried native decision"))
            rows = [(0, 7, "x", "a"), (1, 0, "y", "b"), (2, -1, "field", "c")]
            with labor_batches(f, client) as stats:
                self.assertEqual(f.economy._best_work_offer(iter(rows)), ("field", "c"))
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(client.simulation.call_count, 1)

    def test_live_station_damage_and_piece_replacement(self):
        f = self.fixture()
        f.physical.revision = 1
        plan = f.physical._skeleton
        site = f.npc.workplace_id
        with labor_batches(f, Mock(), verify=True):
            self.assertTrue(f.economy._station_available(plan, "core:workbench", {site}))
            self.assertFalse(f.economy._station_available(plan, "core:workbench", set()))
            self.assertEqual(f.activities._workplace_pieces(plan, site), tuple(plan.pieces))
            plan.pieces[0].piece_id = "core:forge_piece"
            f.physical.revision += 1
            self.assertFalse(f.economy._station_available(plan, "core:workbench", {site}))
            self.assertEqual(f.professions._station_ids(plan, "core:forge"), {plan.pieces[0].uid})

    def test_worker_failure_before_mutation_and_scope_restoration(self):
        for error in (TimeoutError(), None):
            f, client = self.fixture(), Mock()
            saved = f.economy.update_prices
            client.simulation.side_effect = error
            client.simulation.return_value = (array("i", [-1]), 0)
            with labor_batches(f, client) as stats:
                f.economy.ensure_work_assignments(f.town, 600)
                f.economy.update_prices()
            self.assertEqual(client.simulation.call_count, 1)
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(saved, f.economy.update_prices)
            self.assertEqual(f.npc.assigned_process_id, "core:woodcraft")
            self.assertEqual(f.town.stocks, {"core:wood": 1})
            self.assertFalse(f.npc.inventory)

    def test_large_values_stay_in_python(self):
        f, client = self.fixture(), Mock()
        f.town.stocks["mod:ore"] = 1 << 34
        expected = f.economy._local_price(f.town, "mod:ore", 0)
        with labor_batches(f, client) as stats:
            f.economy.update_prices()
        self.assertEqual(f.town.prices["mod:ore"], expected)
        self.assertEqual(stats["fallback"], 1)
        client.simulation.assert_not_called()

    def test_incorrect_quote_fails_verification_before_publication(self):
        f, client = self.fixture(), Mock()
        before = f.state.to_dict()
        client.simulation.side_effect = lambda name, params, rows, size: (array("i", [777])*size, 1)
        with labor_batches(f, client, verify=True), self.assertRaisesRegex(AssertionError, "markets"):
            f.economy.update_prices()
        self.assertEqual(before, f.state.to_dict())


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class NativeLaborTests(_Fixtures):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.client = cls.enterClassContext(terrain_worker())

    def test_paid_work_rebind_and_prices_match_python(self):
        f, reference = self.fixture(), self.fixture()

        def shift(game):
            game.economy.ensure_work_assignments(game.town, 600)
            game.npc.work_hours_today = 1
            game.economy.ensure_work_assignments(game.town, 615)
            game.economy.update_prices()
            return game.state.to_dict()

        with labor_batches(f, self.client, verify=True) as stats:
            self.assertEqual(shift(f), shift(reference))
        self.assertEqual(stats["batches"], stats["verified"])
        self.assertEqual(stats["errors"] + stats["fallback"], 0)
        for key in ("pools", "checks", "supplies", "bindings", "shares", "markets", "stock", "recipes",
                    "jobs", "demand"):
            self.assertGreater(stats[key], 0, key)
        self.assertEqual(f.npc.work_hours_today, 1)
        self.assertEqual(f.town.stocks, {"core:wood": 1})
        self.assertFalse(f.state.activity_reservations)

    def test_native_demand_covers_entire_catalog_and_changes_with_stock(self):
        f = self.fixture()
        jobs = list(f.economy.registry.settlement_processes.values())
        pressure = {p.priority_good: 17 for p in jobs}
        with labor_batches(f, self.client, verify=True) as stats:
            for units in (0, 1, 6, 30, 250):
                f.town.stocks = {i: units for i in f.economy.registry.items}
                f.economy._labor_demand(f.town, jobs, pressure)
        self.assertEqual(stats["jobs"], 5 * len(jobs))
        self.assertEqual(stats["verified"], 5)
        self.assertEqual(stats["errors"] + stats["fallback"], 0)

    def test_unavailable_materials_do_not_allocate_a_private_job(self):
        for reason in ("wealth", "capacity", "stock"):
            f = self.fixture()
            if reason == "wealth":
                f.npc.wealth = 0
            elif reason == "capacity":
                f.npc.inventory["core:stone"] = 1000
            else:
                f.town.stocks.clear()
            before = dict(f.npc.inventory), dict(f.town.stocks), f.npc.wealth
            with labor_batches(f, self.client, verify=True) as stats:
                f.economy.ensure_work_assignments(f.town, 600)
            self.assertFalse(f.npc.assigned_process_id, reason)
            self.assertGreater(stats["checks"], 0)
            self.assertEqual(before, (f.npc.inventory, f.town.stocks, f.npc.wealth))

    def test_priming_is_observational_and_invalidates_changed_inputs(self):
        for field in ("unchanged", "inventory", "skills", "container", "cash", "quote", "equipment", "stock"):
            with self.subTest(field=field):
                f = self.fixture()
                f.clock = SimpleNamespace(minute=590)
                before = f.state.to_dict()
                with labor_batches(f, self.client, verify=True, residents=[f.npc]) as stats:
                    self.assertEqual(before, f.state.to_dict())
                    self.assertGreater(stats["primed"], 0)
                    if field == "inventory":
                        f.npc.inventory["core:stone"] = 1000
                    elif field == "skills":
                        f.npc.skills["hauling"] = 5
                    elif field == "container":
                        f.home.items["core:wood"] = 1
                    elif field == "cash":
                        f.npc.wealth = 0
                    elif field == "quote":
                        f.town.prices["core:wood"] = 10000
                    elif field == "equipment":
                        f.npc.equipment["hand"] = "core:stone_axe"
                    elif field == "stock":
                        f.town.stocks.clear()
                    f.economy.ensure_work_assignments(f.town, 600)
                self.assertEqual(stats["reused"] > 0, field == "unchanged")
                self.assertEqual(bool(f.npc.assigned_process_id), field not in {"inventory", "cash", "quote", "stock"})

    def test_owned_tools_catalyst_and_salvage_eligibility(self):
        make = crafting.CraftingExpansionEconomyTests().fixture
        for salvage in (False, True):
            if salvage:
                f = make(inputs={"core:metal_scraps": 2})
                f.npc.inventory = {"core:bent_door_hinge": 1}
            else:
                f = make(tools={"chop": 1}, catalysts={"core:stone": 1})
                f.storage.items = {"core:wood": 1, "core:stone": 1, "core:stone_axe": 1}
            f.economy.attach_physical_labor_authority(f.professions)
            f.registry.settlement_processes = {f.proc.id: f.proc}
            f.npc.work_assignment_day = -1
            f.town.population = 200
            before = dict(f.storage.items), dict(f.npc.inventory)
            with labor_batches(f, self.client, verify=True) as stats:
                f.economy.ensure_work_assignments(f.town, 600)
            self.assertGreater(stats["checks"], 0)
            self.assertEqual(f.npc.assigned_process_id, f.proc.id)
            self.assertEqual(before, (f.storage.items, f.npc.inventory))

    def test_order_ties_and_priority_crops_consume_offers_once(self):
        f = self.fixture()
        with labor_batches(f, self.client, verify=True) as stats:
            rows = [(1, 10, "a", "a"), (2, -4, "c", "b"), (2, -4, "b", "b"), (2, -4, "b", "a")]
            self.assertEqual(f.economy._best_work_offer(iter(rows)), ("b", "a"))
            self.assertIsNone(f.economy._best_work_offer(iter([(0, 1, "a", "b"), (1, 0, "a", "b")])))
        self.assertEqual(stats["offers"], 2)

    def test_day_job_and_existing_shift_survive_new_arrival(self):
        f = self.fixture()
        with labor_batches(f, self.client, verify=True) as stats:
            f.economy.ensure_work_assignments(f.town, 600)
            f.npc.work_hours_today = 2
            other = replace(f.npc, uid="npc:aaa", employment={"reserved_day": 0},
                            assigned_process_id="", work_assignment_day=-1)
            f.state.npcs[other.uid] = other
            f.economy.ensure_work_assignments(f.town, 610)
        self.assertEqual(stats["bindings"], 2)
        self.assertEqual(f.npc.assigned_process_id, "core:woodcraft")
        self.assertEqual(f.npc.work_hours_today, 2)
        self.assertFalse(other.assigned_process_id)

    def test_occupation_shocks_and_restricted_crews(self):
        f = self.fixture()
        f.state.factions[f.town.faction_id] = SimpleNamespace(at_war=True)
        f.town.quarantine_level = 90
        f.town.food_stress = 51
        e = f.economy
        e._supplied_labor_workers = {"a": {"bob", "ana"}, "b": {"ana", "cam"}}
        scores = [(5, SimpleNamespace(id="a", workers=2)), (4, SimpleNamespace(id="b", workers=1))]
        preferred = {"ana": "a"}
        with labor_batches(f, self.client, verify=True) as stats:
            for population in (0, 1, 37, 104, 2000):
                f.town.population = population
                e._occupation_pool(f.town, 96)
            for workers in range(1, 12):
                crews = e._labor_shares(scores, workers, "a", "ana", preferred)
                if len(crews) == 2:
                    self.assertFalse(crews[0][2] & crews[1][2])
                    self.assertNotIn("ana", crews[1][2])
                self.assertLessEqual(sum(row[1] for row in crews), workers)
        self.assertEqual(stats["shares"], 11)
        self.assertEqual(stats["pools"], 5)

    def test_storage_station_and_logging_ties(self):
        f = self.fixture()
        stores = [replace(f.home, uid=uid) for uid in ("b", "a")]
        stations = [SimpleNamespace(use_x=2, use_y=3, work_bonus=3, target_uid=uid)
                    for uid in ("b", "a")]
        trees = [(0, 2, -10**11, x, tag) for x, tag in ((3, "b"), (1, "a"), (1, "c"))]
        with labor_batches(f, self.client, verify=True) as stats:
            self.assertIs(f.access._storage_order(stores, ("core:wood",))[0], stores[1])
            self.assertIs(f.professions._station_order(f.npc, stations)[0], stations[1])
            self.assertIs(f.professions._best_tree(trees), trees[1])
        self.assertEqual(stats["verified"], 3)
