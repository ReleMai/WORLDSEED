"""Wounds must affect the same actors, activities and cargo used in play."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests.test_homestead_safety import prepared_engine
from tests.test_meal_ui import Keys
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import MoveCommand, TreatWoundCommand
from worldseed.systems import npc_trauma, trauma
from worldseed.systems.recovery import _heal_hour
from worldseed.systems.state import FireCell, LivingWorldState, NPCState, pos_key
from worldseed.ui.health_menu import choose_health_action
from worldseed.ui.screens import equipment_screen


class HumanTraumaTests(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.state = self.sim.state
        self.pid = self.sim.player_id
        self.v = self.sim.entities.get(self.pid, Vitals)
        self.inv = self.sim.entities.get(self.pid, Inventory)

    def test_old_torso_and_new_regions_roundtrip_and_validate(self):
        raw = self.state.to_dict()
        raw["player_body_parts"] = {"torso": 73, "right_leg": 64}
        state = LivingWorldState.from_dict(raw)
        self.assertTrue(set(trauma.REGIONS) <= state.player_body_parts.keys())
        self.assertEqual(state.player_body_parts["chest"], 73)
        self.assertEqual(state.player_body_parts["right_leg"], 64)
        self.assertEqual(state.player_body_parts["left_foot"], 100)
        raw["player_wounds"] = [{"severity": 99, "infection": 101}]
        self.assertIn("invalid player wounds", validate_sim_state(raw))

    def test_hands_reduce_work_and_aim_feet_reduce_motion_and_splints_help(self):
        combat = self.sim.combat
        base = self.sim._work_minutes(30)
        hit = combat.melee_hit_chance(None, 1, 5, 0, 100)
        combat.resolve_player_hit(self.v, "left_hand", 12, "blunt", "melee", 1, fracture_chance=100)
        self.assertGreater(self.sim._work_minutes(30), base)
        self.assertLess(combat.melee_hit_chance(None, 1, 5, 0, 100), hit)
        self.assertEqual(combat.leg_injury_penalty(), 0)
        combat.resolve_player_hit(self.v, "right_foot", 12, "blunt", "melee", 2, fracture_chance=100)
        limping = combat.leg_injury_penalty()
        self.inv.add("core:splint", 2)
        for _ in range(2):
            combat.treat_player_wound(1, "core:splint", self.inv)
        self.assertEqual(self.inv.count("core:splint"), 1)
        self.assertLess(combat.leg_injury_penalty(), limping)
        self.assertEqual(combat._player_part_group("left_hand"), "arms")
        self.assertEqual(combat._player_part_group("right_foot"), "legs")

    def test_critical_head_hit_blackout_stops_commands_and_fractional_motion(self):
        self.sim.combat.resolve_player_hit(self.v, "head", 22, "pierce", "melee", 2)
        wound, = self.state.player_wounds
        self.assertEqual(wound["organ"], "brain")
        before = self.sim.player_pos, self.state.player_fx, self.sim.turn
        self.sim.execute(MoveCommand(self.pid, 1, 0))
        self.sim.update_free_movement(.04, 1, 0, False)
        self.assertEqual((self.sim.player_pos, self.state.player_fx, self.sim.turn), before)
        self.assertGreater(trauma.blackout(self.state.player_wounds, self.sim.clock.minute), 0)
        self.assertFalse(trauma.blackout(self.state.player_wounds, wound["blackout_until"]))
        blood = self.v.blood
        _heal_hour(self.state, self.v, False)
        self.assertLess(self.v.blood, blood)

    def test_untreated_wound_worsens_and_menu_spends_real_soap(self):
        wound = dict(part="right_hand", type="bite", severity=80)
        self.state.player_wounds = [wound]
        damage = sum(_heal_hour(self.state, self.v, False) for _ in range(32))
        self.assertGreater(damage, 0)
        old_infection = wound["infection"]
        self.inv.add("core:soap", 1)
        ctx = SimpleNamespace(sim=self.sim, registry=self.sim.registry,
                              player_id=self.pid, entities=self.sim.entities)
        before = deepcopy(self.state.to_dict())
        command = choose_health_action(ctx, Keys("7", "1", "1"))
        text = equipment_screen(self.sim, self.sim.registry, self.inv, 46)
        self.assertIn("Clean wound", text)
        self.assertLessEqual(max(map(len, text.splitlines())), 46)
        self.assertEqual(before, self.state.to_dict())
        self.assertEqual(command, TreatWoundCommand(self.pid, 0, "core:soap"))
        self.sim.execute(command)
        self.assertFalse(self.inv.count("core:soap"))
        self.assertTrue(wound["cleaned"])
        self.assertLess(wound["infection"], old_infection)

    def test_delayed_union_and_permanent_impairment_survive_reload(self):
        self.state.player_wounds = [
            dict(part="left_leg", severity=40, fracture=True, splinted=True),
            dict(part="right_leg", severity=40, fracture=True)]
        for _ in range(168):
            _heal_hour(self.state, self.v, False)
        saved = LivingWorldState.from_dict(self.state.to_dict())
        scar, = saved.player_wounds
        self.assertEqual(scar["part"], "right_leg")
        self.assertEqual(saved.player_body_parts["right_leg"], 85)
        self.assertEqual(saved.player_body_parts["left_leg"], 100)
        self.assertEqual(trauma.impairment(saved.player_wounds, "legs"), 15)

    def test_npc_burn_is_local_and_personal_care_is_once_per_hour(self):
        n = NPCState("n", "Worker", 30, "cook", [], 9, 9, 0, "", "")
        self.state.npcs[n.uid] = n
        self.state.fires[pos_key(9,9,0)] = FireCell(9,9,0,80,40)
        self.sim.npcs.decision_update(60, WorldPos(5000,5000))
        self.assertFalse(n.wounds)
        self.state.interior_actors[n.uid] = {"space_id": "interior:home"}
        self.sim.npcs.decision_update(90, self.sim.player_pos)
        self.assertFalse(n.wounds)
        del self.state.interior_actors[n.uid]
        self.sim.npcs.decision_update(120, self.sim.player_pos)
        self.assertEqual(n.wounds[0]["type"], "burn")
        self.assertLess(n.hp, 100)
        self.state.fires.clear()
        npc_trauma.injure(self.sim.npcs, n, 121, "left_arm", "cut", 8)
        n.inventory["core:bandage"] = 2
        self.sim.npcs.decision_update(180, self.sim.player_pos)
        self.sim.npcs.decision_update(180, self.sim.player_pos)
        self.assertEqual(n.inventory["core:bandage"], 1)
        self.assertEqual(n.wounds[-1]["bleeding"], 0)
        restored = LivingWorldState.from_dict(self.state.to_dict()).npcs[n.uid]
        self.assertEqual(restored.wounds, n.wounds)
        self.assertEqual(restored.blood, n.blood)
        raw = self.state.to_dict()
        raw["npcs"][n.uid]["blood"] = -1
        self.assertIn("invalid NPC trauma: n", validate_sim_state(raw))

    def test_thirsty_smith_only_faces_work_risk_at_forge(self):
        n = NPCState("n", "Worker", 30, "smith", [], 9, 9, 0, "", "")
        n.thirst = 100
        self.state.npcs[n.uid] = n
        for minute in range(60):
            npc_trauma.work_accident(self.sim.npcs, n, minute, "profession_water")
        self.assertFalse(n.wounds)
        for minute in range(60):
            npc_trauma.work_accident(self.sim.npcs, n, minute, "profession_process")
            if n.wounds:
                break
        self.assertEqual(n.wounds[0]["type"], "burn")
        n.hp = 1
        n.inventory["core:soap"] = 1
        self.state.fires[pos_key(9,9,0)] = FireCell(9,9,0,80,40)
        self.sim.npcs.decision_update(120, self.sim.player_pos)
        self.assertFalse(n.alive)
        self.assertEqual(n.inventory["core:soap"], 1)
        self.assertIn("grave:n", self.state.graves)
