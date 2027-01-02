"""Command-level tactical exchanges against residents and wildlife."""
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import DodgeCommand, TacticalCommand
from worldseed.systems import encounter, fighting, trauma
from worldseed.systems.state import CreatureState, LivingWorldState, NPCState, pos_key


class TacticalEncounterTests(TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.sim._ensure_nearby_world = lambda *args, **kwargs: None
        self.vit = self.sim.entities.get(1, Vitals)
        self.inv = self.sim.entities.get(1, Inventory)
        self.inv.add("core:iron_sword", 1)
        self.sim.state.player_readied_weapon = "core:iron_sword"
        self.inv.add("core:short_bow", 1)

    def resident(self, x=10, hp=100):
        npc = NPCState("npc:duelist", "Iris", 30, "hunter", [], x, 9, 0, "", "", hp=hp)
        self.sim.state.npcs[npc.uid] = npc
        self.sim.npcs.rebuild_spatial_index()
        self.sim.visible_tiles_set.add(pos_key(x,9,0))
        return npc

    def test_surrender_and_advantage_parley(self):
        sim = self.sim
        foe = self.resident(hp=60)
        for verb in ('parley', 'surrender'):
            sim.state.tactical_foe = foe.uid
            self.assertTrue(encounter.upper_hand(sim, foe))
            sim.execute(TacticalCommand(1, foe.uid, verb))
            self.assertFalse(sim.state.tactical_foe)
            self.assertEqual(foe.hp, 60)

    def bear(self, x=10, hp=100):
        bear = CreatureState("bear:local","core:brown_bear",x,9,0,hp,behavior="pursue",alertness=100)
        self.sim.state.creatures[bear.uid] = bear
        self.sim.visible_tiles_set.add(pos_key(x,9,0))
        self.sim._refresh_combat_candidates()
        return bear

    def hit(self, target, *, lethal=False):
        """Pick a deterministic low attack roll without replacing the resolver."""
        sim = self.sim
        part = fighting.anatomy(sim,target)[0] if isinstance(target, CreatureState) else "chest"
        cmd = TacticalCommand(1,target.uid,weapon_id="core:iron_sword" if lethal else "",
                              move="Swipe" if lethal else "Jab", part=part)
        for turn in range(1,100):
            seed = derive_seed(sim.seed,"tactical-strike",turn,target.uid,cmd.weapon_id,cmd.move,part,cmd.style)
            if PCG32(seed).randbelow(100) < 10:
                sim.turn = turn
                sim.execute(cmd)
                return
        self.fail("No low roll in the bounded fixture")

    def refuse(self, command):
        sim = self.sim
        def snapshot():
            return (sim.turn,sim.clock.minute,sim.player_pos,self.vit.stamina,self.vit.hp,
                    dict(self.inv.items),sim.state.to_dict(),len(sim.visual_effects))
        before = snapshot()
        sim.execute(command)
        self.assertEqual(before,snapshot())
        self.assertTrue(sim.log)

    def test_forecasts_are_observational_and_model_coverage_tempo_and_precision(self):
        sim = self.sim
        npc = self.resident()
        weapon = sim.registry.items["core:iron_sword"]
        before = sim.state.to_dict()
        self.assertIn(weapon.id, fighting.weapons(sim))
        self.assertIn("", fighting.weapons(sim))
        swipe = next(move for move in fighting.moves(sim,weapon) if move.name=="Swipe")
        def quote(part="chest", style="Normal"):
            return fighting.forecast(sim,npc,weapon,swipe,part,style)
        plain = quote()
        self.assertGreater(quote(style="Precise").hit,plain.hit)
        self.assertGreater(quote(style="Precise").delay,plain.delay)
        self.assertGreater(quote(style="Aggressive").stamina,plain.stamina)
        self.assertGreater(quote(style="Aggressive").damage,plain.damage)
        self.assertLess(quote("head").hit,plain.hit)
        self.assertEqual(before,sim.state.to_dict())
        npc.equipment["torso"] = "core:hardened_leather_cuirass"
        npc.inventory["core:hardened_leather_cuirass"] = 1
        self.assertGreater(quote().armor,0)
        self.assertEqual(quote("head").armor,0)
        self.assertLess(quote().damage,plain.damage)
        sim.state.tactical_tempo = 99
        self.assertEqual(quote().ticks,2)

    def test_tactics_menu_focus_cycles_three_foes_and_esc_is_free(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        from worldseed.ui import encounter_panel as ui
        sim=self.sim
        bear=self.bear(x=13)
        for x in (11,12):
            other=CreatureState(f'bear:{x}','core:brown_bear',x,9,0,50,behavior='pursue')
            sim.state.creatures[other.uid]=other
            sim.visible_tiles_set.add(pos_key(x,9,0))
        sim._refresh_combat_candidates()
        before=sim.state.to_dict()
        selection=ui.Selection(bear.uid)
        reached=set()
        for _ in range(3):
            data=selection.resolve(sim)
            reached.add(data[0].uid)
            self.assertIsNone(ui._resolve(sim,selection,data,'next'))
        self.assertEqual(len(reached),3)
        live=SimpleNamespace(clock=SimpleNamespace(pause_realtime=nullcontext),refresh=lambda:None)
        tokens=['UI_ACTION:part:head','UI_ACTION:style:Precise','UI_ACTION:move:Stab','ESC']
        with patch.object(ui,'_show',side_effect=[(key,None,None) for key in tokens]) as draw:
            ui.panel(SimpleNamespace(sim=sim),SimpleNamespace(_live_panels=live),bear.uid)
            chosen=draw.call_args.args[2]
            self.assertEqual((chosen.part,chosen.move,chosen.style),('head','Stab','Precise'))
        self.assertEqual(before,sim.state.to_dict())
        sim.visible_tiles_set.clear()
        self.assertIsNone(selection.resolve(sim))
        self.assertEqual(ui._resolve(sim,selection,None,'.').minutes,1)

    def test_tempo_and_stamina_pay_once_across_two_live_responses(self):
        sim = self.sim
        target = self.resident()
        sim.state.tactical_tempo = 85
        move = next(m for m in fighting.moves(sim,None) if m.name=="Heel kick")
        quote = fighting.forecast(sim,target,None,move,"chest","Normal")
        self.assertEqual(quote.ticks,2)
        before = (sim.turn,sim.clock.minute,self.vit.stamina)
        with patch.object(encounter, "respond", wraps=encounter.respond) as response:
            sim.execute(TacticalCommand(1,target.uid,move=move.name))
        self.assertEqual(response.call_count,quote.ticks)
        self.assertEqual((sim.turn-before[0], sim.clock.minute-before[1]),(2,2))
        self.assertEqual(sim.state.tactical_tempo,(85+quote.delay)%100)
        self.assertEqual(self.vit.stamina,before[2]-quote.stamina)
        self.assertEqual(sim.state.tactical_foe,target.uid)
        self.assertEqual(target.relationships["player"]["trust"],-20)
        self.assertTrue(sim.combat_active())

    def test_invalid_actions_cannot_provoke_charge_or_consume_equipment(self):
        sim = self.sim
        foe = self.resident()
        for kwargs in (dict(move="Invented"),dict(style="Unreal"),dict(part="wing"),
                       dict(weapon_id="core:stone_axe",move="Chop"),dict(verb="advance"),
                       dict(verb="focus"),dict(verb="unknown")):
            with self.subTest(request=kwargs):
                self.refuse(TacticalCommand(1,foe.uid,**kwargs))
        self.refuse(TacticalCommand(1,"missing"))
        cmd = TacticalCommand(1,foe.uid)
        with patch.object(sim,"_visible_from",return_value=False):
            self.refuse(cmd)
        self.vit.stamina = 0
        self.refuse(cmd)
        self.vit.stamina = 100
        sim.visible_tiles_set.clear()
        self.refuse(cmd)
        self.assertFalse(sim.combat_active())

    def test_advance_costs_one_actual_step_and_refuses_blocked_route(self):
        sim = self.sim
        target = self.resident(x=12)
        self.refuse(TacticalCommand(1,target.uid))
        command = TacticalCommand(1,target.uid,"advance")
        with patch.object(sim.property_security,"blocks_player",return_value=True):
            self.refuse(command)
        before = sim.player_pos
        sim.execute(command)
        self.assertEqual(sim.player_pos,before.moved(1,0))
        self.assertEqual(fighting.distance(sim,target),2)
        self.assertEqual(sim.turn,1)
        sim.execute(TacticalCommand(1,target.uid,"withdraw"))
        self.assertEqual(fighting.distance(sim,target),3)
        self.assertEqual(sim.turn,2)

    def test_bow_needs_ammo_then_commits_one_projectile(self):
        sim = self.sim
        foe = self.resident(x=12)
        weapon = sim.registry.items["core:short_bow"]
        sim.state.player_readied_weapon = "core:short_bow"
        shot = next(m for m in fighting.moves(sim,weapon) if m.projectile)
        cmd = TacticalCommand(1,foe.uid,weapon_id=weapon.id,move=shot.name)
        self.refuse(cmd)
        self.assertIn("ammunition",sim.log[-1].message)
        self.inv.add(weapon.ammo_item,2)
        sim.state.player_equipment["offhand"] = "core:wood_round_shield"
        self.refuse(cmd)
        self.assertIn("offhand",sim.log[-1].message)
        sim.state.player_equipment.clear()
        sim.execute(cmd)
        self.assertEqual(self.inv.count(weapon.ammo_item),1)
        self.assertEqual(sim.state.player_readied_weapon,weapon.id)
        self.assertTrue(sim.combat_active())
        self.assertEqual(foe.x,11)

    def test_javelin_melee_reach_differs_from_throw_and_conserves_one_shaft(self):
        sim = self.sim
        bear = self.bear(x=13)
        weapon = sim.registry.items["core:wooden_spear"]
        self.inv.add(weapon.id,1)
        sim.state.player_readied_weapon = "core:wooden_spear"
        part = fighting.anatomy(sim,bear)[0]
        moves = {move.name:move for move in fighting.moves(sim,weapon)}
        strike = fighting.forecast(sim,bear,weapon,moves["Lunge"],part,"Normal")
        shot = fighting.forecast(sim,bear,weapon,moves["Throw"],part,"Normal")
        self.assertLess(strike.reach,4)
        self.assertGreaterEqual(shot.reach,4)
        self.refuse(TacticalCommand(1,bear.uid,weapon_id=weapon.id,move="Lunge",part=part))
        sim.execute(TacticalCommand(1,bear.uid,weapon_id=weapon.id,move="Throw",part=part))
        self.assertEqual(self.inv.count(weapon.id),0)
        self.assertFalse(sim.state.player_readied_weapon)
        carried = sum(row["item_id"] == weapon.id for row in bear.embedded_projectiles)
        dropped = sum(pile.items.get(weapon.id,0) for pile in sim.state.ground_piles.values())
        self.assertEqual(carried+dropped,1)

    def test_targets_prefer_selected_visible_foe_and_hide_unseen_wildlife(self):
        sim = self.sim
        foe = self.resident()
        foe.occupation = "guard"
        sim.state.tactical_foe = foe.uid
        bear = self.bear(x=12)
        before = sim.state.to_dict()
        self.assertEqual(encounter.targets(sim,bear.uid),[bear,foe])
        self.assertEqual(encounter.targets(sim,foe.uid),[foe,bear])
        self.assertNotIn(foe.name,encounter.intent_name(sim,foe))
        self.assertEqual(before,sim.state.to_dict())
        sim.visible_tiles_set.discard(pos_key(bear.x,bear.y,bear.z))
        self.assertEqual(encounter.targets(sim,bear.uid),[foe])

    def test_resident_counter_can_knock_player_out_and_interrupt_commands(self):
        self.check_player_knockout(2)

    def test_controlled_counter_at_one_hp_still_records_a_real_blackout(self):
        self.assertFalse(self.sim.state.player_wounds)
        self.check_player_knockout(1)
        raw = self.sim.state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        loaded = LivingWorldState.from_dict(raw)
        self.assertGreater(trauma.blackout(loaded.player_wounds,loaded.clock_minute),0)

    def check_player_knockout(self, hp):
        sim = self.sim
        foe = self.resident()
        foe.occupation = "guard"
        sim.state.tactical_foe = foe.uid
        self.assertTrue(encounter.npc_move(sim,foe)[1].stun)
        self.vit.hp = hp
        sim.turn = next(t for t in range(50)
                        if PCG32(derive_seed(sim.seed,"resident-counter",t,foe.uid)).randbelow(100)<10)
        encounter.respond(sim,self.vit)
        self.assertEqual(self.vit.hp,1)
        self.assertFalse(sim.combat_active())
        self.assertGreater(trauma.blackout(sim.state.player_wounds,sim.clock.minute),0)
        self.refuse(TacticalCommand(1,foe.uid))
        self.assertIn("Unconscious",sim.log[-1].message)

    def test_bear_ko_suppresses_reactions_survives_save_and_expires(self):
        sim = self.sim
        bear = self.bear(hp=1)
        self.assertIn(bear,encounter.targets(sim))
        before = self.vit.hp
        self.hit(bear)
        self.assertEqual(bear.hp,1)
        self.assertEqual(self.vit.hp,before)
        self.assertEqual(bear.behavior,"unconscious")
        self.assertFalse(sim.combat_active())
        self.assertNotIn(bear,encounter.targets(sim,bear.uid))
        self.assertFalse(sim.state.carcasses)
        raw = sim.state.to_dict()
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.combat_recovery,sim.state.combat_recovery)
        until = restored.combat_recovery[bear.uid]
        sim.clock.minute = until-1
        encounter.wake(sim)
        self.assertTrue(encounter.recovering(sim,bear))
        sim.clock.minute = until
        encounter.wake(sim)
        self.assertEqual(bear.behavior,"calm")
        self.assertNotIn(bear.uid,sim.state.combat_recovery)

    def test_sword_kill_creates_exactly_one_carcass(self):
        sim = self.sim
        bear = self.bear(hp=1)
        self.hit(bear,lethal=True)
        self.assertNotIn(bear.uid,sim.state.creatures)
        self.assertEqual(len(sim.state.carcasses),1)
        self.assertFalse(sim.combat_active())
        self.refuse(TacticalCommand(1,bear.uid))
        self.assertEqual(len(sim.state.carcasses),1)

    def test_human_jab_knocks_out_without_killing_or_revealing_identity(self):
        sim = self.sim
        foe = self.resident(hp=2)
        self.assertEqual(encounter.label(sim,foe),"Stranger")
        self.hit(foe)
        self.assertTrue(foe.alive)
        self.assertEqual(foe.hp,1)
        self.assertTrue(encounter.recovering(sim,foe))
        self.assertFalse(sim.state.tactical_foe)
        self.assertFalse(sim.state.graves)
        self.assertFalse(sim.combat_active())
        self.refuse(TacticalCommand(1,foe.uid))

    def test_human_lethal_hit_records_death_and_ends_threat(self):
        sim = self.sim
        foe = self.resident(hp=1)
        self.hit(foe,lethal=True)
        self.assertFalse(foe.alive)
        self.assertIn("grave:"+foe.uid,sim.state.graves)
        self.assertNotIn(foe.uid,sim.state.combat_recovery)
        self.assertFalse(sim.combat_active())

    def test_dodge_is_only_active_for_the_committed_exchange(self):
        sim = self.sim
        foe = self.resident()
        sim.state.tactical_foe = foe.uid
        modes = []
        original = encounter.respond
        def observe(engine, vitals):
            modes.append(engine.state.player_defense_mode)
            original(engine,vitals)
        before = self.vit.stamina
        with patch.object(encounter,"respond",side_effect=observe):
            sim.execute(DodgeCommand(1))
        self.assertEqual(modes,["dodge"])
        self.assertLessEqual(self.vit.stamina,before-4)
        self.assertFalse(sim.state.player_defense_mode)
        self.assertEqual(sim.state.player_defense_quality,0)

    def test_parley_success_and_failure_and_saved_encounter(self):
        sim = self.sim
        foe = self.resident()
        sim.state.tactical_foe = foe.uid
        sim.state.tactical_tempo = 23
        raw = sim.state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        reloaded = LivingWorldState.from_dict(raw)
        self.assertEqual((reloaded.tactical_foe,reloaded.tactical_tempo),(foe.uid,23))
        self.db.save_state(turn=0,tile_deltas={},player_id=1,position=sim.player_pos,
                           inventory=dict(self.inv.items),sim_state=raw)
        self.assertFalse(self.db.verify())
        self.assertIn("invalid combat state",validate_sim_state(dict(raw,tactical_tempo=100)))
        self.assertIn("invalid combat recovery times",validate_sim_state(dict(raw,combat_recovery={foe.uid:-1})))
        odds = encounter.parley_chance(sim,foe)
        foe.relationships["player"] = {"trust":30}
        self.assertGreater(encounter.parley_chance(sim,foe),odds)
        for success in (False,True):
            odds = encounter.parley_chance(sim,foe)
            sim.turn = next(t for t in range(sim.turn,sim.turn+50)
                            if (hash_u64(sim.seed,"combat-parley",t,foe.uid)%100 < odds)==success)
            sim.execute(TacticalCommand(1,foe.uid,"parley"))
            self.assertEqual(sim.combat_active(),not success)
        self.assertEqual(sim.state.tactical_tempo,0)
