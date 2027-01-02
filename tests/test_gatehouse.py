"""Regressions for the street capture, player controls and the soundtrack."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from tools.reference_scene_fixtures import build_fixture, Position
from tools.gpu_qa_scene import PreparedWeather
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core import daylight
from worldseed.entities.components import Inventory
from worldseed.sim.commands import DropCommand, ProtectStackCommand, WaitCommand
from worldseed.systems import beast_alarm as ba
from worldseed.systems.state import CreatureState, LivingWorldState


def stage(sim):
    sim.clock.minute=sim.state.clock_minute=1260
    sim.state.last_monster_night=0
    sim.environment.weather=PreparedWeather('clear')
    p=sim.player_pos
    sim.entities.get(1,Position).value=p.moved(0,4)
    ph=sim.settlement_physicalization
    doors=sorted([d for d in sim.state.door_security.values() if d.role=='entrance' and ph.structure_by_id(d.property_id).function=='residence'],key=lambda d:ba.party._distance(d,p))
    people=list(sim.state.npcs.values())
    for a in people[4:]:sim.state.npcs.pop(a.uid)
    for a,(i,j,role) in zip(people,[(-1,1,'farmer'),(0,1,'carpenter'),(-2,2,'guard'),(1,3,'warden')]):
        a.x,a.y=p.x+i,p.y+j
        a.occupation=role
        a.tasks=[]
        if role in ba.WATCH:
            a.inventory['core:watch_pike']=1
            a.equipment['hand']='core:watch_pike'
            a.skills['melee']=4
        else:
            a.home_id=doors[0].property_id
            doors[0].locked=False
    sim.npcs.rebuild_spatial_index()
    dog=CreatureState('night:0:0','core:rime_tusk',p.x-4,p.y+2,0,sim.registry.species['core:rime_tusk'].max_hp,behavior='calm')
    sim.state.creatures[dog.uid]=dog
    sim._refresh_combat_candidates()
    return p,people[:4],dog,doors[0]


class GatehouseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def village(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        return self.enterContext(closing(build_fixture("village_street",self.registry,Path(temp),
            width=1280,height=720,zoom=48,game_minute=495))).sim

    def test_rime_tusk_in_town(self):
        sim = self.village()
        p, people, beast, door = stage(sim)
        sim.entities.get(1,Position).value = p.moved(-1,2)
        initial = beast.hp
        sim._post_action()
        for _ in range(7):
            if sim.combat_active():
                sim.execute(WaitCommand(sim.player_id))
            else:
                sim.advance_realtime(1)
        self.assertLess(beast.hp, initial)
        self.assertTrue(door.locked)
        for person in people[:2]:
            actor = sim.state.interior_actors[person.uid]
            self.assertEqual(sim.state.interiors[actor.space_id].building_id, person.home_id)
        self.assertTrue(all(n.uid not in sim.state.interior_actors for n in people[2:]))

    def test_fleeing_resident_never_repairs_a_broken_lock(self):
        sim = self.village()
        _, people, beast, door = stage(sim)
        door.forced = True
        sim._post_action()
        for _ in range(6):
            sim.execute(WaitCommand(sim.player_id)) if sim.combat_active() else sim.advance_realtime(1)
        self.assertTrue(door.forced)
        self.assertFalse(door.locked)

    def test_protection_and_legacy_default(self):
        sim = self.village()
        inv = sim.entities.get(sim.player_id,Inventory)
        inv.add('core:stone', 3)
        count = inv.count('core:stone')
        sim.execute(ProtectStackCommand(1,'core:stone'))
        sim.execute(DropCommand(1,'core:stone',1))
        self.assertEqual(inv.count('core:stone'),count)
        data = sim.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(data).protected_stacks,['core:stone'])
        data.pop('protected_stacks')
        self.assertEqual(LivingWorldState.from_dict(data).protected_stacks,[])
        sim.execute(ProtectStackCommand(1,'core:stone'))
        self.assertEqual(sim.state.protected_stacks,[])

    def test_a_visible_guard_calls_out_once_on_the_strike(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from worldseed.presentation.score import sounds_of_battle

        memory = dict(type="beast_alarm", seen=90, minute=90, response=ba.STRIKE, turn=12)
        guard = SimpleNamespace(memories=[memory], sex="female")
        sim = SimpleNamespace(turn=12, state=SimpleNamespace(npcs={"guard": guard}))
        foot = SimpleNamespace(cell=(5, 6), x=5, y=6)
        actor = SimpleNamespace(uid="npc:guard", authorized_visible=False, foot=foot)
        frame = SimpleNamespace(actors=[actor], current_cells={foot.cell}, viewer=foot, minute=90)
        audio = SimpleNamespace(last={}, play=Mock())
        sounds_of_battle(audio, sim, frame, 1.)
        audio.play.assert_not_called()
        actor.authorized_visible = True
        for now in (1., 1.4):
            sounds_of_battle(audio, sim, frame, now)
        self.assertEqual([c.args[0] for c in audio.play.call_args_list], ["steel", "hearth_hold"])

    def test_hearing_cutoff_parity(self):
        rows = [(d,r) for r in range(6,22) for d in (0,r*r-1,r*r,r*r+1)]
        self.assertEqual(daylight.hearing(rows),daylight.hearing_reference(rows))
        self.assertEqual(list(daylight.hearing(rows[:4])),[1,1,1,0])

    def test_training_allocations(self):
        from worldseed.ui.new_world import Draft, PRESETS, POOLS
        draft = Draft()
        for key in PRESETS:
            draft.cycle("preset",0,key)
            self.assertTrue(all(not draft.left(p) for p in POOLS),key)
            self.assertGreater(len(draft.build['skills']),100)
            self.assertIn("listening",draft.build['skills'])

    def test_music_and_fitting_catalog(self):
        from worldseed.presentation.score import POOLS, ROOT
        from worldseed.presentation.room_lights import lamp_style
        self.assertEqual(sum(POOLS.values()),20)
        for group,count in POOLS.items():
            for i in range(1,count+1):
                name = group if group=="harbor" else group+str(i)
                self.assertEqual((ROOT/(name+".ogg")).read_bytes()[:4],b"OggS")
        for kind in ("inn","smithy","residence","temple","workshop"):
            self.assertTrue((ROOT.parent/"lamps"/(lamp_style(kind,0)+".png")).is_file())
