"""The same yard stack, stock and burn survive changes of shift and detail."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests import test_phase4_professions as fixtures
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import charcoal, coal_man, meal_quality, ore_quality, settlement_roles
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.npc_equipment import outfit
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.npc_schedule import daily_schedule
from worldseed.systems.state import LivingWorldState, pos_key

WOOD, FUEL, SPADE = charcoal.WOOD, charcoal.FUEL, charcoal.SPADE
SMELT = "core:iron_smelt_charcoal"


class CoalMan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        (self.state, self.town, self.npc, self.world, self.physical, self.activities, self.goods,
         self.resources, self.jobs, self.store) = fixtures.Phase4ProfessionTests.make(
            self, "coal_man", coal_man.PROCESS, piece_id="core:coal_bin_piece")
        self.site = SimpleNamespace(uid=self.npc.workplace_id, function="smithy", destroyed=False)
        self.plan = self.physical.skeleton_for(self.town.uid)
        self.plan.structures = [self.site]
        self.plan.pieces.append(fixtures.fixture_piece("piece:forge", "core:forge_piece", self.site.uid, 4, 1))
        self.town.knowledge.append("tech:smelting")
        self.economy = EconomySystem(self.state, self.registry, b"coals", SimpleNamespace(record=lambda *a, **kw: None))
        self.economy.attach_physical_labor_authority(self.jobs)
        self.proc = self.registry.settlement_processes[coal_man.PROCESS]
        self.uid, = coal_man.yard_ids(self.economy, self.town)

    def activity(self, actor, tasks, minute):
        task = next(t for t in tasks if t.get("on_complete", "").startswith("profession_"))
        row = self.state.activity_reservations[task["reservation_uid"]]
        actor.x, actor.y, actor.z = row.use_x, row.use_y, row.use_z
        self.assertEqual(self.activities.progress(row.uid, actor.uid, minute), "active")
        end = minute + row.duration_minutes
        self.assertEqual(self.activities.progress(row.uid, actor.uid, end), "completed")
        self.assertTrue(self.jobs.complete_activity(actor, self.town, task, end))
        self.assertFalse(self.jobs.complete_activity(actor, self.town, deepcopy(task), end))
        return end

    def test_staff_real_smithy_shift_and_replace_aggregate_labor(self):
        smith = deepcopy(self.npc)
        smith.uid, smith.occupation = "npc:smith", "smith"
        self.npc.occupation = "unemployed"
        settlement_roles.staff_new_settlement(self.town, self.plan, [self.npc, smith], self.registry)
        self.assertEqual(self.npc.occupation, "coal_man")
        self.assertEqual(outfit(self.npc)["hand"], (SPADE,))
        shifts = [row for row in daily_schedule(self.npc, b"coals") if row.activity == "work"]
        self.assertEqual(len(shifts), 2)
        self.town.stocks.update({WOOD: 4, SPADE: 1})
        rows = self.economy._reserve_labor(self.town, 0)
        self.assertIn((self.proc, 1), rows)
        self.assertEqual(self.npc.assigned_process_id, self.proc.id)
        self.assertEqual(self.economy._run_process(self.town, self.proc, 1, 0, 0), 0)
        self.assertFalse(self.state.charcoal_stacks)
        self.assertEqual(self.town.stocks[WOOD], 4)

    def test_paid_wood_burn_wait_shovel_and_supply_a_smith(self):
        jobs, n, town = self.jobs, self.npc, self.town
        jobs.storage_access = NPCStorageAccess(self.state, self.world, self.physical, None, self.goods)
        jobs.commerce = NPCCommerceSystem(self.state, self.registry, self.economy, self.goods,
                                          self.physical, jobs.storage_access)
        town.stocks[WOOD] = charcoal.WOOD_COST
        meal_quality.mark(self.state, town.uid, WOOD, 4, 85)
        n.wealth = 200
        tasks = jobs.plan_work(n, town, 10)
        self.assertEqual(town.stocks[WOOD], 4)
        self.assertTrue(jobs.commerce.execute(n, town, tasks[1], 11))
        self.assertLess(n.wealth, 200)
        self.assertEqual(town.stocks.get(WOOD, 0), 0)
        self.assertEqual(n.inventory[WOOD], 4)
        end = self.activity(n, tasks, 12)
        self.assertNotIn(WOOD, n.inventory)
        self.assertEqual(self.state.charcoal_stacks[self.uid]["wood_grade"], 85)
        self.assertNotIn(FUEL, n.inventory)
        self.assertFalse(jobs.plan_work(n, town, end + charcoal.BURN_MINUTES - 1))
        ready = end + charcoal.BURN_MINUTES
        self.assertFalse(jobs.plan_work(n, town, ready))  # No shovel for sale.
        n.inventory[SPADE] = 1
        tasks = jobs.plan_work(n, town, ready)
        self.assertEqual(tasks[-1]["action"], "profession_deposit")
        end = self.activity(n, tasks, ready)
        self.assertEqual(n.inventory[FUEL], charcoal.YIELD)
        self.assertNotIn(self.uid, self.state.charcoal_stacks)
        self.assertEqual(meal_quality.next_grade(self.state, n.uid, FUEL),
                         charcoal.quality(85, 4, n.skills["charcoal_burning"]))
        n.x, n.y = self.store.x, self.store.y
        self.assertTrue(jobs.deposit(n, town, tasks[-1], end + 5))
        self.assertEqual(self.store.items[FUEL], 3)
        self.assertFalse(town.stocks.get(FUEL))
        # A smith at the same yard carries the fuel to the bloomery.
        smith = deepcopy(n)
        smith.uid, smith.occupation, smith.assigned_process_id = "npc:smith", "smith", SMELT
        smith.tasks, smith.inventory = [], {"core:iron_ore": 2}
        self.state.npcs[smith.uid] = smith
        jobs.commerce = jobs.storage_access = None
        steps = jobs.plan_work(smith, town, end + 10)
        take = next(t for t in steps if t.get("action") == "profession_withdraw")
        self.assertTrue(jobs.withdraw(smith, town, take, end + 11))
        self.activity(smith, steps, end + 12)
        self.assertEqual(smith.inventory, {"core:iron_bloom": 1})
        self.assertTrue(any(batch.owner == smith.uid for batch in self.state.metal_batches.values()))
        self.assertEqual(self.store.items[FUEL], 2)
        self.assertGreater(n.skill_xp["charcoal_burning"], 0)

    def test_no_money_gathers_wood_from_the_actual_tree(self):
        tasks = self.jobs.plan_work(self.npc, self.town, 20)
        self.assertTrue(any(t.get("action") == "fell_tree" for t in tasks))
        self.activity(self.npc, tasks, 20)
        pos = self.resources.tree
        self.assertIn(pos_key(pos.x, pos.y, pos.z), self.state.resource_depletion)
        self.assertGreater(self.npc.inventory[WOOD], 0)
        self.assertFalse(self.state.charcoal_stacks)

    def test_tool_grade_belongs_to_worker_and_distant_yard_hands_off(self):
        stocks = self.town.stocks
        stocks.update({WOOD: 4, SPADE: 1})
        self.physical._skeleton = None
        self.physical.skeleton_planner = SimpleNamespace(read_prepared=lambda uid: self.plan)
        self.economy._run_process(self.town, self.proc, 1, 0, 10)
        self.assertIn(self.uid, self.state.charcoal_stacks)
        self.physical._skeleton = self.plan
        n = self.npc
        n.inventory[SPADE] = 1
        art = ArtifactSystem(self.state, self.registry, b"spades")
        for owner, q in (("player", 1), (n.uid, 100)):
            art.create(SPADE, "smith", 21, owner=owner, quality_hint=q, material_override="core:steel",
                       components_override={"crafting": {"quality_version": 1}}, origin="craft")
        self.activity(n, self.jobs.plan_work(n, self.town, 370), 371)
        plain = charcoal.quality(50, 4, n.skills["charcoal_burning"])
        self.assertGreater(meal_quality.next_grade(self.state, n.uid, FUEL), plain)
        self.assertNotIn(self.uid, self.state.charcoal_stacks)
        self.assertEqual(self.economy._run_process(self.town, self.proc, 1, 0, 390), 0)

    def test_graded_fuel_changes_actual_smelt_and_only_the_marked_charge(self):
        for fuel, rid in (("core:coal", "core:iron_smelt"), (FUEL, SMELT)):
            values = []
            for q in (10, 90):
                state, town = self.state, self.town
                state.metal_batches.clear()
                town.stocks.update({"core:iron_ore": 4, fuel: 2})
                meal_quality.mark(state, town.uid, fuel, 1, q)
                proc = self.registry.settlement_processes[rid]
                self.assertEqual(ore_quality.workshop_grade(state, town.uid, proc.inputs), 50 + q//10 - 5)
                self.assertEqual(self.economy._run_process(town, proc, 4, 0, 55), 2)
                batch, = state.metal_batches.values()
                values.append(batch.quality)
                self.assertIsNone(meal_quality.next_grade(state, town.uid, fuel))
            self.assertGreater(values[1], values[0])

    def test_one_aggregate_charge_per_yard_waits_for_shovel_and_spends_fuel(self):
        stocks = self.town.stocks
        stocks.update({WOOD: 4, SPADE: 1, "core:iron_ore": 2})
        meal_quality.mark(self.state, self.town.uid, WOOD, 2, 90)
        def work(minute):
            return self.economy._run_process(self.town, self.proc, 20, minute // 1440, minute)
        self.assertEqual(work(10), 0)
        self.assertEqual(stocks.get(WOOD, 0), 0)
        self.assertNotIn(FUEL, stocks)
        self.assertEqual(self.state.charcoal_stacks[self.uid]["wood_grade"], 70)
        raw = self.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).charcoal_stacks, self.state.charcoal_stacks)
        self.assertEqual(work(369), 0)
        stocks.pop(SPADE)
        self.assertEqual(work(370), 0)
        stocks[SPADE] = 1
        self.site.destroyed = True
        self.assertEqual(work(371), 0)
        self.site.destroyed = False
        self.assertEqual(work(372), 1)
        self.assertEqual(work(373), 0)
        self.assertEqual(stocks[FUEL], 3)
        self.assertFalse(self.state.charcoal_stacks)
        smelt = self.registry.settlement_processes[SMELT]
        self.assertEqual(self.economy._run_process(self.town, smelt, 2, 0, 380), 1)
        self.assertEqual(stocks["core:iron_bloom"], 1)
        self.assertEqual(stocks[FUEL], 2)
        self.assertEqual(sum(q for _, q in meal_quality.portions(self.state, self.town.uid, FUEL, 10)), 2)
