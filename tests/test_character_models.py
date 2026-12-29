"""The editor, visible actors, subsequent frames and saves share one look."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

import pygame as pg

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.character_models import character_surface, npc_look, player_look
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.live_gpu_scene import capture_live_scene, player_foot
from worldseed.presentation.worldspace import WorldCamera
from worldseed.sim.commands import EquipCommand, UnequipCommand
from worldseed.systems.appearance import APPEARANCE_CHOICES, default_appearance
from worldseed.systems.state import LivingWorldState, NPCState


class CharacterModels(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def test_legacy_selection_migrates_once_and_invalid_cosmetics_fail_verification(self):
        state = LivingWorldState.from_dict({"player_sprite_index": 8, "player_sex": "female"})
        self.assertEqual(state.player_appearance, default_appearance(8))
        state.player_appearance.update(hair="braid", tunic="teal", skin="umber")
        row = state.checkpoint_snapshot()
        self.assertFalse(validate_sim_state(row))
        loaded = LivingWorldState.from_dict(row)
        self.assertEqual(player_look(loaded), player_look(state))
        row["player_appearance"]["hair"] = "invalid"
        self.assertEqual(loaded.player_appearance["hair"], "braid")
        self.assertIn("invalid player appearance", validate_sim_state(row))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(row)

    def test_classic_faces_and_new_outfits_round_trip_without_items_or_stats(self):
        from worldseed.systems.appearance import STARTING_CLOTHES, starting_appearance
        from worldseed.presentation.portraits import PortraitComposer
        classic = {key: value for key,value in default_appearance(9).items()
                   if key not in ('scar','facial_hair')}
        self.assertEqual(classic['hair'],'swept')
        legacy = LivingWorldState.from_dict({'player_appearance':classic})
        self.assertEqual(legacy.player_appearance,classic)
        self.assertEqual(player_look(legacy).scar,'none')
        composer = PortraitComposer(conversation=True)
        faces, clothes = set(), set()
        for origin in STARTING_CLOTHES:
            appearance = starting_appearance(origin)
            appearance.update(tunic='pine',hair='crown_braid',facial_hair='braided_beard',scar='brow')
            state = LivingWorldState(player_origin=origin,player_appearance=appearance)
            saved = state.to_dict()
            restored = LivingWorldState.from_dict(saved)
            self.assertEqual(restored.player_appearance,appearance)
            self.assertFalse(restored.player_equipment)
            self.assertEqual(player_look(restored),player_look(state))
            clothes.add(pg.image.tobytes(character_surface(pg,'male',appearance),'RGBA'))
            for scar in APPEARANCE_CHOICES['scar']:
                restored.player_appearance['scar'] = scar
                faces.add(pg.image.tobytes(composer.render(player_look(restored)),'RGBA'))
            self.assertEqual(state.to_dict(),saved)
        self.assertEqual(len(clothes),len(STARTING_CLOTHES))
        self.assertGreaterEqual(len(faces),len(APPEARANCE_CHOICES['scar']))
        self.assertNotIn('clothes',starting_appearance('naked_and_afraid'))
        for bad in ('scar','facial_hair','clothes'):
            saved = state.to_dict()
            saved['player_appearance'][bad] = 'unknown'
            self.assertIn('invalid player appearance',validate_sim_state(saved))

    def test_every_choice_is_visible_and_the_two_silhouettes_differ(self):
        look = default_appearance()
        male = character_surface(pg, "male", look)
        female = character_surface(pg, "female", look)
        self.assertEqual(female.get_size(), (128, 192))
        self.assertNotEqual(pg.mask.from_surface(male).count(), pg.mask.from_surface(female).count())
        for field, choices in APPEARANCE_CHOICES.items():
            frames = {pg.image.tobytes(character_surface(pg, "female", {**look, field: value}),
                                        "RGBA") for value in choices}
            self.assertEqual(len(frames), len(choices), field)

    def test_all_wearables_and_shields_have_individual_visuals(self):
        for sex in ("male", "female"):
            look = default_appearance(2)
            seen = {pg.image.tobytes(character_surface(pg, sex, look), "RGBA")}
            for item in self.reg.items.values():
                if not item.equip_slot:
                    continue
                frame = character_surface(pg, sex, look, {item.equip_slot: item.id})
                pixels = pg.image.tobytes(frame, "RGBA")
                self.assertNotIn(pixels, seen, item.id)
                seen.add(pixels)

    def test_gpu_equipping_is_visible_next_frame_and_does_not_rewrite_old_frames(self):
        with TemporaryDirectory() as directory:
            fixture = build_fixture("forest", self.reg, Path(directory), width=640, height=480)
            try:
                sim = fixture.sim
                sim.state.player_appearance = default_appearance(3)
                sim.state.player_sex = "female"
                inv = sim.entities.get(sim.player_id, Inventory)
                inv.add("core:leather_vest", 1)
                camera = WorldCamera(player_foot(sim), 640, 480, 28)
                materials = GpuMaterialSource(pg)

                def player_command(snapshot):
                    frame = snapshot.gpu_frame(materials=materials, registry=self.reg,
                                               resource_style=lambda _: {})
                    return next(c for c in frame.scenery if c.visual_id == "actor:gpu-viewer")

                before = sim.state.to_dict()
                original = capture_live_scene(sim, camera)
                plain = player_command(original)
                self.assertEqual(before, sim.state.to_dict())
                self.assertEqual(plain.rgba, materials.character(player_look(sim.state))[2])
                sim.execute(EquipCommand(sim.player_id, "core:leather_vest"))
                equipped = player_command(capture_live_scene(sim, camera))
                self.assertNotEqual(plain.rgba, equipped.rgba)
                self.assertNotEqual(plain.texture_id, equipped.texture_id)
                self.assertEqual(plain.texture_id, player_command(original).texture_id)
                sim.execute(UnequipCommand(sim.player_id, "body"))
                self.assertEqual(plain.texture_id, player_command(capture_live_scene(sim, camera)).texture_id)
                self.assertEqual(inv.count("core:leather_vest"), 1)
            finally:
                fixture.close()

    def test_npc_appearance_reads_pinned_portrait_and_only_worn_items(self):
        sim = SimpleNamespace(seed=b"appearance")
        npc = NPCState("worker", "Ayla", 30, "farmer", [], 0, 0, 0, "", "",
                       sex="female", inventory={"core:leather_vest": 1})
        for version in (1, 2):
            npc.portrait_version = version
            look = npc_look(sim, npc, npc.uid)
            self.assertEqual(look.sex, "female")
            self.assertFalse(look.gear)
            npc.equipment["body"] = "core:leather_vest"
            self.assertNotEqual(look, npc_look(sim, npc, npc.uid))
            npc.equipment.clear()
            self.assertEqual(look, npc_look(sim, npc, npc.uid))

    def test_indoor_actors_reuse_live_models_without_revealing_hidden_people(self):
        from tests.test_gpu_interiors import GPUInteriorContracts
        room = GPUInteriorContracts()
        sim, _, _, _ = room.fixture()
        sim.state.player_sex = "female"
        sim.state.player_appearance = default_appearance(5)
        sim.state.player_readied_weapon = "core:iron_sword"
        npc = sim.state.npcs["visible"]
        npc.equipment = {"head": "core:iron_helmet", "hand": "core:iron_pick"}
        snapshot = capture_live_scene(sim, room.camera(sim))
        materials = GpuMaterialSource(pg)
        frame = snapshot.gpu_frame(materials=materials, registry=self.reg, resource_style=lambda _: {})
        rows = {c.visual_id: c.rgba for c in frame.scenery if c.visual_id.startswith("interior-actor:")}
        self.assertEqual(rows, {
            "interior-actor:player": materials.character(player_look(sim.state))[2],
            "interior-actor:npc:visible": materials.character(npc_look(sim, npc, "visible"))[2],
        })
