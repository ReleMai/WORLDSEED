"""Every core wearable and readied weapon must fit a visible actor."""
from dataclasses import replace
from hashlib import blake2b
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import pygame as pg
from tests.gear_visibility import hidden_wrist

from tools.reference_scene_fixtures import build_fixture
from worldseed.app import _inventory_ui_data
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_attire import FABRIC
from worldseed.presentation.character_models import character_surface, custom_look, model_surface, player_look
from worldseed.presentation.character_rig import Figure
from worldseed.presentation.character_shields import SHIELDS
from worldseed.presentation.character_weapons import BOWS, IMPLEMENTS, PROFILES, SLINGS
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.sim.commands import ClearReadyWeaponCommand, EquipCommand, ReadyWeaponCommand, UnequipCommand
from worldseed.systems import night_start
from worldseed.systems.appearance import default_appearance
from worldseed.systems.npc_equipment import JOB_TOOLS


DIRECTIONS=((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1))
ARMOR=dict(head='core:steel_helmet',body='core:iron_lamellar_vest',
           hands='core:plated_mining_gauntlets',legs='core:layered_winter_trousers',
           hand='core:steel_sword',offhand='core:steel_tower_shield')


def pixels(surface):
    return blake2b(pg.image.tobytes(surface,'RGBA'),digest_size=16).digest()


class GearContracts(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg=ContentRegistry.load(DATA_DIR)
        cls.pieces=[i for i in cls.reg.items.values() if i.equip_slot or i.weapon_damage>0]

    def test_no_catalog_item_needs_an_inventory_icon_as_its_equipped_art(self):
        wearables={i.id for i in self.pieces if i.equip_slot}
        weapons={i.id for i in self.pieces if i.weapon_damage>0}
        self.assertEqual(wearables,set(FABRIC)|set(SHIELDS))
        self.assertEqual(weapons,{'core:'+i for i in set(BOWS)|SLINGS|set(PROFILES)})
        issued={iid for options in JOB_TOOLS.values() for iid in options}
        self.assertEqual(issued-weapons,{'core:'+i for i in IMPLEMENTS})

    def test_issued_hand_tools_also_follow_the_idle_worker(self):
        for sex in ('female','male'):
            for dx,dy in DIRECTIONS:
                look=replace(custom_look(sex,default_appearance(1)),pose=Pose(dx,dy))
                images={pixels(model_surface(pg,look))}
                for tool in IMPLEMENTS:
                    held=replace(look,gear=(('hand','core:'+tool),))
                    image = pixels(model_surface(pg, held))
                    if not hidden_wrist(sex, look.pose, 'hand'):
                        self.assertNotIn(image, images, (sex, dx, dy, tool))
                    images.add(image)

    def test_each_exposed_piece_reads_on_both_body_and_base_styles(self):
        for sex in ('female','male'):
            for base in (False,True):
                for dx,dy in DIRECTIONS:
                    look=replace(custom_look(sex,default_appearance(3),base_layer=base),pose=Pose(dx,dy))
                    seen={pixels(model_surface(pg,look)):'unarmed'}
                    for piece in self.pieces:
                        gear=((piece.equip_slot or 'hand',piece.id),)
                        sprite=model_surface(pg,replace(look,gear=gear))
                        digest=pixels(sprite)
                        context=(sex,base,dx,dy,piece.id,seen.get(digest))
                        if not hidden_wrist(sex, look.pose, piece.equip_slot or 'hand'):
                            self.assertNotIn(digest, seen, context)
                            seen[digest]=piece.id
                        rect=sprite.get_bounding_rect()
                        self.assertEqual(rect.bottom,96,context)
                        self.assertTrue(0<rect.left<rect.right<96,context)
                        self.assertEqual(len(pg.mask.from_surface(sprite).connected_components(10)),1,context)

    def test_equipped_layer_is_visible_with_other_slots_filled(self):
        for sex in ('female','male'):
            for dx,dy in DIRECTIONS:
                for piece in self.pieces:
                    slot=piece.equip_slot or 'hand'
                    gear=dict(ARMOR)
                    gear.pop(slot,None)  # Individual fittings can be worn alongside the full test suit.
                    if piece.two_handed:
                        gear.pop('offhand',None)
                    def render():
                        look=custom_look(sex,default_appearance(1),gear)
                        return pixels(model_surface(pg,replace(look,pose=Pose(dx,dy))))
                    before=render()
                    gear[slot]=piece.id
                    after = render()
                    if not hidden_wrist(sex, Pose(dx,dy), slot):
                        self.assertNotEqual(before,after,(piece.id,sex,dx,dy))

    def test_holding_long_objects_does_not_lift_the_boot_line(self):
        class FootProbe(Figure):
            def leg(self,side):
                super().leg(side)
                self.sole=self.image.get_bounding_rect().bottom

            def finish_action(self):
                super().finish_action()
                self.before_alignment=self.image.get_bounding_rect().bottom

        for hand in ('steel_sword','barbed_fishing_trident','recurve_hunting_bow','weighted_hide_sling'):
            gear={**ARMOR,'hand':'core:'+hand}
            if hand.endswith('_bow'):
                gear.pop('offhand')
            for sex in ('female','male'):
                look=custom_look(sex,default_appearance(),gear)
                for dx,dy in DIRECTIONS:
                    for phase in range(8):
                        pose=Pose(dx,dy,'crouch',phase)
                        f=FootProbe(pg,replace(look,pose=pose))
                        f.draw()
                        self.assertEqual(f.sole,f.before_alignment,(hand,sex,pose))

    def test_challenge_creation_pack_commands_and_gpu_share_the_same_layers(self):
        source=GpuMaterialSource(pg)
        with TemporaryDirectory() as directory:
            fixture=build_fixture('forest',self.reg,Path(directory),width=640,height=480)
            try:
                sim=fixture.sim
                state=sim.state
                state.player_origin=night_start.ORIGIN
                state.player_sex='female'
                state.player_appearance=default_appearance(4)
                state.player_equipment.clear()
                state.player_readied_weapon=''
                inv=sim.entities.get(sim.player_id,Inventory)
                def current():
                    before=state.to_dict()
                    data=_inventory_ui_data(self.reg,inv,sim)
                    gear=data['equipped']
                    pack=custom_look(data['player_sex'],data['player_appearance'],
                                     gear,gear.get('weapon'),base_layer=data['base_layer'])
                    live=player_look(state)
                    self.assertTrue(live.base_layer)
                    self.assertEqual(replace(live,pose=Pose()),pack)
                    self.assertEqual(before,state.to_dict())
                    return source.character(pack)[0]
                bare=current()
                self.assertNotEqual(bare,source.character(custom_look('female',state.player_appearance))[0])
                preview=character_surface(pg,'female',state.player_appearance,base_layer=True)
                self.assertEqual(preview.get_size(),(128,192))
                self.assertNotEqual(pixels(preview),pixels(character_surface(pg,'female',state.player_appearance)))
                inv.add('core:pasture_winter_coat',1)
                inv.add('core:iron_pick',1)
                sim.execute(EquipCommand(sim.player_id,'core:pasture_winter_coat'))
                coat=current()
                self.assertNotEqual(coat,bare)
                sim.execute(ReadyWeaponCommand(sim.player_id,'core:iron_pick'))
                self.assertNotEqual(current(),coat)
                sim.execute(ClearReadyWeaponCommand(sim.player_id))
                self.assertEqual(current(),coat)
                sim.execute(UnequipCommand(sim.player_id,'body'))
                self.assertEqual(current(),bare)
            finally:
                fixture.close()
