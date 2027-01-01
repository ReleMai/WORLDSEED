"""A keeper's key has an owner, and a search needs a real witness."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_frontier_company as company
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import frontier_actions, justice, prison_watch, skills, stealth_response, stolen_goods
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import LivingWorldState
from worldseed.ui import frontier

KEY = "core:cell_key"


class PrisonTests(TestCase):
    setUpClass = classmethod(company.DistrictTests.setUpClass.__func__)
    setUp = company.DistrictTests.setUp
    person = company.DistrictTests.person
    talk = company.DistrictTests.talk

    def place(self):
        s = self.sim
        plan = s.interiors.prepare_workplace(self.d["sites"]["prison"])
        keeper = self.person("warden")
        for uid,dx in (("player",0),(keeper.uid,500)):
            s.interiors._put_actor(uid,InteriorActor(plan.uid,plan.entry_x + dx,plan.entry_y))
        s.state.player_stealth_mode=True
        s.state.player_hunting_stance="stalk"
        return keeper

    def seen(self,npc):
        with patch.object(self.sim.stealth,"witnesses",return_value=(npc.uid,)):
            stealth_response.notice(self.sim)
        return self.sim.state.watch[self.local.uid]

    def test_chance_is_observational_and_a_failed_lift_leaves_the_only_key(self):
        s=self.sim
        warden=self.person("warden")
        s.state.player_stealth_mode=True
        before=s.state.to_dict()
        _,low=prison_watch.lift_test(s,warden)
        self.assertIn(str(low)+"%",dict(frontier_actions.choices(s,warden))["lift"])
        self.assertEqual(before,s.state.to_dict())
        s.state.player_skills["stealth"]=8
        _,high=prison_watch.lift_test(s,warden)
        self.assertLess(low,high)
        self.assertLess(high,100)
        with patch.object(skills,"check",return_value=(1,0,False)):
            self.assertIn("wrist",self.talk(warden,"lift"))
        self.assertEqual(warden.inventory[KEY],1)
        self.assertEqual(self.inv.count(KEY),0)
        self.assertNotIn("prison",self.d.get("keys",()))
        self.assertGreater(justice.debt(s,warden),0)

    def test_hidden_walker_and_clean_pockets_are_not_crimes(self):
        warden=self.place()
        s=self.sim
        with patch.object(s.stealth,"witnesses",return_value=()):
            stealth_response.notice(s)
        self.assertFalse(s.state.watch.get(self.local.uid,{}).get("speaker"))
        row=self.seen(warden)
        before=dict(self.inv.items)
        self.assertEqual(row["speaker"],warden.uid)
        self.assertEqual(validate_sim_state(s.state.to_dict()),[])
        loaded=LivingWorldState.from_dict(s.state.to_dict())
        self.assertEqual(loaded.watch,s.state.watch)
        self.assertIn("nothing stolen",justice.decision(s,self.local.uid,"search"))
        self.assertFalse(row["speaker"])
        self.assertFalse(s.state.player_bounties)
        self.assertEqual(self.inv.items,before)
        self.assertFalse(self.seen(warden)["speaker"])

    def test_search_exposes_only_marked_property_and_returns_local_key(self):
        s=self.sim
        warden=self.person("warden")
        s.state.player_stealth_mode=True
        with patch.object(s.stealth,"witnesses",return_value=()),patch.object(skills,"check",return_value=(20,0,True)):
            self.assertIn("key",self.talk(warden,"lift"))
        self.inv.add(KEY,1)
        self.place()
        row=self.seen(warden)
        self.assertTrue(row["inspection"])
        ctx=SimpleNamespace(sim=s,player_id=s.player_id)
        with patch("worldseed.app._stack_menu",return_value="search") as menu:
            frontier.pending_challenge(ctx,SimpleNamespace())
        self.assertIn("pockets",menu.call_args.kwargs["subtitle"])
        self.assertEqual(row["item"],KEY)
        self.assertIn("returned",justice.decision(s,self.local.uid,"return"))
        self.assertEqual(self.inv.count(KEY),1)
        self.assertEqual(stolen_goods.count(s.state,KEY),0)
        self.assertEqual(warden.inventory[KEY],1)
        self.assertNotIn("prison",self.d.get("keys",()))

    def test_refusal_raises_alarm_but_cannot_search_across_floors(self):
        warden=self.place()
        row=self.seen(warden)
        self.sim.interiors._remove_actor("player")
        self.assertIn("no longer",justice.decision(self.sim,self.local.uid,"search"))
        self.place()
        self.seen(warden)
        self.assertIn("alarm",justice.decision(self.sim,self.local.uid,"run"))
        self.assertGreater(row["chase"],self.sim.clock.minute)
