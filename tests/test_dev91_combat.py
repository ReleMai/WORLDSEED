"""Real exchanges through the knockout, wake, death and recovery paths."""
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev86_responses import Menu
from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ProcessCarcassCommand, TacticalCommand
from worldseed.systems import aftermath, encounter, remains
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.state import CreatureState, LivingWorldState, NPCState, pos_key
from worldseed.ui import combat_result, encounter_panel


class AfterFightTests(TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        sim = self.sim
        sim._ensure_nearby_world = lambda *args, **kwargs: None
        self.inv = sim.entities.get(1, Inventory)
        self.ctx = NS(sim=sim, registry=sim.registry, entities=sim.entities, player_id=1)
        self.cell = WorldPos(10,9,0)
        sim.visible_tiles_set.add(pos_key(10,9,0))

    def knock_out(self, kind="briar_wight"):
        sim=self.sim
        if kind=="person":
            actor=NPCState("person","Morgan",26,"smith",[],10,9,0,"","",hp=2,wealth=12,
                           inventory={"core:stone_knife":1},equipment={"hand":"core:stone_knife"})
            sim.state.npcs[actor.uid]=actor
            sim.npcs.rebuild_spatial_index()
            part="chest"
        else:
            actor=CreatureState("wild","core:"+kind,10,9,0,2,behavior="pursue")
            sim.state.creatures[actor.uid]=actor
            sim._refresh_combat_candidates()
            part="torso"
        sim.turn=next(i for i in range(1,100) if PCG32(derive_seed(
            sim.seed,"tactical-strike",i,actor.uid,"","Jab",part,"Normal")).randbelow(100)<10)
        sim.execute(TacticalCommand(1,actor.uid,part=part))
        self.assertTrue(aftermath.fallen(sim,actor))
        self.assertFalse(sim.combat_active())
        return actor

    def context(self):
        rows, _ = app._world_context_menu(self.ctx,Menu(),self.cell,preview=True)
        return dict(rows)

    def test_monster_menu_keeps_body_after_kill_and_reload_then_yields_once(self):
        target=self.knock_out()
        sim=self.sim
        actions=self.context()
        for key in ("finish","again","loot","wait"):
            self.assertIn("body:wild:"+key,actions)
        receipts = []
        sim._gathered_callback = lambda cmd, events: receipts.append(events)
        term=Menu("pick:finish","pick:confirm","pick:salvage","ESC")
        encounter_panel.panel(self.ctx,term,target.uid)
        self.assertNotIn(target.uid,sim.state.creatures)
        self.assertNotIn(target.uid,sim.state.combat_recovery)
        body,=sim.state.carcasses.values()
        self.assertTrue(body.butchered)
        self.assertEqual(body.source_uid,target.uid)
        self.assertEqual(self.inv.count("core:resin_lumps"),1)
        self.assertEqual(self.inv.count("core:wood_pieces"),2)
        for action in ("salvage","butcher","skin"):
            sim.execute(ProcessCarcassCommand(1,body.uid,action))
        self.assertEqual(self.inv.count("core:resin_lumps"),1)
        self.assertEqual(self.inv.count("core:raw_game_meat"),0)
        items, = receipts
        self.assertEqual({e.item_id: e.amount for e in items}, {'core:resin_lumps': 1, 'core:wood_pieces': 2})
        self.assertIn(f"body:{body.uid}:open",self.context())
        restored=LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(restored.carcasses[body.uid],body)
        sim.processing.decay(body.killed_minute+1439)
        self.assertIn(body.uid,sim.state.carcasses)
        sim.processing.decay(body.killed_minute+1440)
        self.assertNotIn(body.uid,sim.state.carcasses)

    def test_butchering_prompt_opens_pack_and_returns_to_same_body(self):
        from worldseed.systems.state import CarcassState
        from worldseed.ui.session import NavigationStack, RouteState
        sim = self.sim
        body = CarcassState("body", "core:pronghorn", 10, 9, 0, sim.clock.minute)
        sim.state.carcasses[body.uid] = body
        self.inv.items.clear()
        self.inv.add("core:stone_knife", 1)
        term = Menu("i", "UI_ACTION:use", "ESC", "pick:butcher", "ESC")
        term.mouse_ui = True
        term.present_feature_menu = lambda _, *a, **kw: term.present_menu(*a, **kw)
        nav = NavigationStack(RouteState("parent", "Combat", selected=2))
        combat_result.review(self.ctx,term,body,nav,initial="butcher")
        self.assertTrue(body.butchered)
        self.assertEqual(sim.state.player_readied_weapon,"core:stone_knife")
        self.assertGreater(self.inv.count("core:raw_game_meat"),0)
        self.assertEqual((nav.depth,nav.current.selected),(1,2))
        self.assertEqual(sum("butcher" in rows for _,rows,_ in term.frames),2)
        self.assertIn("debone",term.frames[-1][1])

    def test_unconscious_animal_can_be_attacked_again_and_meat_processed(self):
        target=self.knock_out("brown_bear")
        sim=self.sim
        self.inv.add("core:stone_knife",1)
        sim.state.player_readied_weapon="core:stone_knife"
        term=Menu("pick:again","ESC")
        term.reduced_motion=True
        with patch.object(encounter_panel,"_show",return_value=("UI_ACTION:strike",None,None)):
            encounter_panel.panel(self.ctx,term,target.uid)
        body,=sim.state.carcasses.values()
        rows=self.context()
        self.assertIn(f"body:{body.uid}:butcher",rows)
        self.assertIn(f"body:{body.uid}:skin",rows)
        self.sim.execute(ProcessCarcassCommand(1,body.uid,"butcher"))
        self.assertTrue(body.butchered)
        self.assertGreater(self.inv.count("core:raw_game_meat"),0)

    def test_throwables_stay_on_exact_body_and_can_only_be_recovered_once(self):
        target=self.knock_out("ash_hound")
        target.embedded_projectiles=[{"item_id":"core:wood_arrow"}]
        sim=self.sim
        sim.execute(TacticalCommand(1,target.uid,"finish"))
        body,=sim.state.carcasses.values()
        self.assertEqual(body.embedded_items,{"core:wood_arrow":1})
        for _ in range(2):
            sim.execute(ProcessCarcassCommand(1,body.uid,"recover"))
        self.assertEqual(self.inv.count("core:wood_arrow"),1)
        sim.execute(ProcessCarcassCommand(1,body.uid,"salvage"))
        self.assertEqual(self.inv.count("core:coal"),2)

    def test_talk_to_knocked_out_person_stays_in_loot_after_each_stack(self):
        person = self.knock_out("person")
        knife, purse = aftermath.belongings(self.sim,person)
        menu = Menu("pick:loot","pick:"+knife.token,"pick:"+purse.token,"ESC","ESC")
        app._aftermath_action(self.ctx,menu,person)
        self.assertEqual(menu.frames[2][1],["all",purse.token])
        self.assertEqual(menu.frames[3][1],["back"])
        self.assertEqual(self.inv.count("core:stone_knife"),1)
        self.assertEqual(person.wealth,0)

    def test_dead_person_multi_select_keeps_the_remaining_loot_open(self):
        person = self.knock_out("person")
        self.sim.execute(TacticalCommand(1,person.uid,"finish"))
        knife, purse = aftermath.belongings(self.sim,person)
        menu = Menu("pick:"+knife.token,"pick:selected","pick:all","ESC","ESC")
        app._body_action(self.ctx,menu,person,"loot",None)
        self.assertEqual(menu.frames[2][1],["all",purse.token])
        self.assertEqual(menu.frames[3][1],["back"])
        self.assertEqual(self.inv.count("core:stone_knife"),1)
        self.assertEqual(person.wealth,0)

    def test_ground_person_keeps_purse_equipment_and_identity_until_looted(self):
        person=self.knock_out("person")
        sim=self.sim
        sim.execute(TacticalCommand(1,person.uid,"finish"))
        self.assertEqual([person],list(remains.at(sim,self.cell)))
        self.assertIn("body:person:loot",self.context())
        self.assertNotIn("Morgan",str(self.context()))
        before = self.inv.count("core:copper_coin")
        for lot in aftermath.belongings(sim,person):
            for _ in range(2):
                sim.execute(TacticalCommand(1,person.uid,"loot_body",exchange_id=lot.token))
        self.assertFalse(person.equipment)
        self.assertFalse(person.inventory)
        self.assertEqual(self.inv.count("core:stone_knife"),1)
        self.assertEqual(self.inv.count("core:copper_coin"),before+12)
        self.assertEqual(person.wealth,0)
        raw=sim.state.to_dict()
        self.assertEqual([],validate_sim_state(raw))
        restored=LivingWorldState.from_dict(raw)
        self.assertEqual(sim.state.graves,restored.graves)
        sim.clock.minute+=48*60
        self.assertFalse(list(remains.at(sim,self.cell)))
        self.assertIn("grave:person",sim.state.graves)

    def test_ko_actions_do_not_apply_to_awake_or_hidden_replacements(self):
        sim=self.sim
        target=self.knock_out()
        before=deepcopy(sim.state.to_dict())
        turn=sim.turn
        encounter_panel.panel(self.ctx,Menu("pick:finish","ESC","ESC"),target.uid)
        self.assertEqual(sim.state.to_dict(),before)
        sim.visible_tiles_set.discard(pos_key(10,9,0))
        sim.execute(TacticalCommand(1,target.uid,"finish"))
        self.assertEqual(sim.turn,turn)
        sim.visible_tiles_set.add(pos_key(10,9,0))
        sim.clock.minute=sim.state.combat_recovery[target.uid]
        encounter.wake(sim)
        sim.execute(TacticalCommand(1,target.uid,"strike_fallen",part="torso"))
        self.assertEqual(sim.turn,turn)
        self.assertNotIn("body:wild:again",self.context())

    def test_looting_monster_during_a_second_attack_costs_one_beat(self):
        sim = self.sim
        target = self.knock_out()
        sim.execute(TacticalCommand(1,target.uid,"finish"))
        body, = sim.state.carcasses.values()
        other = CreatureState("new","core:brown_bear",9,10,0,55,behavior="pursue",alertness=100)
        sim.state.creatures[other.uid]=other
        sim.visible_tiles_set.add(pos_key(9,10,0))
        sim._refresh_combat_candidates()
        self.assertTrue(sim.combat_active())
        before = sim.clock.minute
        sim.execute(ProcessCarcassCommand(1,body.uid,"salvage"))
        self.assertEqual(self.inv.count("core:resin_lumps"),1)
        self.assertEqual(sim.clock.minute,before+1)
        sim.execute(ProcessCarcassCommand(1,body.uid,"salvage"))
        self.assertEqual(sim.clock.minute,before+1)
        self.assertEqual(self.inv.count("core:resin_lumps"),1)

    def test_down_animal_loot_never_duplicates_an_arrow_on_death(self):
        target=self.knock_out("brown_bear")
        target.embedded_projectiles=[{"item_id":"core:wood_arrow"}]
        term=Menu("pick:loot","pick:finish","pick:confirm","ESC")
        encounter_panel.panel(self.ctx,term,target.uid)
        self.assertEqual(self.inv.count("core:wood_arrow"),1)
        self.assertFalse(next(iter(self.sim.state.carcasses.values())).embedded_items)

    def test_wait_for_a_person_to_wake_then_speak(self):
        target=self.knock_out("person")
        until=self.sim.state.combat_recovery[target.uid]
        with patch.object(app,"_talk_action",return_value="Talking") as talk:
            outcome=encounter_panel.panel(self.ctx,Menu("pick:wait"),target.uid)
        self.assertGreaterEqual(self.sim.clock.minute,until)
        self.assertFalse(aftermath.fallen(self.sim,target))
        self.assertEqual(outcome,"Talking")
        self.assertEqual(talk.call_args.args[-1],target.uid)

    def test_local_indoor_body_cannot_be_reached_from_outdoor_anchor_or_through_wall(self):
        sim=self.sim
        target=self.knock_out("person")
        plan=InteriorPlan("hall","building","door",10,9,0,5000,4000)
        sim.state.interiors[plan.uid]=plan
        sim.interiors._put_actor("player",InteriorActor("hall",1000,1000))
        sim.interiors._put_actor(target.uid,InteriorActor("hall",2000,1000))
        self.assertTrue(remains.reachable(sim,target))
        sim.execute(TacticalCommand(1,target.uid,"finish"))
        self.assertFalse(target.alive)
        _, location = next(remains.floor_bodies(sim,plan))
        self.assertEqual((2000,1000),remains.coordinates(location))
        plan.walls.append(InteriorRect(1440,0,100,3000))
        self.assertFalse(remains.reachable(sim,target))
        sim.interiors._remove_actor("player")
        self.assertFalse(remains.reachable(sim,target))
        self.assertEqual([],list(remains.at(sim,self.cell)))
