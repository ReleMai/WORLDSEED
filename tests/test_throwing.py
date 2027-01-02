"""Rehearsing a pull is free. Only a confirmed lift or unloading is felt."""
from types import SimpleNamespace
from unittest import TestCase, mock

from tests.test_dev85_party import training_ground
from tests.test_wheel import workshop
from worldseed.core import daylight
from worldseed.entities.components import Vitals
from worldseed.sim.commands import UseInteriorFurnitureCommand as Use
from worldseed.systems import kilns, moodlets, pottery as clay
from worldseed.systems.interior_state import InteriorFurniture
from worldseed.systems.state import LivingWorldState
from worldseed.ui import pottery as ui


class ThrowingTests(TestCase):
    def setUp(self):
        import pygame as pg
        pg.font.init()
        self.sim,*_ = training_ground(self)
        self.bag = workshop(self.sim)
        self.ctx = SimpleNamespace(sim=self.sim,registry=self.sim.registry,player_id=self.sim.player_id)
        self.term = SimpleNamespace(pg=pg,screen=pg.Surface(tuple(n+12 for n in ui.SIZE)))

    def pull(self, correct):
        bench = ui.Bench(self.ctx,self.term)
        bench.grip = "clay"
        bench.speed_milli = bench.targets[0]*1000
        for band in reversed(range(clay.BANDS)):
            if correct:
                bench.speed_milli = bench.work.targets(band)[0]*1000
            y = round(bench.top+band*bench.pattern.height/(clay.BANDS-1))
            point = ui.AXIS+bench.work.target[band],y
            bench.contact(point)
            bench.contact(point)
        return bench

    def test_pulls_are_contact_driven_and_replay_the_preview(self):
        sim = self.sim
        before = sim.state.to_dict()
        fixed,adjusted = self.pull(False),self.pull(True)
        self.assertEqual(len(fixed.work.contacts),clay.BANDS)
        self.assertEqual(fixed.work.contacts,self.pull(False).work.contacts)
        self.assertGreater(len({c[2] for c in fixed.work.contacts}),3)
        self.assertLess(len(fixed.work.steady),18)
        for band,_,_,angle,wet in fixed.work.contacts:
            self.assertEqual((angle,wet),fixed.work.targets(band)[1:])
        self.assertGreater(adjusted.work.quality,fixed.work.quality)
        self.assertEqual(len(adjusted.work.steady),clay.BANDS)
        self.assertEqual(len({adjusted.work.targets(i) for i in range(clay.BANDS)}),3)
        last = adjusted.speed_milli
        for phase in (0,1,5):
            adjusted.phase = phase
            adjusted.draw()
        self.assertEqual(last,adjusted.speed_milli)
        self.assertEqual(before,sim.state.to_dict())
        sim.execute(Use(sim.player_id,"wheel","throw",clay.POT,tuple(adjusted.work.contacts)))
        self.assertEqual(sim.state.unfired_vessel["profile"],adjusted.work.widths)
        self.assertEqual(sim.state.unfired_vessel["quality"],adjusted.work.quality)
        self.assertIn("centred",sim.state.mood_until)
        sim.state.player_skills["pottery"] = 10
        trained = self.pull(False)
        self.assertEqual(len({c[2] for c in trained.work.contacts}),1)
        self.assertNotEqual(trained.work.targets(0),trained.work.targets(24))

    def test_taps_holds_pressure_and_restart(self):
        pg = self.term.pg
        bench = ui.Bench(self.ctx,self.term)
        bench.draw()
        self.assertFalse(any(type(k) is int for k in bench.buttons))
        bench.drive_key(pg.K_e,True)
        bench.drive_key(pg.K_e,True)  # OS repeat
        self.assertEqual(bench.rpm,ui.START_RPM+ui.TAP_RPM)
        bench.advance(500)
        self.assertEqual(bench.rpm,ui.START_RPM+ui.TAP_RPM+12)
        bench.drive_key(pg.K_e,False)
        bench.drive_key(pg.K_q,True)
        for _ in range(20):
            bench.advance(25)
        bench.drive_key(pg.K_q,False)
        self.assertEqual(bench.rpm,ui.START_RPM)
        bench.advance(2000)
        self.assertEqual(bench.rpm,ui.START_RPM)
        bench.grip = "clay"
        bench.contact((ui.AXIS+78,ui.BASE))
        pressure = bench.speed_milli
        bench.advance(1000)
        self.assertEqual(pressure-bench.speed_milli,4000)
        bench.drive_key(pg.K_q,True)
        bench.advance(3000)
        self.assertEqual(bench.rpm,0)
        bench.contact((ui.AXIS+92,bench.top))
        self.assertEqual(len(bench.work.contacts),1)
        bench.drive_key(pg.K_q,False)
        bench.drive_key(pg.K_e,True)
        bench.advance(6000)
        self.assertEqual(bench.rpm,100)
        bench.contact((ui.AXIS+92,bench.top))
        self.assertEqual(bench.work.touched,{0,24})
        bench.begin(clay.POT)
        bench.advance(500)
        self.assertEqual(bench.rpm,ui.START_RPM)
        self.assertIsNone(bench.grip)
        self.assertFalse(bench.work.contacts)

    def test_live_keys_and_drag_share_a_pull_and_cancel_is_free(self):
        pg = self.term.pg
        before = self.sim.state.to_dict()
        bench = ui.Bench(self.ctx,self.term)
        def key(k,down=True):
            return pg.event.Event(pg.KEYDOWN if down else pg.KEYUP,key=k)
        def mouse(event,b):
            return pg.event.Event(event,button=1,pos=(ui.AXIS+86,bench.top+6+9*b))
        events = [
            [key(pg.K_e),mouse(pg.MOUSEBUTTONDOWN,24)],
            [mouse(pg.MOUSEMOTION,23)],
            [key(pg.K_e,False),mouse(pg.MOUSEMOTION,22)],
            [key(pg.K_q),mouse(pg.MOUSEMOTION,21)],
            [key(pg.K_q,False),mouse(pg.MOUSEBUTTONUP,20)],
            [key(pg.K_ESCAPE)]]
        with mock.patch.object(ui,"Bench",return_value=bench), mock.patch.object(pg.display,"flip"), \
                mock.patch.object(pg.time,"Clock") as clock, mock.patch.object(pg.event,"get",side_effect=events):
            clock.return_value.tick.return_value = 200
            self.assertEqual(ui.play_nearby(self.ctx,self.term),"")
        self.assertEqual([c[2] for c in bench.work.contacts],[38,41,43,39,32])
        self.assertFalse(bench.held)
        self.assertIsNone(bench.grip)
        self.assertEqual(before,self.sim.state.to_dict())

    def test_sparse_motion_crosses_the_same_rings_as_dense_motion(self):
        def line(bands):
            bench = ui.Bench(self.ctx,self.term)
            bench.grip = "clay"
            for b in bands:
                bench.contact((ui.AXIS+74,bench.top+b*9))
            return bench.work.contacts
        self.assertEqual(line((24,0)),line(reversed(range(25))))

    def test_revisiting_a_ring_at_the_right_speed_repairs_it(self):
        pg = self.term.pg
        bench = ui.Bench(self.ctx,self.term)
        point = (ui.AXIS+77,ui.BASE)
        bench.grip = "clay"
        bench.contact(point)
        self.assertEqual(bench.work.touched,{24})
        self.assertFalse(bench.work.steady)
        bench.grip = None
        bench.contact((ui.AXIS+90,bench.top))
        self.assertEqual(bench.targets[0],38)
        bench.contact(point)
        self.assertEqual(bench.targets[0],53)
        bench.drive_key(pg.K_e,True)
        bench.advance(680)
        bench.drive_key(pg.K_e,False)
        self.assertTrue(bench.on_speed)
        self.assertFalse(bench.work.steady)
        bench.grip = "clay"
        bench.last_point = None
        bench.contact(point)
        self.assertEqual(bench.work.steady,{24})
        self.assertEqual(len(bench.work.contacts),2)

    def test_older_native_build_uses_reference_drag(self):
        old = SimpleNamespace(ws_pull_v1=mock.Mock())
        with mock.patch.object(daylight,"native",return_value=old):
            self.assertEqual(daylight.pull_settings(48,35,0),daylight.pull_reference(48,35,0))
        old.ws_pull_v1.assert_not_called()

    def test_each_pattern_and_skill_matches_reference(self):
        for p in clay.PATTERNS.values():
            previous = (1400,5)
            for skill in range(13):
                data = daylight.pull_settings(p.speed,p.angle,skill)
                self.assertEqual(data,daylight.pull_reference(p.speed,p.angle,skill))
                self.assertLessEqual(data[9],previous[0])
                self.assertLessEqual(data[10],previous[1])
                self.assertLess(data[6],data[3])
                previous = data[9:]
            self.assertEqual(previous,(0,1))

    def test_no_impression_before_unloading_and_cannot_repeat(self):
        sim = self.sim
        for risk,quality,key in ((0,75,"fired"),(100,90,"cracked"),(0,85,"masterpiece")):
            sim.state.unfired_vessel = dict(id=clay.POT,quality=quality,profile=clay.PATTERNS[clay.POT].profile())
            before = dict(sim.state.mood_until)
            with mock.patch.object(clay,"crack_risk",return_value=risk):
                sim.execute(Use(1,"kiln","fire"))
            sim._advance_time(kilns.CYCLE)
            self.assertEqual(before,sim.state.mood_until)
            sim.execute(Use(1,"kiln","collect","0"))
            clocks = dict(sim.state.mood_until)
            self.assertEqual(set(clocks)&{"fired","cracked","masterpiece"},{key})
            sim.execute(Use(1,"kiln","collect","0"))
            self.assertEqual(sim.state.mood_until,clocks)
            state = LivingWorldState.from_dict(sim.state.to_dict())
            title = moodlets.STORIES[key][1].title
            self.assertIn(title,[m.title for m in moodlets.active(state,Vitals(),clocks[key]-1)])
            self.assertNotIn(title,[m.title for m in moodlets.active(state,Vitals(),clocks[key])])

    def test_kiln_inspection_and_multiple_collect_buttons(self):
        sim,pg = self.sim,self.term.pg
        page = ui.Bench(self.ctx,self.term,True,"kiln")
        page.draw()
        self.assertEqual(set(page.buttons),{"close"})
        for _ in range(2):
            sim.execute(Use(1,"wheel","throw",clay.POT,tuple(self.pull(False).work.contacts)))
            sim.execute(Use(1,"kiln","fire"))
        self.assertIn("clay_hands",sim.state.mood_until)
        before = sim.state.to_dict()
        page.draw()
        self.assertEqual(set(page.buttons),{"close"})
        self.assertEqual(sim.state.to_dict(),before)
        sim._advance_time(kilns.CYCLE)
        page.draw()
        self.assertEqual(set(page.buttons),{"close",0,1})
        def click(index):
            return [pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,
                                   pos=page.buttons[index].move(6,6).center)]
        with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[click(1),click(0)]):
            ui.play_nearby(self.ctx,self.term,"fire")
        self.assertFalse(sim.state.kiln_loads)
        self.assertEqual(self.bag.count(clay.POT)+self.bag.count("core:ceramic_shards"),2)

    def test_pack_prefers_free_kiln_and_can_reload_a_freed_slot(self):
        sim,pg = self.sim,self.term.pg
        self.bag.add(clay.CLAY,12)
        for i in range(7):
            sim.execute(Use(1,"wheel","throw",clay.POT,tuple(self.pull(False).work.contacts)))
            if i<6:
                sim.execute(Use(1,"kiln","fire"))
        self.assertTrue(all(kilns.slots(sim,"kiln")))
        self.assertTrue(sim.state.unfired_vessel)
        plan = sim.interiors.current_plan()
        plan.furniture.append(InteriorFurniture("other",clay.KILN,2700,3980,1000,1000))
        load = [pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=(746,523))]
        with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[load]):
            ui.play_nearby(self.ctx,self.term,"fire")
        self.assertIsNotNone(kilns.slots(sim,"other")[0])
        sim.execute(Use(1,"wheel","throw",clay.POT,tuple(self.pull(True).work.contacts)))
        sim._advance_time(kilns.slots(sim,"kiln")[0]["remaining"])
        collect = [pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=(181,220))]
        with mock.patch.object(pg.display,"flip"), mock.patch.object(pg.event,"get",side_effect=[collect,load]):
            ui.play(self.ctx,self.term,"kiln","fire")
        self.assertFalse(sim.state.unfired_vessel)
        self.assertEqual(kilns.slots(sim,"kiln")[0]["remaining"],kilns.CYCLE-kilns.LOAD)
