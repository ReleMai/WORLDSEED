"""An assault, the fight that follows, and what the player can do afterward."""
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import TacticalCommand
from worldseed.systems import aftermath, assault_response, encounter, party, trauma
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState, pos_key
from worldseed.ui import aftermath_menu, encounter_panel
from worldseed.ui.session import NavigationStack, RouteState


class Menu:
    def __init__(self,*keys):
        self.keys = iter(keys)
        self.frames = []
        self._live_panels = NS(clock=NS(pause_realtime=nullcontext),refresh=lambda:None)

    def size(self):
        return 90,24

    def present_menu(self,title,rows,selected,**kwargs):
        self.frames.append((title,[row.key for row in rows],selected))

    def read_key(self):
        key = next(self.keys)
        if key.startswith("pick:"):
            return "UI_SELECT:"+str(self.frames[-1][1].index(key[5:]))
        return key


class CombatResponses(TestCase):
    def setUp(self):
        sim,self.db = prepared_engine(self)
        sim._ensure_nearby_world = lambda *args,**kwargs:None
        self.sim = sim
        self.ctx = NS(sim=sim,registry=sim.registry,entities=sim.entities,player_id=sim.player_id)
        self.inv = sim.entities.get(sim.player_id,Inventory)
        self.foe = self.actor("rival",10,9)

    def actor(self,uid,x,y,role="hunter",**fields):
        npc = NPCState(uid,uid.title(),28,role,[],x,y,0,"","",**fields)
        self.sim.state.npcs[uid] = npc
        self.sim.npcs._index_npc(npc)
        self.sim.visible_tiles_set.add(pos_key(x,y,0))
        return npc

    def town(self):
        town = SettlementState("market:home","Lakebridge",0,0,17,17,45,"","","")
        self.sim.state.settlements[town.uid] = town
        self.foe.settlement_id = town.uid
        return town

    def jab(self, hp):
        sim = self.sim
        self.foe.hp = hp
        sim.turn = next(turn for turn in range(1,100) if PCG32(derive_seed(
            sim.seed,"tactical-strike",turn,self.foe.uid,"","Jab","chest","Normal")).randbelow(100)<10)
        sim.execute(TacticalCommand(1,self.foe.uid))

    def request(self,verb,token=""):
        return TacticalCommand(1,self.foe.uid,verb,exchange_id=token)

    def refuse(self,cmd):
        sim = self.sim
        def snapshot():
            return sim.state.to_dict(),sim.turn,sim.clock.minute,dict(self.inv.items)
        before = snapshot()
        sim.execute(cmd)
        self.assertEqual(before,snapshot())

    def test_ko_requires_current_reach_and_release_restores_conversation(self):
        sim,foe = self.sim,self.foe
        self.refuse(self.request("finish"))
        self.jab(2)
        self.assertTrue(aftermath.available(sim,foe))
        self.assertIsNone(sim._conversation_target(foe.uid,notify=False))
        self.assertNotIn(foe.uid,sim.stealth.witnesses(sim.player_pos,sim.clock.minute))
        sim.visible_tiles_set.discard(pos_key(10,9,0))
        self.refuse(self.request("finish"))
        foe.x = 11
        sim.visible_tiles_set.add(pos_key(11,9,0))
        self.refuse(self.request("press","identity:rival"))
        foe.x = 10
        sim.visible_tiles_set.add(pos_key(10,9,0))
        sim.execute(self.request("release"))
        self.assertEqual(foe.hp,1)
        self.assertTrue(foe.alive)
        self.assertFalse(trauma.blackout(foe.wounds,sim.clock.minute))
        self.assertIs(sim._conversation_target(foe.uid,notify=False),foe)
        self.refuse(self.request("release"))
        self.refuse(self.request("finish"))

    def test_loot_transfer_conserves_equipment_cash_and_rejects_replay(self):
        sim,foe = self.sim,self.foe
        item = "core:iron_sword"
        foe.inventory[item] = 1
        foe.equipment["hand"] = item
        foe.wealth = 13
        self.jab(2)
        lots = aftermath.belongings(sim,foe)
        cmd = self.request("plunder",next(l.token for l in lots if not l.purse))
        sim.execute(cmd)
        self.assertEqual(self.inv.count(item),1)
        self.assertNotIn(item,foe.inventory)
        self.assertNotIn("hand",foe.equipment)
        self.refuse(cmd)
        money = self.request("plunder",next(l.token for l in lots if l.purse))
        sim.execute(money)
        self.assertEqual((foe.wealth,self.inv.count("core:copper_coin")),(0,13))
        self.refuse(money)
        self.assertTrue(aftermath.fallen(sim,foe))

    def test_cargo_and_active_work_cannot_be_plundered(self):
        sim,foe = self.sim,self.foe
        foe.inventory.update({"core:wood":3,"core:stone":1})
        foe.wealth = 0
        sim.state.household_deliveries["dispatch"] = NS(carrier_uid=foe.uid,
            item_id="core:wood",quantity=2,status="carried",physical_cargo=True)
        lots = aftermath.belongings(sim,foe)
        self.assertEqual({l.item:l.count for l in lots},{"core:stone":1,"core:wood":1})
        foe.tasks = [{"kind":"perform","shipment_uid":"dispatch"}]
        self.assertEqual(aftermath.belongings(sim,foe),[])

    def test_coercion_teaches_directions_without_visiting_or_duplicating_a_reward(self):
        sim,foe = self.sim,self.foe
        self.jab(2)
        town = self.town()
        before = sim.state.to_dict()
        cmd = aftermath_menu.choose(Menu("pick:press"),sim,foe)
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual(cmd.verb,"press")
        sim.execute(cmd)
        self.assertIn(town.uid,sim.state.discovered_settlements)
        self.assertNotIn(town.uid,sim.state.visited_settlements)
        self.assertEqual(sim.state.place_reports[town.uid]["kind"],"directions")
        self.assertTrue(any(i.kind=="coercion" for i in sim.state.security_incidents.values()))
        self.assertTrue(foe.alive)
        self.assertFalse(aftermath.fallen(sim,foe))
        self.refuse(cmd)

    def test_press_requires_a_shared_tongue_before_revealing_or_releasing(self):
        from worldseed.systems import language
        self.jab(2)
        town = self.town()
        state = self.sim.state
        self.foe.culture_id = code = language.CODES[0]
        state.player_languages[code] = 74
        token = ":".join(aftermath.intelligence(self.sim,self.foe)[:2])
        cmd = self.request("press",token)
        self.refuse(cmd)
        self.assertNotIn(town.uid,state.discovered_settlements)
        self.assertTrue(aftermath.fallen(self.sim,self.foe))
        state.player_languages[code] = 75
        self.sim.execute(cmd)
        self.assertIn(town.uid,state.discovered_settlements)
        self.assertFalse(aftermath.fallen(self.sim,self.foe))

    def test_execution_has_one_grave_and_only_real_witnesses(self):
        sim,foe = self.sim,self.foe
        self.jab(2)
        town = self.town()
        self.actor("bystander",9,10)
        cmd = self.request("finish")
        sim.execute(cmd)
        self.assertFalse(foe.alive)
        self.assertIn("grave:"+foe.uid,sim.state.graves)
        self.assertNotIn(foe.uid,sim.state.combat_recovery)
        incident, = sim.state.security_incidents.values()
        self.assertEqual((incident.kind,incident.witness_uids),("execution",["bystander"]))
        self.assertGreater(sim.state.player_crime_heat[town.uid],0)
        self.refuse(cmd)
        # An eyewitness posts the fine immediately at the law in effect.
        expected = incident.severity*max(20,town.law.get("assault",30))//10
        self.assertEqual(sim.state.player_bounties[town.uid],expected)
        town.law["assault"] = 80
        day = next(d for d in range(1,50)
                   if hash_u64(sim.seed,"resolve-security-incident",incident.uid,d)%100<80)
        sim.law.daily_update(1440*day)
        self.assertTrue(incident.resolved)
        self.assertEqual(sim.state.player_bounties[town.uid],expected)

    def test_unobserved_looting_creates_no_eyewitness(self):
        sim,foe = self.sim,self.foe
        self.jab(2)
        self.town()
        sim.execute(self.request("plunder",aftermath.belongings(sim,foe)[0].token))
        self.assertFalse(sim.state.security_incidents)

    def test_losing_person_offers_a_real_unit_and_does_not_attack_while_yielding(self):
        sim,foe = self.sim,self.foe
        foe.inventory["core:wood"] = 3
        vit = sim.entities.get(1,Vitals)
        hp = vit.hp
        self.jab(31)
        self.assertTrue(aftermath.yielding(sim,foe))
        self.assertTrue(sim.combat_active())
        self.assertEqual(vit.hp,hp)
        self.assertFalse(any(fx.get("attacker")==foe.uid for fx in sim.visual_effects))
        self.refuse(self.request("plunder","item:core:wood:3"))
        self.refuse(self.request("accept_goods","item:core:wood:3"))
        count = self.inv.count("core:wood")
        cmd = aftermath_menu.choose(Menu("pick:accept_goods"),sim,foe)
        sim.execute(cmd)
        self.assertEqual((foe.inventory["core:wood"],self.inv.count("core:wood")),(2,count+1))
        self.assertFalse(sim.combat_active())
        self.refuse(cmd)

    def test_surrender_information_discloses_only_after_acceptance(self):
        sim,foe = self.sim,self.foe
        relative = self.actor("sibling",14,9)
        foe.parents = [relative.uid]
        foe.wealth = 0
        self.jab(31)
        sim.state.discovered_npcs = []
        before = sim.state.to_dict()
        cmd = aftermath_menu.choose(Menu("pick:accept_information"),sim,foe)
        self.assertEqual(before,sim.state.to_dict())
        sim.execute(cmd)
        self.assertIn(relative.uid,sim.state.discovered_npcs)
        self.assertNotIn(relative.uid,sim.state.introduced_npcs)
        self.assertIn(relative.name,sim.state.player_rumors[-1])
        self.assertFalse(sim.combat_active())

    def test_esc_back_from_loot_and_execution_restores_selection_and_costs_nothing(self):
        sim,foe = self.sim,self.foe
        self.jab(2)
        nav = NavigationStack(RouteState("previous","Earlier",4,2))
        saved = nav.snapshot()
        before = sim.state.to_dict()
        term = Menu("DOWN","\r","ESC","END","\r","ESC","ESC")
        self.assertIsNone(aftermath_menu.choose(term,sim,foe,nav))
        self.assertEqual(saved,nav.snapshot())
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual(term.frames[3][2],1)
        self.assertEqual(term.frames[-1][2],3)
        self.assertTrue(any("confirm" in keys for _,keys,_ in term.frames))

    def test_real_context_action_reopens_ko_menu_and_never_talks_to_a_sleeper(self):
        from worldseed import app
        sim,foe = self.sim,self.foe
        self.jab(2)
        term = Menu("pick:release")
        with patch.object(app,"_select",return_value="resolve_npc") as select:
            app._world_context_menu(self.ctx,term,WorldPos(10,9,0))
        rows = dict(select.call_args.args[2])
        self.assertIn("resolve_npc",rows)
        self.assertFalse({"talk_npc","confront"} & set(rows))
        self.assertFalse(aftermath.fallen(sim,foe))

    def test_immediate_post_knockout_menu_can_release_without_another_attack(self):
        sim,foe = self.sim,self.foe
        foe.hp = 2
        sim.turn = next(turn for turn in range(1,100) if PCG32(derive_seed(
            sim.seed,"tactical-strike",turn,foe.uid,"","Jab","chest","Normal")).randbelow(100)<10)
        before = sim.turn
        term = Menu("pick:release")
        term.reduced_motion = True
        with patch.object(encounter_panel,"_show",side_effect=[("UI_ACTION:strike",None,None),("ESC",None,None)]):
            encounter_panel.panel(self.ctx,term,foe.uid)
        self.assertIn("release",term.frames[0][1])
        self.assertEqual(sim.turn,before+2)
        self.assertEqual(foe.hp,1)
        self.assertFalse(aftermath.fallen(sim,foe))
        self.assertFalse(sim.combat_active())

    def test_panel_terms_acceptance_is_not_an_extra_strike(self):
        sim,foe = self.sim,self.foe
        self.jab(30)
        hp = foe.hp
        term = Menu("pick:accept_goods")
        with patch.object(encounter_panel,"_show",side_effect=[("UI_ACTION:terms",None,None),("ESC",None,None)]):
            encounter_panel.panel(self.ctx,term,foe.uid)
        self.assertFalse(sim.combat_active())
        self.assertEqual(foe.hp,hp)
        self.assertGreater(self.inv.count("core:copper_coin"),0)

    def test_group_reasons_and_party_loyalty(self):
        sim,foe = self.sim,self.foe
        relative = self.actor("kin",9,10)
        relative.parents = [foe.uid]
        sim.state.player_party = [relative.uid]
        helper = self.actor("coworker",10,10)
        helper.workplace_id = foe.workplace_id = "shared-shop"
        friend = self.actor("friend",9,8)
        friend.relationships[foe.uid] = {"affection":50}
        self.jab(100)
        self.assertNotIn(relative.uid,sim.state.player_party)
        self.assertEqual(set(sim.state.tactical_support),{"kin","friend","coworker"})
        self.assertEqual(assault_response.connection(relative,foe),"family")
        self.assertTrue(party.reserved(sim.state,helper.uid,sim.clock.minute))
        self.assertTrue(any(fx.get("attacker")==relative.uid for fx in sim.visual_effects))

    def test_guards_and_faction_move_once_promote_when_victim_falls_and_persist(self):
        sim,foe = self.sim,self.foe
        guard = self.actor("watch",11,10,"guard")
        ally = self.actor("sentry",12,9)
        ally.faction_id = foe.faction_id = "village"
        self.actor("neutral",11,8)
        self.jab(2)
        self.assertTrue(aftermath.fallen(sim,foe))
        self.assertEqual(assault_response.opponents(sim.state),(guard.uid,ally.uid))
        self.assertTrue(sim.combat_active())
        self.assertEqual(abs(guard.x-11)+abs(guard.y-10),1)
        self.assertEqual(abs(ally.x-12)+abs(ally.y-9),1)
        self.assertEqual({x.uid for x in encounter.targets(sim)},{guard.uid,ally.uid})
        self.assertNotEqual((guard.x,guard.y),(ally.x,ally.y))
        raw = sim.state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.tactical_support,[ally.uid])
        self.assertEqual(LivingWorldState.from_dict({}).tactical_support,[])
        self.db.save_state(turn=sim.turn,tile_deltas={},player_id=1,
                           position=sim.player_pos,inventory=self.inv.items,sim_state=raw)
        self.assertFalse(self.db.verify())
        for support in ([guard.uid],["lost"],[ally.uid,ally.uid],["a","b","c","d"]):
            self.assertIn("invalid combat reinforcements",validate_sim_state(dict(raw,tactical_support=support)))

    def test_reinforcements_are_bounded_and_only_bargain_for_themselves(self):
        sim = self.sim
        for i,(x,y) in enumerate(((10,10),(9,10),(11,10),(10,8),(11,9))):
            self.actor(f"guard:{i}",x,y,"guard")
        self.jab(100)
        self.assertEqual(len(sim.state.tactical_support),assault_response.MAX_SUPPORT)
        aid = next(sim.state.npcs[uid] for uid in sim.state.tactical_support
                   if party._distance(sim.state.npcs[uid],sim.player_pos)<=1)
        aid.hp = 12
        sim.execute(TacticalCommand(1,aid.uid,"release"))
        self.assertNotIn(aid.uid,assault_response.opponents(sim.state))
        self.assertEqual(sim.state.tactical_foe,self.foe.uid)
        self.assertTrue(sim.combat_active())

    def test_companions_suspend_a_focus_attack_on_surrender(self):
        sim,foe = self.sim,self.foe
        companion = self.actor("companion",10,10)
        sim.state.player_party = [companion.uid]
        party.command(sim,"focus",foe)
        self.jab(31)
        self.assertTrue(aftermath.yielding(sim,foe))
        self.assertEqual(sim.state.party_order,"parley")
        self.assertFalse(any(fx.get("ally")==companion.uid for fx in sim.visual_effects))

    def test_retreat_is_still_available_while_opponent_yields(self):
        sim,foe = self.sim,self.foe
        ally = self.actor("companion",10,10)
        sim.state.player_party = [ally.uid]
        self.jab(31)
        self.assertTrue(aftermath.yielding(sim,foe))
        sim.execute(self.request("retreat"))
        self.assertEqual(sim.state.party_order,"retreat")
        self.assertEqual(party._distance(ally,foe),2)

    def test_expired_knockout_will_not_honor_a_stale_confirmation(self):
        sim = self.sim
        self.jab(2)
        cmd = aftermath_menu.choose(Menu("pick:finish","pick:confirm"),sim,self.foe)
        sim.clock.minute = sim.state.combat_recovery[self.foe.uid]
        self.refuse(cmd)
        self.assertTrue(self.foe.alive)

    def test_right_click_escape_returns_to_parent_and_spends_no_time(self):
        from worldseed import app
        sim = self.sim
        self.jab(2)
        before = sim.state.to_dict()
        with patch.object(app,"_select",side_effect=["resolve_npc",None]) as select:
            app._world_context_menu(self.ctx,Menu("ESC"),WorldPos(10,9,0))
        self.assertEqual(select.call_count,2)
        self.assertEqual(before,sim.state.to_dict())

    def test_out_of_view_injured_minor_and_wall_do_not_spawn_backup(self):
        sim,foe = self.sim,self.foe
        injured = self.actor("hurt",10,10,"guard",hp=20)
        self.actor("child",11,9,"guard").age=14
        hidden = self.actor("hidden",11,10,"guard")
        sim.visible_tiles_set.discard(pos_key(hidden.x,hidden.y,0))
        asleep = self.actor("down",9,10,"guard")
        sim.state.combat_recovery[asleep.uid] = sim.clock.minute+10
        blocked = self.actor("wall",8,9,"guard")
        real = sim.stealth.visible_from
        def wall(origin,*args,**kwargs):
            return False if origin.x==blocked.x else real(origin,*args,**kwargs)
        with patch.object(sim.stealth,"visible_from",side_effect=wall):
            self.jab(100)
        self.assertEqual(assault_response.opponents(sim.state),(foe.uid,))
        self.assertEqual(injured.hp,20)
        self.assertEqual((blocked.x,blocked.y),(8,9))
