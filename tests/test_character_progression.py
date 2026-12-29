"""Uncapped advancement, fixed talent identities, earned effects and save boundaries."""
import unittest
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.core.clock import DAYS_PER_SEASON, MINUTES_PER_DAY
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand, SpendTalentCommand, SpendAttributeCommand
from worldseed.sim.work_duration import player_recipe_minutes
from worldseed.systems import progression, skills, talents, npc_progression, fighting
from worldseed.systems.skill_catalog import SKILLS
from worldseed.systems.state import LivingWorldState, NPCState


class ProgressionTests(unittest.TestCase):
    def test_every_level_after_each_milestone_gets_the_new_rate(self):
        s = LivingWorldState()
        self.assertEqual(progression.summary(s),progression.Progress(1,0,100,0,0))
        for level in range(1,45):
            before = progression.summary(s)
            progression.earn(s,before.needed-1)
            self.assertEqual(progression.summary(s).level,level)
            progression.earn(s,1)
            after = progression.summary(s)
            self.assertEqual(after.level,level+1)
            self.assertEqual(after.xp,0)
            self.assertEqual(after.attribute_points-before.attribute_points,1+level//10)
            self.assertEqual(after.talent_points-before.talent_points,2+level//10)
        restored = LivingWorldState()
        progression.earn(restored,s.player_experience)
        self.assertEqual(progression.summary(restored),progression.summary(s))
        progression.earn(s,10**30)
        self.assertGreater(progression.summary(s).level,10**10)
        self.assertLess(progression.summary(s).xp,progression.summary(s).needed)

    def test_all_discipline_graphs_are_reachable(self):
        for skill in SKILLS:
            nodes = talents.tree(skill)
            self.assertEqual(len(nodes),240)
            known=set()
            for node in nodes:
                self.assertEqual(node,talents.lookup(node.id))
                self.assertTrue(all(parent in known for parent in node.requires))
                self.assertTrue(node.effect)
                known.add(node.id)
            self.assertEqual(len(known),240)
            self.assertTrue(talents.valid(skill,(1<<240)-1))

    def test_invalid_purchases_and_unearned_points(self):
        sim,_=prepared_engine(self)
        state=sim.state
        root=talents.tree("swimming")[0].id
        sim.execute(SpendTalentCommand(1,root))
        self.assertFalse(state.player_talent_tree)
        progression.award(sim,100)
        for bad in ([], "swimming", "core:talent:swimming:01", "mod:talent:swimming:0",
                    "core:talent:swimming:240", "core:talent:swimming:5"):
            sim.execute(SpendTalentCommand(1,bad))
        sim.execute(SpendTalentCommand(2,root))
        sim.execute(SpendAttributeCommand(True,"strength"))
        self.assertFalse(state.player_talent_tree)
        self.assertFalse(state.player_attribute_spending)
        sim.execute(SpendTalentCommand(1,root))
        sim.execute(SpendTalentCommand(1,root))
        self.assertEqual(progression.summary(state).talent_points,1)
        sim.execute(SpendAttributeCommand(1,"strength"))
        sim.execute(SpendAttributeCommand(1,"strength"))
        self.assertEqual(sim.player_attribute("strength"),6)
        self.assertEqual(progression.summary(state).attribute_points,0)
        self.assertEqual(sim.turn,0)
        raw=state.to_dict()
        for bad in ({"mining":True},{"swimming":2},{"stealth":7},{"cooking":1<<240},{"fake":1}):
            malformed={**raw,"player_talent_tree":bad}
            self.assertTrue(validate_sim_state(malformed),bad)
            with self.assertRaises(ValueError):
                LivingWorldState.from_dict(malformed)
        for total in (False,0,-1,1.5):
            self.assertTrue(validate_sim_state({**raw,"player_experience":total}))
        for bad in ({"strength":2},{"strength":0},{"missing":1}):
            self.assertTrue(validate_sim_state({**raw,"player_attribute_spending":bad}))

    def test_crafting_actions_and_field_checks_do_not_inflate_base_rank(self):
        sim,_=prepared_engine(self)
        state=sim.state
        recipe=sim.registry.recipes["core:wood_storage_box"]
        before=player_recipe_minutes(sim,recipe,0,0)
        progression.award(sim,1000)
        for node in talents.tree("carpentry")[:6]:
            sim.execute(SpendTalentCommand(1,node.id))
        self.assertEqual(sim.player_skill("carpentry"),1)
        self.assertLess(player_recipe_minutes(sim,recipe,0,0),before)
        self.assertEqual(state.player_skills.get("carpentry",0),0)
        self.assertEqual(skills.check(sim,"carpentry",12)[1],2)
        skills.practice(sim,"carpentry",3)
        self.assertGreaterEqual(skills.points(state,"carpentry"),4)
        self.assertEqual(state.player_experience,1005)
        with patch.object(sim,"_advance_time"),patch.object(sim,"_post_action"):
            craft=CraftCommand(1,"core:stone_flake",batches=2)
            sim.execute(craft)
            xp=state.player_experience
            self.assertGreater(xp,1005)
            sim.execute(craft)
            self.assertEqual(state.player_experience,xp)
        state.player_skills["melee"]=10
        fighting.train(sim,None,False,"Normal",True)
        self.assertEqual(state.player_experience,xp+6)
        self.assertEqual(state.player_skills["melee"],10)

    def test_condition_and_mastery_effects(self):
        state=LivingWorldState()
        state.player_talent_tree["fishing"]=(1<<240)-1
        rows=talents.tree("fishing")
        self.assertTrue(talents.active(state,rows[30]))
        self.assertTrue(talents.active(state,rows[90]))
        self.assertTrue(talents.active(state,rows[6]))
        self.assertFalse(talents.active(state,rows[12]))
        self.assertFalse(talents.active(state,rows[210]))
        state.clock_minute=DAYS_PER_SEASON*MINUTES_PER_DAY
        state.player_wounds.append({"severity":10})
        state.player_metabolism["energy"]=150
        state.player_party.append("friend")
        for index in (12,24,60,120,210):
            self.assertTrue(talents.active(state,rows[index]))
        for index in (6,18,30,90):
            self.assertFalse(talents.active(state,rows[index]))
        self.assertEqual(talents.proficiency(state,"fishing"),3)
        self.assertEqual(talents.study_bonus(state,"fishing"),24)
        base=talents.xp_bonus(state,"fishing")
        state.player_skills["fishing"]=10
        self.assertGreater(talents.xp_bonus(state,"fishing"),base)
        self.assertEqual(talents.xp_bonus(state,"carpentry"),0)

    def test_first_sightings_and_verified_legacy_roundtrip(self):
        sim,db=prepared_engine(self,state=LivingWorldState(),position=WorldPos(12,12,0))
        self.assertEqual(sim.state.player_experience,0)
        sim._discover(WorldPos(18,18,0))
        discovered=sim.state.player_experience
        self.assertGreater(discovered,0)
        sim._discover(WorldPos(18,18,0))
        self.assertEqual(sim.state.player_experience,discovered)
        progression.award(sim,10**6)
        for node in talents.tree("mining"):
            sim.execute(SpendTalentCommand(1,node.id))
        sim.execute(SpendAttributeCommand(1,"agility"))
        original=progression.summary(sim.state)
        restored,_=reload_engine(self,sim,db)
        self.assertEqual(progression.summary(restored.state),original)
        self.assertEqual(restored.state.player_talent_tree["mining"],(1<<240)-1)
        legacy=LivingWorldState.from_dict({"player_attributes":{"will":8},"player_skills":{"fishing":5}})
        self.assertEqual(progression.summary(legacy),progression.Progress(1,0,100,0,0))
        self.assertEqual(legacy.player_attributes["will"],8)
        self.assertEqual(legacy.player_skills["fishing"],5)

    def test_profession_and_combat_talents_project_from_actual_skills(self):
        state=LivingWorldState()
        for job,key in (("smith","smithing"),("guard","melee"),("hunter","hunting"),
                        ("merchant","trading"),("fisher","fishing"),("miner","mining")):
            actor=NPCState(job,"Test",26,job,[],1,2,0,"","")
            state.npcs[actor.uid]=actor
            before=actor.level
            actor.skills[key]=4
            self.assertGreater(actor.level,before)
            self.assertEqual(npc_progression.proficiency(actor,key),1)
            self.assertEqual(npc_progression.proficiency(actor,"writing"),0)
            self.assertEqual(npc_progression.training(actor,key,5),7)
            self.assertEqual({talents.lookup(i).skill for i in actor.talents},{key})
        state.npcs["guard"].combat_forms["sword"]={"name":"Crescent","rank":3,"master":"guard"}
        self.assertEqual(npc_progression.proficiency(state.npcs["guard"],"swords"),1)
        loaded=LivingWorldState.from_dict(state.to_dict())
        for key,actor in loaded.npcs.items():
            self.assertEqual((actor.level,actor.talents),(state.npcs[key].level,state.npcs[key].talents))
