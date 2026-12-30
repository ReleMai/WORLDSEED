"""Local effects obey the same sight and timing boundaries as the GPU view."""
from copy import deepcopy
from dataclasses import replace
import os
from types import SimpleNamespace as Box
import unittest
from unittest.mock import MagicMock, patch
import wave

from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.local_sound import LocalSound, ROOT, WORK, foot_surface, work_cue
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.worldspace import WorldFoot
from worldseed.sim.commands import GatherCommand


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.viewer = WorldFoot(.5, .5)
        self.hidden = Box(uid="creature:gull", content_id="core:gull",
                          authorized_visible=False, foot=WorldFoot(1.5, .5))
        self.snapshot = Box(viewer=self.viewer, interior=False, current_cells={(0,0,0)},
                            actors=[self.hidden], resources=[((1,0,0), Box(feature_id="core:oak"))],
                            terrain=[((0,0,0),"core:grass"), ((1,0,0),"core:river")],
                            weather={"rain": 2, "kind": "storm"})
        self.pg = MagicMock(error=RuntimeError)
        self.sim = Box(turn=0, state=Box(player_diet_history=[], player_combat_log=[], npcs={}))
        self.vitals, self.pack = Box(hp=100, thirst=3), Box(items={})

    def test_ground_gains_are_quiet_and_tool_impacts_still_play(self):
        sound = LocalSound(self.pg)
        sound.enabled = True
        inputs = self.snapshot, self.sim, self.vitals, self.pack
        self.snapshot.current_cells.add((1,0,0))
        with patch.object(sound, "play") as play:
            sound.observe(*inputs)
            play.reset_mock()
            for name in ("loose_stone", "blueberry_bush", "fallen_branch"):
                self.snapshot.resources[0][1].feature_id = "core:" + name
                self.assertIsNone(work_cue(GatherCommand(1,1,0),self.snapshot))
                self.sim.turn += 1
                self.pack.items["core:stone"] = self.sim.turn
                sound.observe(*inputs)
            self.assertNotIn("pack", [c.args[0] for c in play.call_args_list])
            self.snapshot.resources[0][1].feature_id = "core:surface_boulder"
            self.assertEqual(work_cue(GatherCommand(1,1,0),self.snapshot), "pick")
            self.sim.turn += 1
            self.pack.items.clear()
            sound.observe(*inputs)
            play.assert_any_call("pack", .23, interval=.7)

    def test_files_are_playable_mono_effects(self):
        names = {"paper","tear","payout","thunder","stream","level_up","birds","hit","clash","drink","eat",
                 "door","click","box","pack","pick","chop","gather","hammer", *WORK.values()}
        for surface in ("grass","water","grit","earth","wood"):
            names.update([surface+"1",surface+"2"])
        for name in sorted(names):
            with self.subTest(name=name), wave.open(str(ROOT/(name+".wav"))) as src:
                self.assertEqual((src.getnchannels(),src.getsampwidth()),(1,2))
                self.assertGreater(src.getnframes(),src.getframerate()*.02)
                if name=="stream":
                    self.assertGreater(src.getnframes(),src.getframerate()*40)
                else:
                    self.assertLess(src.getnframes(),src.getframerate()*20)
        self.assertEqual(foot_surface("core:river"),"water")
        self.assertEqual(foot_surface("core:grassland",True),"wood")

    @patch.dict(os.environ, {"WORLDSEED_VOLUME": ".5"})
    def test_observation_is_local_and_does_not_replay_on_static_frames(self):
        sound = LocalSound(self.pg)
        inputs = self.snapshot,self.sim,self.vitals,self.pack
        before = deepcopy(inputs)
        with patch.object(sound,"play") as play:
            sound.observe(*inputs)
            self.assertEqual(inputs,before)
            self.assertFalse(any(c.args[0]=="birds" or c.args[0]=="stream" and c.args[1] for c in play.call_args_list))
            self.assertIsNone(work_cue(GatherCommand(1,1,0),self.snapshot))
            self.snapshot.current_cells.add((1,0,0))
            self.hidden.authorized_visible=True
            self.snapshot.actors.append(Box(uid="npc:alex",foot=self.hidden.foot,authorized_visible=True))
            self.sim.state.npcs["alex"]=Box(tasks=[dict(kind="activity",action="fell_tree",
                                                        on_complete="profession_resource")])
            self.assertEqual(work_cue(GatherCommand(1,1,0),self.snapshot),"chop")
            self.sim.state.player_diet_history.append({"meal":"beans"})
            sound.next_ambient=0
            sound.observe(*inputs)
            self.assertIn("birds",[c.args[0] for c in play.call_args_list])
            self.assertIn("chop",[c.args[0] for c in play.call_args_list])
            self.assertIn("eat",[c.args[0] for c in play.call_args_list])
            play.reset_mock()
            sound.observe(*inputs)
            play.assert_not_called()

    @patch.dict(os.environ, {"WORLDSEED_VOLUME": ".5"})
    def test_chime_only_on_new_level_and_steps_blend_on_surface_change(self):
        sound = LocalSound(self.pg)
        inputs = self.snapshot,self.sim,self.vitals,self.pack
        self.sim.state.player_experience = 1619
        with patch.object(sound,"play") as play:
            sound.observe(*inputs)
            self.sim.state.player_experience = 1900
            sound.observe(*inputs)
            sound.observe(*inputs)
            self.assertEqual(sum(c.args[0]=="level_up" for c in play.call_args_list),1)
            play.reset_mock()
            sound.footstep(10.,"grass",False)
            sound.footstep(10.08,"grit",False)
            sound.footstep(10.3,"grit",False)
            self.assertEqual([c.args[0] for c in play.call_args_list],["grass2","grit1","grass2"])
            self.assertTrue(all(row.kwargs["fade_ms"] > 0 for row in play.call_args_list))

    @patch.dict(os.environ, {"WORLDSEED_VOLUME": ".5"})
    def test_attenuation_cooldown_and_lost_audio_device(self):
        sound = LocalSound(self.pg)
        channel = self.pg.mixer.find_channel.return_value
        sound.play("chop",1,dx=5,interval=10)
        sound.play("chop",1,dx=5,interval=10)
        channel.play.assert_called_once()
        left, right = channel.set_volume.call_args.args
        self.assertLess(left,right)
        self.assertLess(right,.5)
        self.pg.mixer.find_channel.side_effect=RuntimeError("unplugged")
        sound.play("pick")
        self.assertFalse(sound.enabled)
        with patch.dict(os.environ, {"WORLDSEED_VOLUME":"0"}):
            self.assertFalse(LocalSound(self.pg).enabled)

    def test_motion_uses_only_admitted_sprites_and_preserves_sight_clips(self):
        player = SpriteCommand("actor:gpu-viewer","viewer",1,bytes(4),1,1,(0,0,16,20),((1,1,8,8),))
        hidden = replace(player,visual_id="actor:creature:gull")
        fire = replace(player,visual_id="fire:0:0:0")
        memory = replace(fire,visual_id="fire:0:1:0",remembered=True)
        frames = player,hidden,fire,memory
        fx = LocalMotion()
        fx.capture(self.snapshot,frames,100,None,0)
        fx.capture(self.snapshot,frames,70,{"hit":30},1)
        out = fx.animate(frames,1.05)
        self.assertEqual(len(out),5)
        self.assertEqual(out[1],hidden)
        self.assertEqual(out[3],memory)
        self.assertLess(out[0].opacity,1)
        self.assertEqual(out[4].clip_rects,fire.clip_rects)
        self.assertEqual(fx.animate(frames,2)[0].opacity,1)
        self.assertEqual(frames[0].opacity,1)
        with patch("worldseed.presentation.gl_worldspace.MAX_COMMANDS",len(frames)):
            self.assertEqual(len(fx.animate(frames,2)),len(frames))
