"""Outdoor threat responses use real actor buckets, sight, steps and wounds."""
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import beast_alarm, party
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import (
    CreatureState, FactionState, LivingWorldState, NPCState, SettlementState, pos_key,
)


class BeastAlarmTests(TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        sim = self.sim
        sim.turn = 3
        sim._ensure_nearby_world = lambda *args, **kwargs: None
        sim.state.settlements['town'] = SettlementState(
            'town','Ash',0,0,9,9,25,'c','f','league',founding_population=25,founding_prosperity=40)
        sim.state.factions['league'] = FactionState('league','League','c')
        self.dog = CreatureState('creature:ruff','core:ash_hound',10,9,0,80,
                                 behavior='pursue',alertness=100)
        sim.state.creatures[self.dog.uid] = self.dog
        sim.visible_tiles_set.add(pos_key(10,9,0))
        sim._refresh_combat_candidates()

    def resident(self, role, x, y, hp=100):
        uid = 'npc:' + role
        actor = NPCState(uid,role.title(),32,role,[],x,y,0,'town','',hp=hp)
        self.sim.state.npcs[uid] = actor
        self.sim.npcs.rebuild_spatial_index()
        self.sim.visible_tiles_set.add(pos_key(x,y,0))
        return actor

    def wall(self, x, y):
        chunk = self.sim.world.cache.peek(ChunkKey(0,0,0))
        chunk.set(x,y,self.sim.registry.terrain_index('core:ruin_wall'))

    def test_ash_hound_prompts_real_bubbles_ordered_movement_and_defence(self):
        sim, dog = self.sim, self.dog
        guard = self.resident('guard',11,9)
        farmer = self.resident('farmer',10,10)
        watch = self.resident('warden',13,9)
        guard.equipment['hand'] = 'core:watch_pike'
        guard.inventory['core:watch_pike'] = 1
        sim._post_action()
        self.assertEqual({(s.uid,s.tone) for s in sim.heard_speech},
                         {(guard.uid,'shout'),(farmer.uid,'shout')})
        self.assertIn('Guards!', next(s.text for s in sim.heard_speech if s.uid == farmer.uid))
        self.assertGreater(sim.state.watch['town']['search'],sim.clock.minute)
        self.assertFalse(sim.state.player_bounties)
        self.assertEqual(dog.wounds[0]['weapon'],'core:watch_pike')
        self.assertEqual(dog.wounds[0]['type'],'pierce')
        self.assertTrue(any(entry['source']=='Town defender' for entry in sim.state.player_combat_log))
        before = tuple(sim.heard_speech),dog.hp
        beast_alarm.respond(sim,[dog])
        self.assertEqual((tuple(sim.heard_speech),dog.hp),before)
        sim.npcs.tick_update(sim.clock.minute,sim.player_pos)
        self.assertEqual((guard.x,guard.y),(11,9))
        self.assertEqual(party._distance(farmer,dog),2)
        self.assertEqual(party._distance(watch,dog),2)
        self.assertIn(watch,sim.npcs.nearby_npcs(WorldPos(12,9,0),0))
        self.assertEqual(guard.inventory['core:watch_pike'],1)
        self.assertEqual(validate_sim_state(sim.state.to_dict()),[])
        loaded = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(loaded.npcs[farmer.uid].memories,farmer.memories)
        self.assertEqual(loaded.creatures[dog.uid].wounds,dog.wounds)
        self.assertEqual(loaded.watch,sim.state.watch)
        raw = loaded.to_dict()
        raw['npcs'][farmer.uid]['memories'][-1]['response'] = 99
        self.assertIn('invalid NPC beast alarm: '+farmer.uid, validate_sim_state(raw))

    def test_wall_reserves_rest_and_prisoners_exclude_false_witnesses(self):
        sim, dog = self.sim, self.dog
        guard = self.resident('guard',12,9)
        self.wall(11,9)
        inside = self.resident('smith',10,10)
        sim.state.interior_actors[inside.uid] = InteriorActor('indoor',10,10)
        self.resident('hunter',10,8).tasks = [dict(kind='perform',action='rest')]
        companion = self.resident('scout',9,8)
        sim.state.player_party.append(companion.uid)
        captive = self.resident('farmer',9,10)
        sim.state.frontier['town'] = {'captives':{captive.uid:{}}}
        beast_alarm.respond(sim,[dog])
        self.assertFalse(guard.memories)
        self.assertFalse(any(n.memories for n in sim.state.npcs.values()))
        self.assertFalse(getattr(sim,'heard_speech',()))
        self.assertFalse(sim.state.watch)

    def test_hidden_kill_is_physical_and_does_not_leak_a_log_or_bubble(self):
        sim, dog = self.sim, self.dog
        dog.hp, dog.x = 1,12
        self.resident('guard',13,9)
        sim.visible_tiles_set.clear()
        self.wall(10,9)
        before = list(sim.log)
        beast_alarm.respond(sim,[dog])
        self.assertNotIn(dog.uid,sim.state.creatures)
        self.assertFalse(sim.state.player_combat_log)
        self.assertEqual(list(sim.log),before)
        self.assertFalse(getattr(sim,'heard_speech',()))

    def test_single_defender_cannot_strike_multiple_pack_members_in_one_turn(self):
        sim, dog = self.sim, self.dog
        other = CreatureState('creature:wolf','core:ash_hound',11,10,0,80,behavior='charge')
        sim.state.creatures[other.uid] = other
        guard = self.resident('guard',11,9)
        guard.memories = [dict(type='chat',minute=i) for i in range(40)]
        beast_alarm.respond(sim,[other,dog])
        self.assertEqual(len(guard.memories),40)
        self.assertEqual(guard.memories[-1]['subject'],dog.uid)
        self.assertLess(dog.hp,80)
        self.assertEqual(other.hp,80)
        beast_alarm.respond(sim,[other])
        self.assertEqual(other.hp,80)

    def test_alarms_expire_and_never_track_a_hidden_turn(self):
        sim, dog = self.sim, self.dog
        runner = self.resident('warden',13,9,hp=24)
        beast_alarm.respond(sim,[dog])
        self.assertEqual(runner.memories[-1]['response'],beast_alarm.FLEE)
        dog.y = 11
        with patch.object(party,'advance',return_value=True) as move:
            self.assertTrue(beast_alarm.step(sim,runner,sim.clock.minute+1))
            move.assert_called_once_with(sim,runner,WorldPos(10,9,0),retreat=True)
            self.assertFalse(beast_alarm.step(sim,runner,sim.clock.minute+5))

    def test_wild_bear_closes_with_guard_while_player_remains_out_of_combat(self):
        sim, bear = self.sim, self.dog
        bear.species_id, bear.hp, bear.behavior, bear.alertness = "core:brown_bear",105,"calm",0
        bear.x = 16
        sim.state.creatures.refresh(bear)
        guard = self.resident("guard",14,9)
        guard.equipment["hand"] = "core:watch_pike"
        guard.inventory["core:watch_pike"] = 1
        farmer = self.resident("farmer",13,10)
        sim._post_action(allow_hostile_attacks=False)
        self.assertFalse(sim.combat_active())
        self.assertEqual((bear.x,bear.y,bear.behavior),(15,9,"confront"))
        self.assertTrue(bear.wounds)
        self.assertEqual(beast_alarm.alert(farmer,sim.clock.minute)["response"],beast_alarm.FLEE)
        self.assertEqual(guard.hp,100)
        sim.turn += 1
        sim._post_action(allow_hostile_attacks=False)
        self.assertLess(guard.hp,100)
        from worldseed.presentation.animal_models import animal_look
        self.assertEqual(animal_look(bear).pose.action,"pounce")
        self.assertEqual(len(guard.wounds),1)
        self.assertFalse(sim.state.player_bounties)
        self.assertEqual(validate_sim_state(sim.state.to_dict()),[])
        self.assertEqual(LivingWorldState.from_dict(sim.state.to_dict()).npcs[guard.uid].hp,guard.hp)

    def test_wild_bear_cannot_target_through_walls_or_into_rooms(self):
        sim, bear = self.sim, self.dog
        bear.species_id, bear.hp, bear.behavior, bear.alertness = "core:brown_bear",105,"calm",0
        bear.x = 16
        sim.state.creatures.refresh(bear)
        guard = self.resident("guard",14,9)
        self.wall(15,9)
        inside = self.resident("farmer",16,10)
        sim.state.interior_actors[inside.uid] = InteriorActor('indoor',16,10)
        self.assertFalse(beast_alarm.engage(sim,bear,sim.registry.species[bear.species_id]))
        beast_alarm.respond(sim,[bear])
        self.assertFalse(guard.memories or inside.memories or bear.wounds)

    def test_domestic_animal_and_noncombat_updates_do_not_raise_an_alarm(self):
        sim, dog = self.sim, self.dog
        guard = self.resident('guard',11,9)
        dog.domestic = True
        beast_alarm.respond(sim,[dog])
        dog.domestic = False
        sim._post_action(allow_hostile_attacks=False)
        self.assertFalse(guard.memories)
        self.assertFalse(sim.state.watch)
        self.assertFalse(dog.wounds)
