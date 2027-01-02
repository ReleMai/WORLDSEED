"""Regressions for the loading survey, mouse gestures and indoor stride."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from worldseed.config import REALTIME_SECONDS_PER_GAME_MINUTE
from worldseed.core.coords import WorldPos
from worldseed.presentation.local_sound import foot_surface, ROOT
from worldseed.systems import rummage
from worldseed.systems.interior_state import UNIT
from worldseed.systems.state import pos_key
from worldseed.ui import indoor_motion, resource_orders, arrival_loading
from worldseed.ui.rummage import BAG, Loose, collision, scatter


class FieldInteractions(TestCase):
    def test_startup_paints_before_first_chunk_without_preparing_one(self):
        status = arrival_loading.Progress()
        world = NS(generator=NS(regional_terrain=lambda p:"core:sand" if p.x>=0 else "core:forest"))
        status.survey(world,WorldPos(0,0,0))
        ink = [r[-1] for r in status.cells]
        self.assertEqual(225,sum(c is not None for c in ink))
        self.assertNotIn(None,ink[:round(.21*len(ink))])
        self.assertEqual(2,len(set(ink[:140])))

    def test_surface_samples_and_cues(self):
        for cell,key in (("sand","sand"),("sandy_gravel_riverbank","grit"),("marsh","mud"),
                         ("water","water"),("snow","snow"),("forest","grass")):
            self.assertEqual(key,foot_surface("core:"+cell))
            for foot in (1,2):
                self.assertTrue((ROOT/f"{key}{foot}.wav").is_file())
        for key in ("throw","rattle","shard","kiln"):
            self.assertGreater((ROOT/f"{key}.wav").stat().st_size,1000)

    def test_walk_cycle_continues_past_the_initial_step_and_turns(self):
        unit = UNIT//2
        before = indoor_motion.Stride((0,0),0,((unit,0),))
        stride = indoor_motion.Stride((unit,unit),1,())
        with patch.object(indoor_motion,"floor_voids",return_value=()), \
                patch.object(indoor_motion,"segment_clear",return_value=True):
            stride.follow(before,2.,NS())
        phases, headings = set(), set()
        for i in range(60):
            x,y = stride.point(2+i*REALTIME_SECONDS_PER_GAME_MINUTE/60)
            self.assertTrue(y==0 or x==unit)
            phases.add(stride.phase)
            headings.add(stride.heading)
        self.assertGreaterEqual(len(phases),6)
        self.assertEqual({(1,0),(0,1)},headings)
        self.assertEqual((unit,unit),stride.point(3+REALTIME_SECONDS_PER_GAME_MINUTE))

    def test_clay_drag_uses_visible_nodes_only_and_respects_tool_blocks(self):
        p = WorldPos(0,0,0)
        feature = NS(feature_id="core:clay_bank",stage="mature")
        reads = []
        def read(q):
            reads.append(q.x)
            return feature
        sim = NS(player_pos=p,visible_tiles_set={pos_key(x,0,0) for x in (1,2)},
                 resources=NS(prepared_feature_at=read,
                    harvest_preview=lambda q,*a,**k:(q.x==1,"tool required",12,{})),
                 registry=NS(resources={feature.feature_id:NS(tags=(),name="Clay bank",required_tool_tag="")}),
                 combat_active=lambda:False,_work_minutes=lambda base,**kwargs:base)
        ctx=NS(sim=sim,entities=NS(get=lambda *a:None),player_id=1)
        self.assertEqual(({(1,0):feature},1),resource_orders.select_area(ctx,(3,0),(1,0)))
        self.assertEqual([1,2],reads)

    def test_noise_load_and_hand_control(self):
        cup = NS(mass_g=200,volume_ml=300)
        jug = NS(mass_g=1550,volume_ml=2400)
        state = NS()
        load,shake,_ = rummage.control(state,jug,False,2,2,1)
        strong,steady,_ = rummage.control(state,jug,False,7,7,5)
        self.assertGreater(strong,load)
        self.assertLess(steady,shake)
        self.assertLess(rummage.control(state,cup,False,2,2,1)[1],shake)
        with patch.object(rummage,"clatter") as sound:
            for reason in ("rim","clutter","drop"):
                rummage.bump(NS(state=state),"cup",reason)
            self.assertEqual([48,65,100],[args.args[2] for args in sound.call_args_list])

    def test_single_fast_release_cannot_skip_a_wall_or_clutter(self):
        obj=Loose("jug",(360,160),23,1)
        obstacle=Loose("",(359,280),21,2)
        self.assertEqual("clutter",collision(obj.xy,BAG,obj,(obj,obstacle)))
        self.assertEqual("rim",collision(obj.xy,(186,480),obj,(obj,)))
        self.assertEqual("",collision(obj.xy,BAG,obj,(obj,)))
        self.assertEqual("drop",collision(obj.xy,(360,555),obj,(obj,)))

    def test_each_roll_uses_one_bounded_set_and_keeps_a_way_out(self):
        ids = {str(i):NS(volume_ml=3000) for i in range(25)}
        sim = NS(seed=91,clock=NS(minute=22),turn=15,registry=NS(items=ids))
        for minute in range(60):
            sim.clock.minute = minute
            loose = tuple(scatter(sim,"chest",ids))
            self.assertEqual(6,len({p.item for p in loose if p.item}))
            self.assertGreater(len(loose),60)
            self.assertTrue(any(p.depth<0 for p in loose))
            for good in (p for p in loose if p.item):
                self.assertTrue(any(q.depth>0 and
                    sum((a-b)**2 for a,b in zip(good.xy,q.xy))<(good.radius+q.radius)**2
                    for q in loose))
            self.assertEqual(loose,tuple(scatter(sim,"chest",reversed(ids))))
            for p in loose:
                if p.item:
                    col = round((p.xy[0]-101)/129)
                    aisle = 101+129*min(3,col)+65
                    path = (p.xy,(aisle,p.xy[1]),(aisle,345),(360,345),BAG)
                    for a,b in zip(path,path[1:]):
                        self.assertEqual("",collision(a,b,p,loose),(minute,a,b,p))
