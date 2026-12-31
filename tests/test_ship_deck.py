"""Real command routing, collision, navigation, and persistence on a moving deck."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import _validate_interiors
from worldseed.sim.commands import ShipCommand, ExitInteriorCommand, MoveCommand
from worldseed.systems.fleet_state import MerchantShip, valid_fleet
from worldseed.systems.state import LivingWorldState, SettlementState
from worldseed.systems import ship_deck
from worldseed.ui import ship_deck as ui


class ShipDeck(TestCase):
    def setUp(self):
        sim, _ = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a, **kw: None
        self.sim = sim
        self.ctx = NS(sim=sim,player_id=sim.player_id)
        self.ship = ship = MerchantShip("ship:1","A","A","A")
        sim.state.merchant_ships[ship.uid] = ship
        piers = {"A":NS(pier=WorldPos(9,9)),"B":NS(pier=WorldPos(16,16))}
        for uid,site in piers.items():
            sim.state.settlements[uid] = SettlementState(uid,"Hidden town",0,0,site.pier.x,site.pier.y,45,"","","")
        docks = patch("worldseed.systems.dock_work.site_at",side_effect=lambda e,p: piers.get(p))
        docks.start()
        self.addCleanup(docks.stop)

    def act(self, action):
        return self.sim.execute(ShipCommand(1,self.ship.uid,action)).chat_reply

    def test_enter_interact_and_esc_from_log_preserve_ship_state(self):
        sim = self.sim
        original = sim.state.to_dict()
        self.assertEqual(ui.actions(sim),[("vessel:ship:1","Merchant ship 1 · gangway")])
        self.assertEqual(app._action_palette(self.ctx,_fake_term(["1","ESC","ESC"]),group="interact"),"")
        rows, _ = app._world_context_menu(self.ctx,_fake_term([]),sim.player_pos,preview=True)
        self.assertIn("vessel:ship:1",dict(rows))
        self.assertNotIn("vessel:ship:1",dict(ui.actions(sim,target=WorldPos(9,10))))
        self.assertEqual(original,sim.state.to_dict())
        self.assertIn("Aboard",app._action_palette(self.ctx,_fake_term(["1","1"]),group="interact"))
        self.assertNotIn("Hidden town",ui.log(sim,self.ship))
        snapshot = sim.state.to_dict()
        keys = ["1","3","ESC","ESC","ESC"]
        app._action_palette(self.ctx,_fake_term(keys,size=(40,12)),group="interact")
        self.assertEqual(snapshot,sim.state.to_dict())
        self.assertTrue(valid_fleet(snapshot))
        self.assertEqual(_validate_interiors(snapshot),[])
        self.assertEqual(LivingWorldState.from_dict(snapshot).to_dict(),snapshot)
        snapshot["merchant_ships"].clear()
        self.assertFalse(valid_fleet(snapshot))

    def test_boarding_range_collision_and_landing_at_another_port(self):
        sim, ship = self.sim,self.ship
        position = sim.entities.get(1,Position)
        position.value = WorldPos(6,7)
        self.assertFalse(ui.actions(sim))
        self.assertIn("out of reach",self.act("board"))
        position.value = WorldPos(9,9)
        sim.execute(ShipCommand(2,ship.uid,"board"))
        self.assertIsNone(sim.interiors.player_presence())
        self.assertIn("Aboard",self.act("board"))
        plan = sim.interiors.current_plan()
        player = sim.interiors.player_presence()
        ship.destination,ship.lane,ship.required = "B","sea:1",12000
        sim.execute(ExitInteriorCommand(1))
        self.assertEqual(player,sim.interiors.player_presence())
        self.assertIn("At sea",self.act("leave"))
        self.assertIn("forward",self.act("helm"))
        sim.execute(MoveCommand(1,0,-1))
        self.assertLess(player.y,plan.entry_y)
        for _ in range(52):
            sim.interiors.move_player(0,-1)
        self.assertGreater(player.y,6950)
        self.assertLess(player.y,7500)
        self.assertEqual(position.value,WorldPos(9,9))
        ship.port, ship.destination, ship.lane, ship.required = "B","","",0
        self.assertIn("exit doorway",self.act("leave"))
        for _ in range(46):
            sim.interiors.move_player(0,1)
        with patch.object(sim,"_prepared_shell_landing",return_value=False):
            self.assertIn("No clear",self.act("leave"))
        self.assertEqual(position.value,WorldPos(9,9))
        self.assertIn("shore",self.act("leave"))
        self.assertEqual(position.value,WorldPos(16,16))
        self.assertIsNone(sim.interiors.player_presence())

    def test_repair_requires_real_supplies_and_helm_costs_watch(self):
        sim, ship = self.sim,self.ship
        self.act("board")
        player = sim.interiors.player_presence()
        ship.condition = 15
        self.assertIn("hatch",self.act("patch"))
        player.x,player.y = 2900,9000
        inv=sim.entities.get(1,Inventory)
        self.assertIn("need",self.act("patch"))
        self.assertEqual(inv.count("core:wood"),3)
        inv.add("core:plant_cordage",1)
        self.assertIn("patched",self.act("patch"))
        self.assertEqual(ship.condition,40)
        self.assertEqual(inv.count("core:wood"),1)
        self.assertEqual(inv.count("core:plant_cordage"),0)
        player.x,player.y = 4000,2550
        self.assertIn("moored",self.act("helm"))
        ship.destination,ship.lane,ship.required = "B","sea:1",100000
        minute = sim.clock.minute
        self.assertIn("steer",self.act("helm"))
        self.assertEqual(sim.clock.minute,minute+60-minute%60)
        self.assertEqual(ship.helm_until,sim.clock.minute)
        self.assertTrue(ship.held)

    def test_gpu_uses_same_deck_and_signed_crew_without_writing(self):
        try:
            import pygame
        except ImportError:
            self.skipTest("pygame optional")
        from tests.test_gpu_interiors import Materials
        from worldseed.presentation.live_gpu_scene import capture_live_scene, player_foot
        from worldseed.presentation.worldspace import WorldCamera
        from worldseed.systems.state import NPCState
        sim,ship = self.sim,self.ship
        self.act("board")
        actor = sim.interiors.player_presence()
        actor.x,actor.y = 4000,2550
        npc = NPCState("npc:pilot","Undiscovered",38,"sailor",[],9,9,0,"A","")
        npc.tasks = [dict(kind="aboard",dock_ship=ship.uid,post="captain")]
        sim.state.npcs[npc.uid] = npc
        ship.enlisted["captain"] = ship.captain = npc.uid
        mats = Materials()
        mats.pg = pygame
        before = sim.state.to_dict()
        self.assertNotIn(npc.name,ui.log(sim,ship))
        camera = WorldCamera(player_foot(sim),1920,1080,68)
        snapshot = capture_live_scene(sim,camera)
        scene = snapshot.interior_scene
        self.assertEqual([a.uid for a in scene.actors],["npc:"+npc.uid])
        frame = snapshot.gpu_frame(materials=mats,registry=sim.registry,resource_style=lambda _: {})
        self.assertEqual(frame.ground[0].visual_id,"deck-water")
        self.assertIn("interior:"+ship.uid+":helm",[o.visual_id for o in frame.scenery])
        self.assertEqual(before,sim.state.to_dict())
        self.assertNotIn(npc.uid,sim.state.interior_actors)
        npc.tasks[0]["dock_ship"] = "ship:other"
        self.assertFalse(list(ship_deck.crew_on_deck(sim,sim.interiors.current_plan())))
