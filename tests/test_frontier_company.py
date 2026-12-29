"""District planning, commands, journal navigation, custody and conservation."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tools.audit_settlement_layouts import synthetic_fixture, inspect_skeleton
from worldseed.content.registry import ContentRegistry
from worldseed.config import DATA_DIR
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FrontierCommand
from worldseed.systems import outlaws, custody, frontier_actions, frontier_contracts
from worldseed.systems.frontier_sites import SITES
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.state import FactionState, LivingWorldState, SettlementState
from worldseed.ui import chat


def district(registry,version=16):
    world,region,uid=synthetic_fixture(registry,"forest",25,version=version)
    town=SettlementState(uid,"Ash",0,0,256,256,25,"c","f","league",
                          founding_population=25,founding_prosperity=40)
    planner=SettlementSkeletonPlanner(world)
    planner.settlements[uid]=town
    return world,town,planner.plan(region,uid,25)


class DistrictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry=ContentRegistry.load(DATA_DIR)
        cls.world,cls.town,cls.plan=district(cls.registry)

    def test_roads_footprints_regenerate_and_old_plans_do_not_move(self):
        self.assertEqual(inspect_skeleton(self.world,self.registry,self.plan,True),[])
        self.assertEqual(set(SITES),{b.function for b in self.plan.structures if b.function in SITES})
        self.assertEqual(self.plan.fingerprint,district(self.registry)[2].fingerprint)
        self.assertFalse(any(b.function in SITES for b in district(self.registry,15)[2].structures))
        self.assertEqual(LivingWorldState.from_dict({}).frontier,{})

    def setUp(self):
        from copy import deepcopy
        self.sim,_=prepared_engine(self)
        s=self.sim
        self.inv=s.entities.get(s.player_id,Inventory)
        self.inv.add(outlaws.COIN,160)
        town=self.local=deepcopy(self.town)
        s.state.settlements[town.uid]=town
        s.state.factions[town.faction_id]=FactionState("league","League","c")
        physical=s.settlement_physicalization
        physical._active_settlement_ids=(town.uid,)
        physical._skeletons[town.uid]=self.plan
        physical._index_skeleton(town.uid,self.plan)
        s.property_security.sync_active()
        outlaws.activate(s,town,self.plan)
        self.d=s.state.frontier[town.uid]
        custody.seed(s,self.d)
        s.npcs.rebuild_spatial_index()
        s._ensure_nearby_world=lambda *a,**kw:None

    def person(self,role):
        return next(n for n in self.sim.state.npcs.values() if n.occupation==role)

    def talk(self,n,action):
        self.sim.entities.get(self.sim.player_id,Position).value=WorldPos(n.x,n.y+1)
        return self.sim.execute(FrontierCommand(self.sim.player_id,n.uid,action)).chat_reply

    def test_custody_ransom_locks_and_save(self):
        s,d=self.sim,self.d
        self.assertEqual(set(d["captives"]),{d["courier"],d["poacher"]})
        self.assertTrue(custody.hold(s,d,"prison","player"))
        d["sentence"]=s.clock.minute+120
        actor=s.interiors.player_presence()
        self.assertTrue(custody.locked(s,s.interiors.current_plan(),(8000,14000),actor))
        cash=self.local.wealth
        s.execute(FrontierCommand(s.player_id,"player","bail"))
        self.assertNotIn("player",d["captives"])
        self.assertEqual(self.local.wealth,cash+40)
        s.interiors._remove_actor("player")
        c=self.person("chieftain")
        self.talk(c,"pledge")
        s.state.player_languages[d["cant"]] = 40  # Negotiate a purchase in the company's language.
        self.assertIn("free",self.talk(c,"release"))
        self.assertNotIn(d["courier"],d["captives"])
        self.assertEqual(s.state.factions[d["faction"]].treasury,35)
        raw=s.state.to_dict()
        self.assertEqual([],validate_sim_state(raw))
        self.assertEqual(LivingWorldState.from_dict(raw).frontier,s.state.frontier)
        raw["frontier"][self.local.uid]["rank"]=-1
        self.assertIn("invalid frontier district",validate_sim_state(raw))

    def test_keeper_bunk_and_cell_furnishings(self):
        from worldseed.systems.interior_furnishing import is_bed_piece
        for site in ("prison","stockade"):
            plan=self.sim.interiors.prepare_workplace(self.d["sites"][site])
            self.assertTrue(any(is_bed_piece(f.piece_id) for f in plan.furniture))
            for room in plan.rooms:
                if room.name.startswith("Cell "):
                    self.assertFalse(any("desk" in f.piece_id and room.rect.contains(f.x,f.y)
                                         for f in plan.furniture))

    def test_release_of_patrol_keeps_post_and_does_not_complete_rescue(self):
        s,d=self.sim,self.d
        guard=self.person("guard")
        post=guard.backstory["post"]
        self.assertTrue(custody.hold(s,d,"stockade",guard.uid))
        self.assertFalse(custody.hold(s,d,"stockade",guard.uid))
        custody.release(s,d,guard.uid)
        self.assertEqual(post,guard.backstory["post"])
        self.assertIn(d["courier"],d["captives"])
        self.assertFalse(frontier_contracts.conditions(s,d)["rescue"])

    def test_company_access_is_limited_to_its_own_camp_doors(self):
        s,d=self.sim,self.d
        security=s.property_security
        tent=security.doors_for_property(d["sites"]["raider_tent"])[0]
        vault=security.doors_for_property(d["sites"]["treasury"])[0]
        self.assertFalse(security.authorized_player(tent))
        d.update(member=True,rank=1)
        self.assertTrue(security.authorized_player(tent))
        self.assertFalse(security.authorized_player(vault))
        d.update(member=False,rank=0)
        self.assertFalse(security.authorized_player(tent))

    def test_courier_death_closes_contract_and_empties_the_cell(self):
        from worldseed.systems.npc_trauma import injure
        s,d=self.sim,self.d
        self.talk(self.person("guard"),"job:rescue")
        npc=self.person("courier")
        injure(s.npcs,npc,s.clock.minute,"chest","blunt",npc.hp)
        self.assertNotIn(npc.uid,d["captives"])
        self.assertEqual(d["jobs"]["rescue"],"failed")
        self.assertNotIn("job:rescue",dict(frontier_contracts.offers(s,d)))
        self.assertEqual([],validate_sim_state(s.state.to_dict()))

    def test_named_bounty_only_counts_player_action_and_cannot_pay_twice(self):
        n=self.person("guard")
        chief=self.person("chieftain")
        self.assertIn("camp",self.talk(n,"job:bounty"))
        cash=self.local.wealth
        self.assertIn("Still open",self.talk(n,"job:bounty"))
        from worldseed.systems.npc_trauma import injure
        injure(self.sim.npcs,chief,self.sim.clock.minute,"chest","blunt",chief.hp)
        self.assertFalse(frontier_contracts.conditions(self.sim,self.d)["bounty"])
        frontier_contracts.on_kill(self.sim,chief)
        self.assertIn("pays",self.talk(n,"job:bounty"))
        self.talk(n,"job:bounty")
        self.assertEqual(self.local.wealth,cash-120)
        self.assertEqual(self.inv.count(outlaws.COIN),280)

    def test_promotion_and_safe_passage(self):
        chief=self.person("chieftain")
        raider=self.person("raider")
        self.assertTrue(outlaws.hostile(self.sim,raider))
        self.talk(chief,"pledge")
        self.talk(chief,"join")
        self.assertFalse(self.d["member"])
        self.sim.state.player_languages[self.d["cant"]] = 75
        self.talk(chief,"join")
        self.assertFalse(outlaws.hostile(self.sim,raider))
        for item in frontier_contracts.PROOFS[1:]:
            self.inv.add("core:"+item,1)
            self.talk(chief,"rank")
            self.assertEqual(self.inv.count("core:"+item),0)
        self.assertEqual(self.d["rank"],4)
        self.assertTrue(outlaws.hostile(self.sim,self.person("guard")))
        for uid in self.d["roster"]:
            n=self.sim.state.npcs[uid]
            if uid.startswith("bandit:"):
                from worldseed.presentation.character_models import npc_look
                self.assertEqual(dict(npc_look(self.sim,n,n.uid).gear),n.equipment)
                self.assertEqual("hand" in n.equipment, uid not in self.d["captives"])
                for slot in ("shirt","legs","left_foot","right_foot","body"):
                    self.assertTrue(n.inventory[n.equipment[slot]])

    def test_vault_has_a_single_balance_and_is_range_checked(self):
        s=self.sim
        plan=s.interiors.prepare_workplace(self.d["sites"]["treasury"])
        f=next(f for f in plan.furniture if f.uid.startswith("frontier:"))
        command=FrontierCommand(s.player_id,f.uid,"vault")
        start=self.local.wealth
        s.execute(command)
        self.assertEqual(start,self.local.wealth)
        spot=s.interiors.fixture_target(plan,f)
        s.interiors._put_actor("player",InteriorActor(plan.uid,*spot))
        s.execute(command)
        s.execute(command)
        self.assertEqual(0,self.local.wealth)
        self.assertEqual(start+160,self.inv.count(outlaws.COIN))

    def test_runner_has_a_complete_physical_kit_on_prepared_street(self):
        from worldseed.systems.appearance import starting_gear
        sim=self.sim
        with patch.object(sim.world,"prepared_tile_at",return_value=True), \
                patch.object(sim,"_prepared_shell_landing",return_value=True):
            outlaws.begin(sim)
        self.assertEqual(sim.state.player_equipment,starting_gear("bandit"))
        self.assertEqual(sim.state.player_readied_weapon,"core:hook_blade")
        self.assertTrue(all(self.inv.count(iid)==0 for iid in starting_gear("bandit").values()))
        raw=sim.state.to_dict()
        self.assertEqual([],validate_sim_state(raw))
        restored=LivingWorldState.from_dict(raw)
        self.assertEqual(sim.state.player_equipment,restored.player_equipment)

    def test_terms_escape_returns_to_chat_without_spending(self):
        s=self.sim
        n=self.person("chieftain")
        s.entities.get(s.player_id,Position).value=WorldPos(n.x,n.y+1)
        ctx=SimpleNamespace(sim=s,player_id=s.player_id)
        before=s.state.to_dict()
        choices=iter(("frontier",None,None))
        trace=[]
        def menu(term,title,rows,**kwargs):
            trace.append(title)
            return next(choices)
        with patch("worldseed.app.select_menu",side_effect=menu),patch("worldseed.app._npc_portrait",return_value=None):
            chat.speak(ctx,SimpleNamespace(),n)
        self.assertEqual(trace,["Conversation","Terms","Conversation"])
        self.assertEqual(before,s.state.to_dict())
