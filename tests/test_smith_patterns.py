"""Catalog, pattern payment, final rolls and old work-order compatibility."""
from collections import Counter
from copy import deepcopy
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.config import DATA_DIR
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import SmithCommand, SpendTalentCommand
from worldseed.systems import (arrows, crafting_variants, gear_traits, progression, smith_finish, smith_heat,
                               smith_patterns, smithing, talents, workshop_start)
from worldseed.systems.state import LivingWorldState


class SmithPatterns(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.inv = self.sim.entities.get(1, Inventory)
        self.sim.state.player_crafting_discovery_enabled = True

    def test_illustrated_catalog_complete_unique_observational_and_learnable(self):
        sim = self.sim
        before = deepcopy(sim.state.to_dict()), dict(self.inv.items)
        patterns = smith_patterns.patterns(sim)
        self.assertEqual(before, (sim.state.to_dict(), self.inv.items))
        self.assertEqual(set(row.tab for row in patterns.values()), {"Tools", "Armor", "Weapons", "Parts"})
        self.assertEqual(len(patterns), len({row.iid for row in patterns.values()}))
        self.assertEqual(len(patterns), len({row.icon for row in patterns.values()}))
        self.assertEqual(len(patterns), len({row.name for row in patterns.values()}))
        for row in patterns.values():
            with self.subTest(pattern=row.rid):
                self.assertGreaterEqual(row.units, 1)
                self.assertTrue((DATA_DIR.parent / "assets/sprites/items" / (row.icon + ".png")).is_file())
                self.assertTrue(all(iid in sim.registry.items and n > 0 for iid, n in row.costs.items()))
                if row.rid in sim.registry.recipes:
                    recipe = sim.registry.recipes[row.rid]
                    self.assertTrue(1 <= len(sim.crafting.discovery_signature(recipe)) <= 5)
                    self.assertEqual(recipe.outputs, {row.iid: row.count})
        for recipe in sim.registry.recipes.values():
            item = sim.registry.items[next(iter(recipe.outputs))]
            if gear_traits.supports_metal(item) or crafting_variants.options(recipe, sim.registry):
                self.assertIn(recipe.id, patterns)
        for key in sim.registry.designs:
            self.assertIn(key, patterns)
        self.assertTrue(patterns["core:iron_sword"].locked)
        self.assertTrue(patterns.keys().isdisjoint(smithing.STOCK))

    def test_smith_start_can_make_something_on_each_tab_and_bills_use_real_stock(self):
        sim = self.sim
        self.inv.items.clear()
        workshop_start._train(sim, workshop_start.trade_for(sim.seed, "Blacksmith"))
        patterns = smith_patterns.patterns(sim)
        iron = dict(material="core:iron", item="core:iron_bloom")
        craftable = {p.tab for p in patterns.values() if not smithing.requirements(sim, iron, p)}
        self.assertEqual(craftable, {"Tools", "Weapons", "Armor", "Parts"})
        self.assertEqual(smithing.costs(iron, patterns["core:iron_sword"]), {"core:wood": 1, "core:hide": 1})
        self.assertEqual(smithing.costs(iron, patterns["core:greatsword"])["core:iron_bloom"], 1)
        self.assertEqual(patterns["core:craft_draw_copper_wire"].materials, ("core:copper",))
        self.assertIn("core:bronze", patterns["core:iron_sword"].materials)
        self.assertEqual(patterns["core:steel_pick"].materials, ("core:steel",))
        self.assertTrue(patterns["core:craft_heavy_quarry_pick"].locked)
        sim.crafting.record_recipe("core:craft_heavy_quarry_pick")
        self.assertFalse(smith_patterns.patterns(sim)["core:craft_heavy_quarry_pick"].locked)

    def test_all_outputs_and_discipline_xp(self):
        sim = self.sim
        before = Counter(self.inv.items)
        expected = Counter()
        for row in smith_patterns.patterns(sim).values():
            metal = row.materials[0]
            smith_patterns.finish(sim, row, metal, 80, 75, 90, 0)
            expected[arrows.product(row.iid, metal[5:])] += row.count
        self.assertEqual(Counter(self.inv.items) - before, expected)
        self.assertEqual(expected["core:lockpick"], 4)
        self.assertEqual(expected["core:iron_arrow"], 4)
        self.assertEqual(expected["core:copper_wire"], 30)
        for skill in ("smithing", "toolsmithing", "bladesmithing", "armorsmithing",
                      "metal_fittings", "coppersmithing"):
            self.assertGreater(sim.state.player_skill_checks[skill], 0)
        self.assertEqual(validate_sim_state(sim.state.to_dict()), [])

    def test_grade_purity_damage_and_naming_boundaries(self):
        base = (70, 70, 70, 0, 0, 0, 5, 5, 1)
        self.assertEqual(smith_finish.grade(*base), (70, 14))
        for index, value in enumerate((99, 80, 85, 24, 10, 12, 9, 8, 4)):
            changed = list(base)
            changed[index] = value
            grade, chance = smith_finish.grade(*changed)
            self.assertEqual((grade, chance), smith_finish.grade_reference(*changed))
            if index == 3:
                self.assertEqual((grade, chance), (46, 0))
            elif index < 7:
                self.assertGreater(grade, 70)
            else:
                self.assertGreater(chance, 14)
        self.assertEqual(smith_finish.grade(100, 100, 100, 0, 12, 20, 10, 4, 12), (100, 0))
        self.assertEqual(smith_finish.grade(100, 100, 100, 0, 12, 20, 10, 10, 0), (100, 0))
        self.assertEqual(smith_finish.grade(0, 0, 0, 99, 0, 0, 0, 10, 12), (1, 0))
        self.assertEqual(smith_finish.grade(100, 100, 100, 32, 12, 48, 10, 10, 12), (68, 0))

    def test_only_trained_smiths_name_equipment_and_stats_survive_transfer_and_save(self):
        sim = self.sim
        progression.award(sim, 3000)
        patterns = smith_patterns.patterns(sim)
        for rid, slot, stat in (("core:iron_sword", 7, "damage_percent"),
                                ("core:iron_helmet", 3, "armor_percent")):
            row = patterns[rid]
            node = talents.tree(row.skill)[slot]
            self.assertTrue(node.title.startswith("Named "))
            sim.state.player_skills[row.skill] = 10
            smith_patterns.finish(sim, row, "core:steel", 100, 100, 100, 0)
            plain = sim.artifacts.best_owned(row.iid)
            self.assertEqual(plain.name, plain.components["gear"]["base"])
            self.assertFalse(gear_traits.craft_notice(plain))
            for star in talents.tree(row.skill)[slot // 5 * 5:slot + 1]:
                sim.execute(SpendTalentCommand(1, star.id))
                self.assertTrue(talents.owned(sim.state, star))
            for _ in range(12):
                smith_patterns.finish(sim, row, "core:steel", 100, 100, 100, 0)
            titled = [p for p in sim.state.artifacts.values()
                      if p.base_item == row.iid and p.components["gear"]["named"]]
            self.assertTrue(titled)
            piece = titled[0]
            self.assertIn(piece.name, gear_traits.craft_notice(piece))
            self.assertGreater(sim.artifacts.describe_effects(piece)[stat], 200)
            sim.artifacts.transfer_uid(piece.uid, "chest:1", 11, "deposit")
            sim.artifacts.transfer_uid(piece.uid, "player", 12, "take")
            raw = sim.state.to_dict()
            self.assertEqual(LivingWorldState.from_dict(raw).artifacts[piece.uid], piece)
            raw["artifacts"][piece.uid]["components"]["gear"]["named"] = 1
            self.assertTrue(any("equipment attributes" in e for e in validate_sim_state(raw)))

    def test_modular_metal_uses_anvil_and_remembers_paid_fittings(self):
        sim = self.sim
        sim.crafting.learn("tech:smelting")
        design = "core:modular_sword"
        choices = dict(blade="core:iron_bloom", grip="core:wood", wrapping="core:hide")
        inv = Inventory({"core:iron_bloom": 1, "core:hide": 1, "core:wood": 1, "core:stone": 4})
        ok, why, _ = sim.crafting.craft_design(design, choices, inv, {"core:forge"}, reserve_minutes=1)
        self.assertFalse(ok)
        self.assertIn("anvil", why)
        self.assertEqual(inv.count("core:iron_bloom"), 1)
        self.assertFalse(sim.state.player_unfinished_crafts)
        self.assertTrue(sim.crafting.can_craft_design(design, dict(choices, blade="core:stone"),
                                                      inv, {"core:forge"})[0])
        sim.state.player_crafting_discovery_enabled = False
        self.assertTrue(sim.crafting.can_craft_design(design, choices, inv, {"core:forge"})[0])
        sim.state.player_crafting_discovery_enabled = True
        self.inv.items = {"core:bone": 2, "core:fiber": 2, smithing.TONGS: 1}
        blank = dict(item="core:bronze_ingot", count=1, material="core:bronze", quality=89, purity=90)
        sim.state.smith_work = smithing._blank(blank, "anvil", "test", sim.clock.minute)
        with patch.object(smithing, "station", return_value=smithing.ANVIL):
            self.assertEqual(smithing.operate(sim, SmithCommand(1, "test", "pattern", design))[1], 1)
        self.assertEqual(self.inv.items, {smithing.TONGS: 1})
        raw = sim.state.to_dict()
        self.assertTrue(smithing.valid(raw))
        job = LivingWorldState.from_dict(raw).smith_work
        raw["smith_work"]["fittings"]["grip"] = "core:fiber"
        self.assertFalse(smithing.valid(raw))
        self.inv.add("core:wood", 1)
        self.inv.add("core:hide", 1)
        sim.state.smith_work = job
        job.update(heat=[90] * smith_heat.SECTIONS, shape=[100] * smith_heat.SECTIONS,
                   stage="carry", uid="")
        sim.state.player_held_tool = smithing.TONGS
        with patch.object(smithing, "station", return_value=smithing.TROUGH):
            self.assertEqual(smithing.operate(sim, SmithCommand(1, "test", "finish"))[1], 3)
        piece = sim.artifacts.best_owned("core:crafted_sword")
        self.assertEqual(piece.components["blade"]["material"], "core:bronze")
        self.assertEqual(piece.components["grip"]["input_item"], "core:bone")
        self.assertEqual(piece.components["wrapping"]["input_item"], "core:fiber")
        self.assertEqual(validate_sim_state(sim.state.to_dict()), [])
