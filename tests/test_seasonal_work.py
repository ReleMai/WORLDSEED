"""Reference behavior before settlement demand and collision pruning."""
import sys
from types import SimpleNamespace as Record
import unittest
from unittest.mock import Mock

from tools.blood_terrain.labor import _Labor
from tools.blood_terrain.labor_stock import stock_orders
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.clock import SEASONS
from worldseed.systems.crafting_ingredients import allocate_tag_inputs, resolve_recipe_inputs
from worldseed.systems.resources import ResourceSystem, structural_ceiling
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.systems.town_arrivals import settle_in
from worldseed.systems.ai import NPCSystem
from worldseed.systems.npc_schedule import schedule_at


def recipe(**fields):
    options = dict(catalysts={"ash": 1}, inputs={"ash": 1}, input_tags={"wood": 4},
                   input_units={"ash": 2}, material_quality=False)
    return Record(**(options | fields))


def catalog():
    ash = Record(tags=("wood", "hard"), base_value=2, crafting_quality=1)
    oak = Record(tags=("wood",), base_value=4, crafting_quality=2)
    return Record(items={"ash": ash, "oak": oak})


class SeasonalWorkTests(unittest.TestCase):
    def test_frame_deadline_boundary_and_consecutive_late_frames(self):
        from tools.bench_blood_frames import BUDGET, deadline_stats
        self.assertEqual(deadline_stats([17, BUDGET, 19, 17, 2, 29, 25, 17]),
                         dict(missed=6, longest_missed_streak=3))
        self.assertEqual(deadline_stats([BUDGET, 4]), dict(missed=0, longest_missed_streak=0))

    def test_first_home_departures_are_stable_bounded_and_interruptible(self):
        town = Record(food_stress=0)
        seed = b"departure"
        minute = 480
        def entries(indexes):
            state = LivingWorldState()
            for i in indexes:
                npc = NPCState(str(i), "Resident", 30, "guard" if i<30 else "farmer",
                               [], 1, 1, 0, "town", "faction")
                state.npcs[npc.uid] = npc
                settle_in(npc, seed, minute, 88)
                block = schedule_at(npc, seed, minute)
                if block.activity == "guard":
                    self.assertFalse(npc.tasks)
                if npc.tasks:
                    deadline = npc.tasks[0]["complete_minute"]
                    self.assertLess(deadline, block.end_minute)
                    self.assertTrue(minute < deadline <= minute+9)
            return state
        saved = entries(range(88))
        self.assertEqual(saved.npcs, entries(reversed(range(88))).npcs)
        loaded = LivingWorldState.from_dict(saved.to_dict())
        self.assertEqual([n.tasks for n in saved.npcs.values()],
                         [loaded.npcs[n.uid].tasks for n in saved.npcs.values()])
        deadlines = {n.tasks[0]["complete_minute"] for n in loaded.npcs.values() if n.tasks}
        self.assertGreater(len(deadlines), 5)
        system = NPCSystem(loaded, seed, None)
        for n in loaded.npcs.values():
            if n.tasks:
                n.hunger=90
                system.refresh_schedule(n, town, minute+1)
                self.assertFalse(n.tasks)
            n.outfitted = True
            settle_in(n, seed, minute, 88)
            self.assertFalse(n.tasks)

    def test_reserve_exact_and_catalyst_before_single_tag(self):
        definitions = catalog()
        for count in range(6):
            stocks = {"ash": count, "oak": 3, "unrelated": 25}
            units = min(4, max(0, count-2)*2)
            expected = {k: n for k, n in (("ash", units), ("oak", min(3, 4-units))) if n}
            self.assertEqual(allocate_tag_inputs(recipe(), Record(items=stocks), definitions),
                             {"wood": expected})
        self.assertEqual(resolve_recipe_inputs(recipe(material_quality=True), {"ash": 5, "oak": 3},
                                               definitions), {"ash": 2, "oak": 3})
        # A flexible sink must still yield the ash to the narrower demand.
        two = recipe(input_tags={"wood": 2, "hard": 2})
        self.assertEqual(resolve_recipe_inputs(two, {"ash": 3, "oak": 2}, definitions),
                         {"ash": 2, "oak": 2})

    def test_stand_limit_matches_uncapped_selection_at_season_edges(self):
        fields = Record(moisture=65535, temperature=29000, fertility=65535)
        sample = Mock(return_value=fields)
        system = ResourceSystem(LivingWorldState(), ContentRegistry.load(DATA_DIR),
                                b"season", Record(generator=Record(sample_fields=sample)), version=5)
        for season in SEASONS:
            for tid in system.by_terrain:
                upper = structural_ceiling(tid)
                self.assertGreaterEqual(upper, system._structural_budget(tid, fields))
                for roll in (0, max(0, upper-1), upper, 999):
                    system._structural_gate = lambda *_: roll
                    rows, climate = system._eligible_rows(2, -7, tid, season)
                    choices = tuple(f for f in rows if system._is_structural(f))
                    expected = (system._weighted_pick(choices, 2, -7, "struct")
                                if choices and roll < system._structural_budget(tid, climate) else None)
                    sample.reset_mock()
                    self.assertEqual(system._structural_candidate_uncached(2, -7, tid, season), expected)
                    if roll >= upper:
                        sample.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL")
    def test_native_orders_recheck_every_stock_level_without_spending(self):
        registry = catalog()
        registry.recipes = {"plain": recipe(input_tags={}), "tag": recipe(),
                            "overlap": recipe(input_tags={"hard": 2, "wood": 2})}
        registry.settlement_processes = {
            key: Record(id=key, recipe_id=key, named_only=False, knowledge="", priority_good="desk")
            for key in registry.recipes}
        economy = Record(registry=registry, targets={})

        def missing(town, process):
            return resolve_recipe_inputs(registry.recipes[process.recipe_id], town.stocks, registry) is None

        with terrain_worker() as client:
            api = _Labor(client, True)
            for count in range(6):
                for oak in range(6):
                    stocks = {"ash": count, "oak": oak}
                    town = Record(stocks=stocks.copy())
                    result = stock_orders(economy, town, api, missing)
                    self.assertEqual(town.stocks, stocks)
                    self.assertEqual(set(result), set(registry.recipes))
                    for process, absent in result.values():
                        self.assertEqual(absent, missing(town, process))
            self.assertEqual(api.stats["recipes"], 72)
            self.assertEqual(api.stats["verified"], 36)
            self.assertEqual(api.stats["fallback"], 0)
