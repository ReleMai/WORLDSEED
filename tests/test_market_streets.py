"""NPC movement and speech follow visible people and the stock they can reach."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.systems import listening, town_talk
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.interiors import interior_path
from worldseed.systems.state import SettlementState
from worldseed.ui import indoor_motion, speech_bubbles
from worldseed.ui.interior_view import InteriorCamera
from worldseed.world.regional_plan import StructurePlanState


class FloorMovement(TestCase):
    def setUp(self):
        self.plan = InteriorPlan("shop", "house", "door", 0, 0, 0, 8000, 6000, version=4)
        self.player = InteriorActor("shop", 1000, 1200)
        self.actor = InteriorActor("shop", 1000, 1000)
        self.term = NS(_local_motion=NS(settle=False))
        self.sim = NS(clock=NS(minute=720), interiors=NS(player_presence=lambda: self.player),
                      state=NS(interior_actors={"resident": self.actor}))
        self.enterContext(patch.object(indoor_motion, "interior_ambient", return_value=100))

    def sample(self, now):
        return indoor_motion.software_actors(self.term, self.sim, self.plan, self.player,
                                              [("resident", self.actor)], now)[0][1]

    def test_distance_search_chooses_near_end_in_both_directions(self):
        self.plan.walls = [InteriorRect(3600, 2200, 800, 1600)]
        for a, b in ((1000, 7000), (7000, 1000)):
            path = interior_path(self.plan, (a,3700), (b,3700))
            self.assertEqual([p[1] for p in path], [4005,4005,3700])

    def test_preserves_corner_and_rejects_changed_walls(self):
        self.actor.waypoints = [[1500,1000], [1500,2300]]
        self.sample(0)
        self.actor.x, self.actor.y = 1500, 1500
        self.actor.waypoints.pop(0)
        self.sim.clock.minute += 1
        before = self.actor.to_dict()
        self.sample(1)
        corner = self.sample(1.75)
        self.assertEqual((corner.x,corner.y), (1500,1000))
        self.assertEqual(self.sample(2.125).y,1250)
        self.assertEqual(self.actor.to_dict(),before)
        self.assertIs(self.sample(2.5),self.actor)
        self.plan.walls = [InteriorRect(1900, 0, 10, 3000)]
        self.sim.clock.minute += 1
        self.actor.x = 2500
        self.assertIs(self.sample(3),self.actor)
        self.assertFalse(self.term._indoor_redraw)

    def test_disappearance_floor_change_and_fast_forward_snap(self):
        self.sample(0)
        self.actor.x += 500
        self.sim.clock.minute += 10
        self.assertIs(self.sample(1),self.actor)
        self.sim.clock.minute += 1
        self.actor.x += 500
        self.term._reduced_motion = True
        self.assertIs(self.sample(2),self.actor)
        self.term._reduced_motion = False
        self.assertIs(self.sample(3),self.actor)
        self.sim.clock.minute += 1
        self.actor.x += 500
        indoor_motion.sample(self.term,self.sim,self.plan,self.player,[],4)
        self.assertIs(self.sample(5),self.actor)

    def test_gpu_admitted_stride_moves_the_click_mask_with_the_sprite(self):
        import pygame
        self.term.pg = pygame
        scene = NS(actors=[NS(uid="npc:resident")], objects=[], space_id="shop",
                   tiles=[NS(bounds=(0,0,8000,6000))])
        ctx = dict(scene=scene, sim=self.sim, plan=self.plan, camera=InteriorCamera(0,0,.04,0,0),
                   used=pygame.Rect(0,0,400,400))
        def frame(now):
            x = self.actor.x*.04
            body = (x-10,0,x+10,40)
            cmd = SpriteCommand("interior-actor:npc:resident","skin",1,b"\xff"*16,2,2,body,(body,))
            return indoor_motion.gpu_steps(self.term,ctx,(cmd,),now)[0]
        frame(1)
        self.actor.x = 2000
        self.sim.clock.minute += 1
        frame(2)
        halfway = frame(2.75)
        self.assertEqual(halfway.bounds,(50,0,70,40))
        self.assertEqual(ctx["object_regions"][0]["rect"].centerx,60)
        self.assertEqual(frame(3.5).bounds,(70,0,90,40))
        self.assertEqual(ctx["object_regions"][0]["rect"].centerx,80)


class StreetVoices(TestCase):
    def setUp(self):
        self.sim, self.a, self.b, _ = training_ground(self)
        self.town = SettlementState("town","Hill",0,0,10,10,12,"","","")
        self.a.settlement_id = self.b.settlement_id = self.town.uid
        self.sim.state.settlements[self.town.uid] = self.town

    def test_calls_real_stock_only_while_tending_the_booth(self):
        sim, seller = self.sim, self.b
        seller.occupation, seller.workplace_id = "merchant", "booth"
        site = StructurePlanState("booth", "ward", "core:generated_market", "market",
                                  building_form="street_stall", footprint=[(seller.x,seller.y)])
        sim.settlement_physicalization._structures["booth"] = site
        self.town.property_owners["booth"] = seller.uid
        seller.inventory["core:iron_ore"] = 4
        self.town.stocks["core:bread"] = 200
        sim.clock.minute = sim.state.clock_minute = 648
        listening.sample(sim)
        call, = speech_bubbles.active(sim)
        self.assertEqual((call.uid,call.tone,call.emoji),(seller.uid,"shout","coin"))
        self.assertIn("iron ore",call.text.lower())
        self.assertNotIn("bread",call.text.lower())
        seller.x += 3
        self.assertFalse(town_talk.hawker(sim,seller,1))
        seller.x -= 3
        seller.inventory.clear()
        self.assertFalse(town_talk.hawker(sim,seller,1))

    def test_smith_workshop_shortfall_generates_four_alternating_turns(self):
        sim = self.sim
        self.b.assigned_process_id = "core:iron_smelt"
        self.town.stocks["core:iron_ore"] = 1
        sim.clock.minute = sim.state.clock_minute = 640
        with patch.object(listening,"hash_u64",return_value=1):
            listening.sample(sim)
        self.assertEqual(len(sim.heard_speech),4)
        rows = []
        for offset in (0,2,4,6):
            sim.clock.minute = 640+offset
            row, = speech_bubbles.active(sim)
            rows.append(row.uid)
        self.assertEqual(rows,[self.a.uid,self.b.uid]*2)
        self.assertIn("Another 1",sim.heard_speech[-1].text)
        self.assertEqual(sim.state.player_skill_checks["listening"],1)
