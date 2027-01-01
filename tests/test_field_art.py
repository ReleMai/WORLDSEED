"""Live gear, save references and presentation-only field textures."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

import pygame as pg
from tests.gear_visibility import hidden_wrist

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface, npc_look, player_look
from worldseed.presentation.conversation_art import field_portrait
from worldseed.presentation.field_art import material_key, tile
from worldseed.presentation.player_sprites import DIRECTIONS, TAILORED, plate
from worldseed.presentation.portraits import npc_portrait
from worldseed.sim.commands import ClearReadyWeaponCommand, ReadyWeaponCommand
from worldseed.systems.appearance import default_appearance
from worldseed.systems.gear_slots import hand_tool
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.ui.gear_browser import choices, wearing


class FieldArt(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_tools_are_held_from_the_pack_without_becoming_weapons(self):
        with TemporaryDirectory() as tmp, closing(
                build_fixture('camp',self.registry,Path(tmp),width=640,height=480)) as scene:
            sim = scene.sim
            inv = sim.entities.get(sim.player_id,Inventory)
            tools = [item.id for item in self.registry.items.values() if hand_tool(item)]
            self.assertIn('core:harvest_sickle',tools)
            for iid in tools:
                inv.add(iid,1)
            self.assertTrue(set(tools) <= {item.id for item in choices(sim,'hand')})
            iid = 'core:harvest_sickle'
            sim.execute(ReadyWeaponCommand(sim.player_id,iid))
            self.assertEqual(wearing(sim,'hand')[1].id,iid)
            self.assertIsNone(sim.combat.readied_weapon(inv))
            self.assertFalse(sim.state.player_readied_weapon)
            saved = sim.state.to_dict()
            restored = LivingWorldState.from_dict(saved)
            self.assertEqual(dict(player_look(restored).gear)['hand'],iid)
            from worldseed.persistence.validation import validate_sim_state
            for invalid in (dict(saved,player_readied_weapon='core:iron_sword'),
                            dict(saved,player_held_tool=[])):
                self.assertIn("invalid held tool",validate_sim_state(invalid))
                with self.assertRaises(ValueError):
                    LivingWorldState.from_dict(invalid)
            saved.pop('player_held_tool')
            self.assertFalse(LivingWorldState.from_dict(saved).player_held_tool)
            sim.execute(ClearReadyWeaponCommand(sim.player_id))
            self.assertIsNone(wearing(sim,'hand')[1])
            self.assertEqual(inv.count(iid),1)
            sim.execute(ReadyWeaponCommand(sim.player_id,iid))
            inv.add('core:iron_sword',1)
            sim.execute(ReadyWeaponCommand(sim.player_id,'core:iron_sword'))
            self.assertFalse(sim.state.player_held_tool)
            self.assertEqual(sim.combat.readied_weapon(inv).id,'core:iron_sword')
            sim.execute(ReadyWeaponCommand(sim.player_id,iid))
            inv.remove(iid,1)
            sim._post_action()
            self.assertIsNone(wearing(sim,'hand')[1])

    def test_all_fittings_and_tools_project_to_both_walking_models(self):
        for sex in ('male','female'):
            base = custom_look(sex,default_appearance(),{})
            for i,item in enumerate(self.registry.items.values()):
                if not (item.equip_slot or item.weapon_damage or hand_tool(item)):
                    continue
                for phase,direction in enumerate(DIRECTIONS):
                    pose = Pose(*direction,'walk',(i+phase)%8)
                    bare = replace(base,pose=pose)
                    look = replace(bare,gear=((item.equip_slot or 'hand',item.id),))
                    surface = model_surface(pg,look)
                    self.assertEqual(surface.get_size(),(96,96))
                    self.assertEqual(surface.get_bounding_rect().bottom,96)
                    if hidden_wrist(sex, pose, item.equip_slot or 'hand'):
                        # Turn the same kit towards the viewer without changing hands.
                        front = Pose(0, 1, 'walk', pose.phase)
                        bare = replace(bare, pose=front)
                        surface = model_surface(pg, replace(look, pose=front))
                    self.assertNotEqual(pg.image.tobytes(surface,'RGBA'),
                                        pg.image.tobytes(model_surface(pg,bare),'RGBA'),
                                        (sex,item.id,pose))

    def test_tailored_layers_have_idle_and_eight_way_motion(self):
        for sex in ('male','female'):
            for iid in TAILORED:
                for col in range(len(DIRECTIONS)):
                    frames = [plate(pg,sex,col,row,iid.removeprefix('core:')) for row in range(9)]
                    for frame in frames:
                        self.assertGreater(frame.get_bounding_rect().width,5,(sex,iid,col))
                    self.assertGreater(len({pg.image.tobytes(f,'RGBA') for f in frames[1:]}),1,
                                       (sex,iid,col))

    def test_distinct_npc_models_and_portraits_stay_paired(self):
        sim = SimpleNamespace(seed=b'field-art')
        people = [NPCState('n'+str(i),'Walker',25,'farmer',[],0,0,0,'','',
                           sex='female' if i%2 else 'male',portrait_version=2) for i in range(16)]
        def pair(person):
            look = npc_look(sim,person,person.uid)
            return (pg.image.tobytes(model_surface(pg,look),'RGBA'),
                    npc_portrait(sim,person).facial_identity)
        pairs = [pair(n) for n in people]
        for part in zip(*pairs):
            self.assertEqual(len(set(part)),len(people))
        self.assertEqual(pairs,[pair(n) for n in reversed(people)][::-1])

    def test_portrait_ignores_action_but_follows_appearance(self):
        for sex in ('female','male'):
            look = custom_look(sex,default_appearance(),{})
            def pixels(face):
                return pg.image.tobytes(field_portrait(face),'RGBA')
            self.assertEqual(pixels(look), pixels(replace(look,pose=Pose(1,0,'sprint',3))))
            for change in [dict(hair='braid'),dict(facial_hair='handlebar'),
                           dict(scar='claw_marks'),dict(eyes=(40,180,120))]:
                self.assertNotEqual(pixels(look),pixels(replace(look,**change)))

    def test_materials_leave_unknown_namespaces_alone(self):
        self.assertIsNone(material_key('mod:forest'))
        for tid in ('core:forest','core:grass','core:wetland','core:lake_deep'):
            self.assertEqual(tile(pg,material_key(tid)).get_size(),(48,48))
