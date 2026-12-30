"""Talent selection must change real exchanges and never mutate previews."""
from copy import deepcopy
from unittest import TestCase

from tests.test_dev85_party import training_ground
from worldseed.core.coords import WorldPos
from worldseed.core.rng import derive_seed, hash_u64, PCG32
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import AttackCommand, DodgeCommand, RangedAttackCommand, TacticalCommand
from worldseed.systems import combat_perks, encounter, fighting, talents
from worldseed.systems.state import CreatureState, pos_key
from worldseed.ui.combat_range import melee_overlay


class CombatPaths(TestCase):
    def setUp(self):
        self.sim, self.guard, _, _ = training_ground(self)
        self.state = self.sim.state
        self.inv = self.sim.entities.get(1, Inventory)
        self.vit = self.sim.entities.get(1, Vitals)

    def test_trees_and_weapon_unlocks(self):
        combat = {k for k, s in talents.SKILLS.items() if s.group == "Combat"}
        charging = CreatureState("wild", "core:brown_bear", 10, 9, 0, 200, behavior="charge")
        self.assertEqual(set(combat_perks.TREES), combat)
        for skill in combat:
            self.assertEqual(len(talents.slots(skill)), 20)
            self.assertEqual(len(talents.tree(skill)), 240)
            self.assertTrue(talents.valid(skill, (1 << 240) - 1))
        for key, item in (
            ("unarmed", ""), ("swords", "crafted_sword"), ("axes", "stone_axe"),
            ("staves", "horn_shod_staff"), ("spears", "wooden_spear"),
            ("clubs", "club"), ("war_picks", "iron_pick"), ("knives", "stone_knife"),
            ("archery", "short_bow"), ("slings", "sling"), ("throwing", "antler_throwing_dart"),
        ):
            with self.subTest(skill=key):
                weapon = self.sim.registry.items.get("core:" + item)
                self.state.player_talent_tree.clear()
                plain = fighting.moves(self.sim, weapon)
                self.state.player_talent_tree[key] = 1 | (1 << 5)
                new = fighting.moves(self.sim, weapon)[len(plain):]
                self.assertEqual([move.name for move in new], [talents.tree(key)[i].title for i in (0, 5)])
                self.assertTrue(set(new).isdisjoint(fighting.moves(self.sim, weapon, self.guard)))
                for move in new:
                    quote = fighting.forecast(self.sim, charging, weapon, move, "torso", "Normal")
                    self.assertTrue(quote.effects, move.name)

    def test_sword_stance_and_rank_change_forecast_without_side_effects(self):
        weapon = self.sim.registry.items["core:iron_sword"]
        move = fighting.moves(self.sim, weapon)[0]
        def quote(style):
            return fighting.forecast(self.sim, self.guard, weapon, move, "head", style)
        baseline = quote("Precise")
        self.state.player_talent_tree["precision"] = 1
        rank_one = quote("Precise")
        self.assertEqual(rank_one.hit, baseline.hit + 1)
        self.state.player_talent_tree["precision"] = talents.TRACK
        before = deepcopy(self.state.to_dict())
        self.assertEqual(quote("Precise").hit, baseline.hit + 12)
        self.assertFalse(quote("Aggressive").effects)
        self.assertEqual(self.state.to_dict(), before)

    def test_locked_move_rejected_then_actual_wrist_lock_disarms(self):
        sim = self.sim
        command = TacticalCommand(1, self.guard.uid, move="Wrist lock")
        self.assertIn("valid move", encounter._strike(sim, command, self.guard))
        self.assertEqual(self.vit.stamina, 100)
        self.state.player_talent_tree["unarmed"] = talents.TRACK | 2
        sim.turn = next(i for i in range(1000) if hash_u64(
            sim.seed, "combat.disarm.v1", i, self.guard.uid) % 100 < 70
            and PCG32(derive_seed(sim.seed, "tactical-strike", i, self.guard.uid,
                                  "", "Wrist lock", "chest", "Normal")).randbelow(100) < 10)
        sim.execute(command)
        self.assertNotIn("hand", self.guard.equipment)
        self.assertEqual(self.guard.inventory["core:iron_sword"], 1)
        self.assertGreaterEqual(self.guard.rest, 2)
        self.assertTrue(self.guard.alive)
        self.assertEqual(self.guard.blood, 100)
        self.assertLess(self.vit.stamina, 100)

    def test_shot_requires_ammo_and_staggers_wildlife(self):
        sim = self.sim
        beast = CreatureState("wild", "core:brown_bear", 12, 9, 0, 200, behavior="charge", charge_momentum=3)
        self.state.creatures[beast.uid] = beast
        self.inv.add("core:short_bow", 1)
        self.state.player_readied_weapon = "core:short_bow"
        self.state.player_talent_tree["archery"] = 0b111 << 5
        command = TacticalCommand(1, beast.uid, weapon_id="core:short_bow", move="Pinning shot", part="torso")
        self.assertIn("ammunition", encounter._strike(sim, command, beast))
        self.inv.add("core:wood_arrow", 1)
        def roll(i):
            rng = PCG32(derive_seed(sim.seed,"tactical-strike",i,beast.uid,command.weapon_id,
                                    command.move,command.part,command.style))
            rng.randbelow(100)
            return rng.randbelow(100)
        sim.turn = next(i for i in range(1000) if roll(i) < 5)
        self.assertIsInstance(encounter._strike(sim, command, beast), int)
        self.assertEqual(self.inv.count("core:wood_arrow"), 0)
        self.assertEqual(beast.staggered_until_turn, sim.turn + 1)
        self.assertEqual(beast.charge_momentum, 0)
        self.assertLessEqual(beast.stamina, 96)
        self.assertGreater(beast.wounds[-1]["bleeding"], 0)

    def test_guard_parry_and_dodge_are_distinct(self):
        combat = self.sim.combat
        self.state.player_equipment["offhand"] = "core:iron_heater_shield"
        self.state.player_readied_weapon = "core:iron_sword"
        self.state.player_defense_mode = "guard"
        untrained = combat.shield_coverage_chance("head","ranged",20,1,0)
        self.state.player_talent_tree["shield"] = (1 << 20) - 1
        self.assertGreater(combat.shield_coverage_chance("head","ranged",20,1,0), untrained)
        self.state.player_defense_mode = "brace"
        for turn in range(100):
            if combat.shield_defend(18,"torso","melee","pierce",turn,source_uid=self.guard.uid)[1]:
                break
        self.assertEqual(self.guard.rest, 2)
        self.state.player_talent_tree["evasion"] = (1 << 20) - 1
        self.sim._dodge(DodgeCommand(1))
        self.assertEqual(self.vit.stamina, 97)
        self.state.player_defense_mode = "parry"
        for turn in range(100):
            if combat.active_defend(self.vit,8,"chest","melee","cut",turn,self.guard.uid)[0] < 8:
                break
        self.assertEqual(self.guard.pain, 1)
        self.assertEqual(self.vit.stamina, 98)

    def test_direct_spear_attack_respects_cost_and_preview(self):
        sim = self.sim
        weapon = sim.registry.items["core:wooden_spear"]
        self.inv.add(weapon.id, 1)
        self.state.player_readied_weapon = weapon.id
        beast = CreatureState("wild", "core:brown_bear", 9, 7, 0, 200, behavior="pursue")
        self.state.creatures[beast.uid] = beast
        sim.visible_tiles_set.add(pos_key(9, 7, 0))
        def preview():
            overlay = melee_overlay(sim, weapon, WorldPos(9, 7, 0), "thrust")
            return next(c for c in overlay["cells"] if c["y"] == 7)
        plain = preview()
        self.state.player_talent_tree["spears"] = 0b1111 << 10
        trained = preview()
        self.assertGreater(trained["chance"], plain["chance"])
        self.assertEqual(trained["cost"], plain["cost"] - 1)
        sim.turn = next(i for i in range(100) if PCG32(derive_seed(
            sim.seed, "attack", i, beast.uid, beast.hp, weapon.id, 2, "thrust")).randbelow(100) < 10)
        sim._attack(AttackCommand(1,0,-2,"thrust"))
        self.assertEqual(self.vit.stamina, 100 - trained["cost"])
        self.assertTrue(beast.wounds)

    def test_direct_archery_recovers_the_actual_arrow_once(self):
        sim = self.sim
        weapon = sim.registry.items["core:short_bow"]
        self.inv.add(weapon.id, 1)
        self.inv.add(weapon.ammo_item, 1)
        self.state.player_readied_weapon = weapon.id
        beast = CreatureState("wild", "core:brown_bear", 9, 6, 0, 200)
        self.state.creatures[beast.uid] = beast
        self.state.player_talent_tree["marksmanship"] = talents.TRACK << 10
        sim.turn = next(i for i in range(1000) if hash_u64(
            sim.seed, "projectile-recovery", i, weapon.id, beast.uid, 9, 6) % 100 >= weapon.recovery_percent
            and PCG32(derive_seed(sim.seed, "ranged-attack", i, beast.uid, 3, weapon.id,
                                  beast.hp, beast.blood, "center", 0)).randbelow(100) < 10)
        sim._ranged_attack(RangedAttackCommand(1,beast.uid))
        self.assertEqual(self.inv.count(weapon.ammo_item), 0)
        self.assertEqual([r["item_id"] for r in beast.embedded_projectiles], [weapon.ammo_item])
        self.assertFalse(self.state.ground_piles)

    def test_control_techniques_stack_but_never_bleed(self):
        sim = self.sim
        staff = sim.registry.items["core:horn_shod_staff"]
        self.state.player_talent_tree.update(staves=1, melee=31 << 5, precision=7 << 5)
        move = next(m for m in fighting.moves(sim,staff) if m.name == "Low sweep")
        beast = CreatureState("wild","core:brown_bear",9,8,0,3)
        self.state.creatures[beast.uid] = beast
        quote = fighting.forecast(sim,beast,staff,move,"legs","Precise")
        self.assertEqual(quote.effects["stagger"], 3)
        encounter._impact(sim,"player",staff,move,beast,"legs",30,PCG32(123),quote.effects)
        self.assertEqual(beast.hp, 1)
        self.assertEqual(beast.blood, 100)
        self.assertTrue(encounter.recovering(sim,beast))
