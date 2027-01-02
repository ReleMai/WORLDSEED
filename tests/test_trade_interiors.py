"""Regression cases for Skydive room programming and indoor commands."""
from types import SimpleNamespace as NS
from unittest import TestCase, skipIf
from unittest.mock import patch

from tests import test_public_furnishings as public
from tests import test_interior_workstation_ui as stations
from worldseed.app import _interior_context_menu
from worldseed.entities.components import Vitals
from worldseed.presentation import trade_art
from worldseed.systems import trade_interiors as layout, workroom_doors, washbasin, npc_visits
from worldseed.systems.furniture_storage import materialize_storage
from worldseed.systems.illumination import indoor_light
from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interior_state import InteriorPlan
from worldseed.systems.state import LivingWorldState


class TradeInteriorsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        public.PublicFurnishingsTests.setUpClass()
        cls.home = public.PublicFurnishingsTests()
        cls.station = stations.InteriorWorkstationUITests()
        cls.station.registry = cls.home.registry

    def test_trade_rooms_are_repeatable_reachable_lit_and_serializable(self):
        for kind in layout.programs():
            with self.subTest(kind=kind):
                floors=self.home.floors(kind)
                self.assertEqual(floors,self.home.floors(kind))
                for plan in floors:
                    self.assertTrue(approaches_clear(plan))
                    self.assertEqual(plan,InteriorPlan.from_dict(plan.to_dict()))
                    for i,f in enumerate(plan.furniture):
                        self.assertFalse(any(f.rect.overlaps(g.rect) for g in plan.furniture[:i]))
                        self.assertFalse(any(f.rect.overlaps(wall) for wall in plan.walls))
                plan=floors[0]
                for room in plan.rooms:
                    rect=room.rect
                    self.assertIsNotNone(layout.doorway(plan,room))
                    self.assertGreater(indoor_light(plan,rect.x+rect.w//2,rect.y+rect.h//2,0),1500)

    def test_trade_specific_equipment(self):
        for kind,piece,count in (("mill","millstone",1),("bakery","bakery_oven",3),
                                 ("smithy","forge",1),("smithy","anvil",1),("smithy","smelter",1),
                                 ("smithy","ingot_mold",1),("smithy","quench_trough",1),
                                 ("weavery","loom",1),("prison","straw_pallet",2)):
            plan=self.home.floors(kind)[0]
            self.assertEqual([f.piece_id for f in plan.furniture].count("core:"+piece+"_piece"),count)
        dorm=self.home.floors("barracks")
        self.assertEqual(sum(f.piece_id=="core:bunk_bed_piece" for p in dorm for f in p.furniture),4)
        tavern=self.home.floors("inn")
        self.assertEqual(sum(r.name.startswith("Guest bedroom") for r in tavern[1].rooms),4)
        chair=next(f for f in tavern[0].furniture if f.piece_id=="core:chair_piece")
        x,y=npc_visits.standing_points(chair)[-layout.orientation(tavern[0],chair)]
        actor=NS(x=x,y=y,action="at the inn",waypoints=[])
        self.assertNotEqual(npc_visits.guest_feet(tavern[0],actor),(x,y))
        self.assertEqual((actor.x,actor.y),(x,y))

    def bound(self,kind):
        plan=self.home.floors(kind)[0]
        state=LivingWorldState()
        materialize_storage(state,plan,self.home.registry)
        return plan,{c.interior_furniture_uid:c for c in state.containers.values()}

    def test_distinct_storage_locks_and_safe_egress(self):
        plan,bindings=self.bound("market")
        chest=bindings[plan.uid+":furnishing:market_stock"]
        cash=bindings[plan.uid+":furnishing:cashbox"]
        self.assertTrue(chest.locked and cash.locked)
        self.assertNotEqual(chest.uid,cash.uid)
        sim=NS(interiors=NS(_storage_by_space={plan.uid:bindings}),
               property_storage=NS(blocks_actor=lambda s,actor:s.locked))
        rect=next(r.rect for r in plan.rooms if r.name=="Stock room")
        guest=NS(x=rect.x+1000,y=rect.y+1000)
        outside=plan.entry_x,plan.entry_y
        self.assertTrue(workroom_doors.crossing(sim,plan,outside,guest))
        self.assertFalse(workroom_doors.crossing(sim,plan,(guest.x,guest.y),NS(x=outside[0],y=outside[1])))
        chest.locked=False
        self.assertFalse(workroom_doors.crossing(sim,plan,outside,guest))
        self.assertTrue(cash.locked)
        prison,stores=self.bound("prison")
        self.assertFalse(stores[prison.uid+":furnishing:evidence"].items)
        barracks,stores=self.bound("barracks")
        self.assertTrue(stores[barracks.uid+":furnishing:armory_locker"].locked)

    def test_wash_checks_both_supplies_and_consumes_once(self):
        sim,plan,f,inv,_=self.station.fixture("core:washbasin_piece")
        materialize_storage(sim.state,plan,self.home.registry)
        sim.interiors._bind_storage(plan)
        sim.property_storage=NS(blocks_actor=lambda *_:False)
        vitals=sim.entities.get(sim.player_id,Vitals)
        vitals.pain=3
        supplies=sim.interiors.container_for_furniture(f.uid).items
        supplies["core:clean_water"]=1
        self.assertIn("soap",washbasin.wash(sim.interiors,f.uid).lower())
        self.assertEqual(supplies["core:clean_water"],1)
        inv.add("core:soap",1)
        self.assertIn("wash",washbasin.wash(sim.interiors,f.uid).lower())
        self.assertFalse(supplies)
        self.assertNotIn("core:soap",inv.items)
        self.assertEqual(vitals.pain,2)

    def test_escape_from_duration_restores_parent_and_does_not_advance(self):
        sim,plan,f,inv,_=self.station.fixture("core:corner_settee_piece")
        ctx=NS(sim=sim,entities=sim.entities,player_id=sim.player_id)
        before=sim.state.to_dict()
        with patch("worldseed.app._select",side_effect=["rest_here",None,None]) as select:
            _interior_context_menu(ctx,object(),1500,1500)
        parent,child,back=select.call_args_list
        self.assertIs(parent.kwargs["state"],back.kwargs["state"])
        self.assertEqual(len(child.args[2]),5)
        self.assertEqual(before,sim.state.to_dict())

    @skipIf(public.pg is None,"Pygame unavailable")
    def test_sheets_have_four_live_directions(self):
        self.assertEqual(len(trade_art.NAMES),29)
        for name in trade_art.NAMES:
            sheet=trade_art._sheet(public.pg,name)
            self.assertEqual(sheet.get_width(),4*sheet.get_height(),name)
            for i in range(4):
                sprite=trade_art.frame(public.pg,name,i)
                self.assertIsNotNone(sprite,name)
                self.assertGreater(min(sprite.get_size()),10,name)
