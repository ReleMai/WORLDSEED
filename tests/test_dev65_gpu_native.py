"""Optional real GPU-window action-overlay and retained-panel acceptance."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from tests import test_gpu_main_game as native
from worldseed.sim.commands import CraftCommand, GatherCommand


class GPUDev65NativeTests(unittest.TestCase):
    setUpClass = classmethod(native.GPUMainGameTests.setUpClass.__func__)
    setUp = native.GPUMainGameTests.setUp

    def present(self):
        native.GPUMainGameTests.present(self)

    def test_pickup_layer_tracks_delivered_items_and_expires_without_world_or_hud_writes(self):
        from worldseed.sim.commands import PickupCommand
        from worldseed.ui.pickup_notice import LIFETIME
        sim, term = self.fixture.sim, self.term
        self.present()
        sim._gathered_callback = term.present_gathered
        # The camp's real wood pile is two cells south. Move into reach.
        from worldseed.sim.commands import MoveCommand
        sim.execute(MoveCommand(sim.player_id,0,1))
        sim.execute(PickupCommand(sim.player_id,0,1))
        self.assertEqual(term._pickups.rows, {('core:wood', 0): 3})
        before = self.fixture.authority_fingerprint()
        self.present()
        layer = term._pickup_layer
        retained = layer.texture
        uploads = term._ui_gpu.upload_bytes
        draws = layer.draws
        term._pickups.started -= 260
        term._composite()
        self.assertIs(layer.texture, retained)
        self.assertEqual(layer.draws, draws + 1)
        term._pickups.started -= LIFETIME
        term._composite()
        self.assertIsNone(term._pickups)
        self.assertEqual(layer.draws, draws + 1)
        self.assertEqual(term._ui_gpu.upload_bytes, uploads)
        self.assertEqual(before, self.fixture.authority_fingerprint())

    def test_chest_popup_uses_the_received_finish_and_retains_rendered_bonuses(self):
        from worldseed.entities.components import Position
        from worldseed.sim.commands import TakeFromContainerCommand
        from worldseed.ui.pickup_notice import DETAIL_MS, LIFETIME
        sim, term = self.fixture.sim, self.term
        box, = sim.state.containers.values()
        self.assertIn(box.source_id, sim.registry.structures)
        sim.entities.get(sim.player_id, Position).value = sim.player_pos.moved(-1, 1)
        iid = 'core:iron_sword'
        box.items[iid] = 1
        piece = sim.artifacts.create(iid, 'smith', 0, owner='container:'+box.uid, origin='craft',
                                     material_override='core:steel', quality_hint=99)
        self.present()
        sim._gathered_callback = term.present_gathered
        sim.execute(TakeFromContainerCommand(sim.player_id, iid, 1, box.uid))
        before = self.fixture.authority_fingerprint()
        with patch.object(term, '_panel_item_sprite', wraps=term._panel_item_sprite) as sprite:
            self.present()
            notice = term._pickups
            self.assertEqual(notice.heading, 'CHEST LOOT')
            self.assertEqual(notice.duration, LIFETIME + DETAIL_MS)
            self.assertTrue(any(call.args[0] == iid and call.args[2] == piece.material
                                for call in sprite.call_args_list if len(call.args) > 2))
            retained = term._pickup_layer.texture
            uploads = term._ui_gpu.upload_bytes
            notice.started -= LIFETIME
            term._composite()
            self.assertIs(term._pickups, notice)
            self.assertIs(term._pickup_layer.texture, retained)
            notice.started -= DETAIL_MS
            term._composite()
            self.assertIsNone(term._pickups)
            self.assertEqual(term._ui_gpu.upload_bytes, uploads)
        self.assertEqual(self.fixture.authority_fingerprint(), before)

    def test_player_counter_retains_panel_and_never_changes_authority(self):
        self.present()
        term = self.term; pg = term.pg
        before = self.fixture.authority_fingerprint()
        # Exercise the actual GL departing-art branch using only the detached
        # captured view; no resource/terrain/simulation state is edited.
        cell, feature = next((cell,feature) for cell,feature in term._snapshot.resources
            if any(row.visual_id.startswith(f'feature:{cell[2]}:{cell[0]}:{cell[1]}:{feature.feature_id}:')
                   for row in term._world_commands))
        px,py,_ = term._snapshot.viewer.cell
        term._begin_action_progress(GatherCommand(1,cell[0]-px,cell[1]-py),20)
        self.assertIsNotNone(term._action_resource_fade)
        original_commands = term._world_commands
        fading_ids = {row.visual_id for row in term._action_resource_fade.commands}
        term._world_commands = tuple(row for row in original_commands if row.visual_id not in fading_ids)
        term._action_progress_fraction = .5
        with patch.object(term._world_renderer,'draw',wraps=term._world_renderer.draw) as draw:
            term._composite()
        rendered = draw.call_args.args[0]
        self.assertTrue(any(row.visual_id.startswith('action-fade:') for row in rendered))
        self.assertEqual(rendered[-1].visual_id,'actor:gpu-viewer')
        term._world_commands = original_commands
        term._end_action_progress()
        box = term._action_progress_rect()
        self.assertTrue(term._gpu_viewport.contains(box))
        x,y = term._snapshot.camera.to_screen(term._snapshot.viewer)
        self.assertLess(box.bottom, y+term._gpu_viewport.y)
        term._current_presentation='crafting_unified'
        term._floating_panels['crafting']={'x':640,'y':90,'w':220,'h':150}
        panel=pg.Rect(640,90,220,150)
        pg.draw.rect(term.screen,(75,65,42),panel)
        ticks=[]; counters=[]
        draw=term._draw_action_progress
        def record(command,label,elapsed,total,fraction):
            counters.append((elapsed,total,fraction,term._action_progress_rect()))
            return draw(command,label,elapsed,total,fraction)
        with patch('worldseed.ui.action_progress.visual_duration',return_value=.18), \
                patch.object(term,'_draw_action_progress',side_effect=record):
            term.present_timed_action(CraftCommand(1,'core:axe'),20,ticks.append,self.present)
        self.assertEqual(sum(ticks),20)
        self.assertTrue(counters)
        self.assertEqual(counters[-1][:3],(20,20,1.))
        self.assertEqual(tuple(term.screen.get_at((670,110)))[:3],(75,65,42))
        self.assertEqual(self.fixture.authority_fingerprint(),before)
        self.assertIsNone(term._action_resource_fade)
        # Projection follows a newly captured resized window, not old pixels.
        term._resize(640,480); self.present()
        self.assertTrue(term._gpu_viewport.contains(term._action_progress_rect()))


if __name__ == '__main__':
    unittest.main()
