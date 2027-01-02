import unittest
from random import Random
from types import SimpleNamespace as NS
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core import daylight
from worldseed.entities.components import Vitals
from worldseed.presentation.road_motion import sample
from worldseed.presentation.worldspace import WorldFoot
from worldseed.systems import market_counter, moodlets, road_parties, rummage
from worldseed.systems.interior_visibility import _visible_floor_rects
from worldseed.systems.state import FactionState, LivingWorldState, NPCState


def walker(uid, x=1):
    n = NPCState(uid,uid,26,'farmer',[],x,1,0,'s','f')
    n.tasks = [dict(kind="move",x=20,y=1)]
    return n


class WinterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.sim = NS(state=self.state,registry=self.registry)

    def test_mood_rails_and_clock(self):
        v = Vitals()
        v.hp, v.hunger, v.stamina, v.thirst = 30,80,10,80
        moods = moodlets.active(self.state,v,0)
        self.assertEqual(-20,moodlets.bonus(moods,"vigor"))
        self.assertIn("Badly wounded",[m.title for m in moods])
        v.hunger = 4
        moodlets.remember(self.state,"meal",100)
        before = self.state.to_dict()
        self.assertIn("Full belly",[m.title for m in moodlets.active(self.state,v,189)])
        self.assertNotIn("Full belly",[m.title for m in moodlets.active(self.state,v,190)])
        self.assertEqual(before,self.state.to_dict())
        self.assertEqual({"meal":190},LivingWorldState.from_dict(before).mood_until)
        before.pop("mood_until")
        self.assertEqual({},LivingWorldState.from_dict(before).mood_until)
        rows = [(i,i-2,i+1,-3) for i in range(-15,22)]
        self.assertEqual(daylight.mood_reference(rows),daylight.mood_effects(rows))

    def test_badge_generation_is_order_independent_and_saved(self):
        def banners(order):
            return {key:FactionState(key,key,"core:river") for key in order}
        self.state.factions = banners("abcdef")
        compare = banners("fedcba")
        for k,faction in LivingWorldState.from_dict(self.state.to_dict()).factions.items():
            self.assertEqual(compare[k].badge_id,faction.badge_id)
            self.assertIn(faction.badge_id,range(216))

    def test_native_floor_patch_matches_reference_at_partial_edges(self):
        r = Random(44)
        for i in range(14):
            w,h = r.randint(6,19)*500+r.choice((0,1,150)),r.randint(6,18)*500
            walls = tuple((x:=r.randrange(w-51),y:=r.randrange(h-51),
                           x+r.randrange(1,1900),y+r.randrange(1,1700)) for _ in range(8))
            args = w,h,walls,r.randrange(w),r.randrange(h),23000,(),None
            calc = _visible_floor_rects.__wrapped__
            with patch.object(daylight,"native",return_value=None):
                expected = calc(*args)
            self.assertEqual(calc(*args),expected)

    def test_close_once_and_preserve_stock(self):
        n = walker("merchant")
        items = market_counter.GOODS[:3]
        town = NS(uid="s",stocks=dict.fromkeys(items,5))
        for time in (1110,1125,1130,1140):
            market_counter.pack_up(self.sim,n,town,time)
        self.assertEqual(2,sum(n.inventory.values()))
        self.assertEqual([5]*3,[town.stocks[i]+n.inventory.get(i,0) for i in items])

    def test_group_regroups_shares_and_splits(self):
        a,b = walker("a",5),walker("b")
        a.inventory["core:bread"] = 2
        b.hunger = 80
        self.assertEqual({"a"},road_parties.coordinate(self.sim,[b,a],6))
        self.assertFalse(b.inventory)
        b.x = 4
        self.assertEqual(set(),road_parties.coordinate(self.sim,[a,b],7))
        self.assertEqual([1,1],[n.inventory.get("core:bread") for n in (a,b)])
        self.sim.npcs = NS(tick_managed_npcs=lambda _: (a,b))
        self.sim.clock,self.sim.player_pos = NS(minute=8),None
        self.assertEqual({"b"},road_parties.escort(self.sim,a))
        b.tasks[0]["x"] = 8
        self.assertFalse(road_parties.escort(self.sim,a))

    def test_movement_loses_tracks_behind_fog(self):
        uid = "actor:caravan:west:guard:0"
        previous = {uid:NS(foot=WorldFoot(1,1),at=0.)}
        dest = {uid:(WorldFoot(2,1),None)}
        snap = NS(current_cells={(1,1,0),(2,1,0)})
        travel = sample({},previous,dest,snap,.4)
        self.assertAlmostEqual(-.5,travel[uid].offset(.6)[0])
        snap.current_cells.remove((1,1,0))
        self.assertFalse(sample(travel,previous,dest,snap,.6))

    def test_noise_wakes_but_does_not_convict(self):
        n = walker("sleeper")
        self.state.npcs[n.uid] = n
        actor = NS(action="sleeping")
        self.sim.seed,self.sim.turn,self.sim.clock = b"w",1,NS(minute=30)
        self.sim._message = lambda message: None
        self.sim.interiors = NS(player_presence=lambda:NS(x=10,y=15),current_plan=lambda:NS(uid="room"),
            actors_in_space=lambda _: [(n.uid,actor)],_household_route=lambda *args:None)
        rummage.disturb(self.sim,NS(noise=50,item_id="core:bread"))
        self.assertEqual("investigating noise",actor.action)
        self.assertEqual("room",n.memories[-1]["subject"])
        self.assertFalse(self.state.player_crime_heat)
        self.assertFalse(rummage.investigate(self.sim,n,36,NS(uid="room"),actor))

    def test_save_verifier_rejects_bad_clock_badge_and_disposition(self):
        from worldseed.persistence.validation import validate_sim_state
        from worldseed.systems.state import TheftRecordState
        self.state.factions["f"] = FactionState("f","Foresters","core:river")
        self.state.theft_records["x"] = TheftRecordState("x","s","player","m","core:bread",1,4,123)
        raw = self.state.to_dict()
        raw["mood_until"] = {"meal":-4}
        raw["factions"]["f"]["badge_id"] = 216
        raw["theft_records"]["x"]["outcome"] = "typo"
        issues = " ".join(validate_sim_state(raw))
        for err in ("moodlet clocks","faction badge","theft outcome"):
            self.assertIn(err,issues)

    def test_lamp_brackets_face_into_room(self):
        from worldseed.systems.illumination import lamp_mount
        wall = lambda x,y,w,h:NS(x=x,y=y,w=w,h=h)
        plan = NS(width=5000,height=5000,function="barracks",walls=[
            wall(0,0,5000,100),wall(4900,0,100,5000),wall(0,4900,5000,100),wall(0,0,100,5000)])
        for x,y,expected in [(2000,400,(2100,180,0)),(400,2000,(180,2100,1)),
                             (2000,4300,(2100,4820,2)),(4300,2000,(4820,2100,3))]:
            self.assertEqual(expected,lamp_mount(plan,wall(x,y,200,200)))

    def test_glass_admits_only_visible_exterior_feet(self):
        from worldseed.presentation.room_lights import passers_by
        n = walker("local")
        hidden = walker("other",2)
        self.sim.npcs = NS(indexed_npcs_in_rect=lambda *area:(n,hidden))
        glass = [(1800,((1,1,1,1,"street"),))]
        with patch("worldseed.presentation.live_gpu_scene.npc_look",return_value="look"):
            first = passers_by(self.sim,glass)
            self.assertEqual(["local"],[row[1] for row in first])
            n.fx = .86
            self.assertNotEqual(first,passers_by(self.sim,glass))
            self.state.interior_actors[n.uid] = object()
            self.assertFalse(passers_by(self.sim,glass))

    def test_road_samples_are_distinct_and_present(self):
        from worldseed.presentation.local_sound import paving, ROOT
        cell = NS(road_ids=("west",))
        self.sim.settlement_physicalization = NS(cell_at=lambda pos:cell)
        self.sim.player_pos = None
        shot = NS(viewer=WorldFoot(1,1),interior=False,current_cells={(1,1,0)})
        banks = set()
        for road in "footpath dirt_lane cart_road gravel_road plank_road cobble_road stone_road bridge_approach dock_walk".split():
            cell.ground_piece_id = "core:"+road+"_piece"
            name = paving(self.sim,shot,"")
            banks.add(tuple((ROOT/(name+n+".wav")).read_bytes() for n in ("1","2")))
        self.assertEqual(9,len(banks))

    def test_indoor_pickup_route_walks_and_can_stop(self):
        from worldseed.ui.floor_gather import walk
        from worldseed.sim.commands import MoveCommand
        actor = NS(x=3000,y=3000)
        plan = NS(piles=[NS(uid="box",x=6000,y=3000,items={"core:bread":1})])
        self.sim.combat_active = lambda:False
        self.sim.interiors = NS(player_presence=lambda:actor)
        def commit(cmd):
            if isinstance(cmd,MoveCommand):
                actor.x += 180*cmd.dx
            else:
                self.assertLessEqual(6000-actor.x,1400)
                plan.piles.clear()
        self.sim.execute = commit
        animation = NS(interrupted=lambda:actor.x>3200,paint=lambda:None,clock=NS(tick=lambda n:None))
        with patch("worldseed.ui.floor_gather.interior_path",return_value=[(6000,3000)]), \
                patch("worldseed.systems.interiors.segment_clear",return_value=True):
            self.assertIn("Stopped",walk(self.sim,1,plan,actor,{"box"},animation))
            self.assertTrue(plan.piles)
            animation.interrupted = lambda:False
            self.assertIn("1 floor",walk(self.sim,1,plan,actor,{"box"},animation))
            self.assertFalse(plan.piles)

    def test_regional_house_returns_and_windows(self):
        import pygame as pg
        from worldseed.presentation.regional_art import STYLES, wing
        for style in STYLES:
            glass = pg.Surface((248,224),pg.SRCALPHA)
            front = wing(pg,style,"residence",glass.get_size(),5,{2},None,uid="village",windows=glass)
            self.assertIsNotNone(front,style)
            self.assertTrue(pg.mask.from_surface(glass,1).count(),style)
            side = wing(pg,style,"residence",(40,160),1,{},None,uid="village")
            self.assertIsNotNone(side,style)
            if style != "dune_court":
                for x in (0,39):
                    self.assertTrue(any(side.get_at((x,y)).a for y in range(90,160)))

    def test_three_church_cues_and_slow_lift(self):
        from worldseed.presentation.score import POOLS,context
        from worldseed.ui.rummage import risk
        from worldseed.ui.portrait_rail import TITLES
        self.assertEqual(3,POOLS["church"])
        self.assertEqual(POOLS,{k:len(v) for k,v in TITLES.items()})
        self.assertEqual("church",context(NS(interior=True,interior_scene=NS(function="temple")),self.sim,False))
        self.assertEqual([0,10,100],[risk(s) for s in (90,260,720)])
