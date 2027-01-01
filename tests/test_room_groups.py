"""Exercise real openings, seats, routes and beds in rectangular and stepped buildings."""
from unittest import TestCase
from worldseed.systems.illumination import segment_clear
from worldseed.systems.interior_state import InteriorPlan
from types import SimpleNamespace as NS
from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interiors import build_interior,position_clear,InteriorSystem,interior_path
from worldseed.systems.interior_floors import prepare_floors
from worldseed.systems.interior_templates import profile_for
from worldseed.systems.interior_furnishing import furnish_plan, is_bed_piece
from worldseed.systems.building_shells import shell_from_plan
from worldseed.systems.room_groups import exterior_aprons
from worldseed.systems import npc_visits,trade_interiors,workroom_doors
from worldseed.systems.state import LivingWorldState
from worldseed.world.regional_plan import StructurePlanState
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture
from worldseed.systems.ground_floor import FloorSpace,entrance_point

def sample(kind,w,h,bays):
    cells=[(x,y) for y in range(h) for x in range(w)
           if not bays or x not in (0,w-1) or 0<y<h-1]
    site=StructurePlanState(f"building:{kind}{w}{h}", "settlement:test", "core:house", kind,
                            footprint=cells, entrance=(w//2,h-1), enclosed=True, building_form="cottage")
    doors = [NS(uid=f"door:{i}",property_id=site.uid,structure_plan_id=site.uid,role="entrance",
                x=x,y=y,z=0,owner_uid="settlement:test")
             for i,(x,y) in enumerate((site.entrance,(0,h//2)))]
    shell = shell_from_plan(site, "settlement:test", doors)
    source = dict(inn="small_table",bakery="bakery_oven",shrine="wayside_shrine").get(kind,"house_chest")
    fixture = NS(uid="source",role="fixture",piece_id="core:"+source+"_piece")
    plan = build_interior(site,doors[0],pieces=[fixture],shell=shell)
    floors = prepare_floors(NS(state=LivingWorldState()),plan,site,profile_for(site),new_ground=True)
    for floor in floors:
        furnish_plan(floor,aprons=exterior_aprons(floor,shell))
    return floors,FloorSpace(0,0,w/plan.width,h/plan.height,shell)


class RoomGroupsTests(TestCase):
    def test_layout_is_stable_across_generation_order(self):
        inn=[f.to_dict() for f in sample("inn",7,5,True)[0]]
        sample("bakery",5,5,False)
        self.assertEqual([f.to_dict() for f in sample("inn",7,5,True)[0]],inn)

    def test_public_floors_across_shell_sizes(self):
        for kind in ("inn","shrine","mayoral_manor","bakery","market"):
            for w,h in ((4,4),(5,5),(7,5),(5,8),(9,9),(12,8),(13,15)):
                for bays in range(1 if w==4 else 2):
                    with self.subTest(kind=kind,w=w,h=h,bays=bays):
                        floors,space=sample(kind,w,h,bays)
                        plan=floors[0]
                        for floor in floors:
                            self.assertTrue(approaches_clear(floor))
                            self.assertEqual(InteriorPlan.from_dict(floor.to_dict()),floor)
                            lights=[f for f in floor.furniture if "lamp" in f.piece_id]
                            for i,light in enumerate(lights):
                                self.assertTrue(all((other.x-light.x)**2+(other.y-light.y)**2 >= 3200**2
                                                    for other in lights[:i]))
                        for uid in space.shell.door_uids:
                            point=entrance_point(plan,space,uid)
                            self.assertTrue(point and position_clear(plan,*point))
                            self.assertIsNotNone(interior_path(plan,(plan.entry_x,plan.entry_y),point))
                        for f in plan.furniture:
                            if f.piece_id=="core:bakery_oven_piece":
                                self.assertFalse(any(f.rect.overlaps(a) for a in exterior_aprons(plan,space.shell)))
                        if kind=="inn":
                            self.check_tavern(floors)
                        if kind=="shrine":
                            benches=[f for f in plan.furniture if f.piece_id=="core:bench_piece"]
                            altar=next(f for f in plan.furniture if "votive_altar" in f.piece_id)
                            self.assertGreaterEqual(len(benches),4)
                            self.assertTrue(all(b.y>altar.y and trade_interiors.orientation(plan,b)==2 for b in benches))
                        if kind=="mayoral_manor":
                            desk=next(f for f in plan.furniture if "frontier_mayoral_manor" in f.piece_id)
                            self.assertTrue(plan.rooms[1].rect.contains(desk.x,desk.y))

    def check_tavern(self,floors):
        p=floors[0]
        seats=[f for f in p.furniture if f.piece_id in {"core:chair_piece","core:bench_piece"}]
        self.assertGreaterEqual(len(seats),4)
        sim=NS(state=LivingWorldState())
        system=InteriorSystem(sim)
        guest=InteriorActor(p.uid,p.entry_x,p.entry_y)
        places=set(npc_visits._places(system,p,guest,"tavern"))
        for seat in seats:
            point=npc_visits.standing_points(seat)[-trade_interiors.orientation(p,seat)]
            self.assertTrue(position_clear(p,*point,radius=300))
            self.assertIn(point,places)
            self.assertIsNotNone(interior_path(p,(p.entry_x,p.entry_y),point))
            sitting=InteriorActor(p.uid,*point,action="at the inn")
            self.assertNotEqual(npc_visits.guest_feet(p,sitting),point)
        for floor in floors[1:]:
            for room in floor.rooms:
                beds=[f for f in floor.furniture if is_bed_piece(f.piece_id) and room.rect.contains(f.x,f.y)]
                self.assertEqual(len(beds),int(room.name.startswith("Guest bedroom")))

    def test_guest_door_lock_checkout_and_line_of_sight(self):
        floors,_=sample("inn",5,5,True)
        p=floors[1]
        room=p.rooms[1]
        a,b,c,d=trade_interiors.doorway(p,room)
        x,y=(a+c)//2,(b+d)//2
        hall=x+300,y
        guest=InteriorActor(p.uid,x-150,y)
        sim=NS(state=LivingWorldState(),clock=NS(minute=10))
        sim.interiors=InteriorSystem(sim)
        self.assertTrue(workroom_doors.crossing(sim,p,hall,guest))
        self.assertFalse(segment_clear(workroom_doors.sight_plan(sim,p),*hall,guest.x,guest.y))
        self.assertTrue(segment_clear(p,*hall,guest.x,guest.y))
        sim.state.tavern_stay=dict(space=p.uid,building=p.building_id,room=room.uid,
                                   bed="inn-bed:"+room.uid,start=10,until=80)
        self.assertFalse(workroom_doors.crossing(sim,p,hall,guest))
        self.assertTrue(workroom_doors.blocked(sim,p,p.rooms[2]))
        workroom_doors.approach(sim.interiors,p,guest,hall,"player")
        self.assertTrue(segment_clear(workroom_doors.sight_plan(sim,p),*hall,guest.x,guest.y))
        sim.clock.minute=80
        self.assertTrue(workroom_doors.crossing(sim,p,hall,guest))
        self.assertFalse(workroom_doors.crossing(sim,p,(guest.x,guest.y),InteriorActor(p.uid,*hall)))

    def test_occupied_legacy_bunk_waits_for_checkout_then_moves_once(self):
        from worldseed.systems.interiors import room_at
        from worldseed.systems.taverns import clear_legacy_landing
        floor=sample("inn",5,5,True)[0][1]
        hall=floor.rooms[0]
        bed=InteriorFurniture("piece:bunk","core:bunk_bed_piece",hall.rect.x+425,
                              hall.rect.y+5300,1400,2300,"town","piece:bunk",True)
        floor.furniture.append(bed)
        sim=NS(state=LivingWorldState(),clock=NS(minute=100))
        sim.state.properties[floor.building_id]=NS(owner_uid="town",occupants=[])
        system=InteriorSystem(sim)
        old=bed.x,bed.y
        sim.state.tavern_stay=dict(space=floor.uid,room=hall.uid,bed=bed.uid)
        clear_legacy_landing(system,floor)
        self.assertEqual((bed.x,bed.y),old)
        sim.state.tavern_stay.clear()
        system._put_actor("player",InteriorActor(floor.uid,floor.entry_x,floor.entry_y))
        clear_legacy_landing(system,floor)
        self.assertEqual((bed.x,bed.y),old)
        system._remove_actor("player")
        clear_legacy_landing(system,floor)
        self.assertTrue(room_at(floor,bed.x,bed.y).name.startswith("Guest bedroom"))
        self.assertTrue(approaches_clear(floor))
        saved=floor.to_dict()
        clear_legacy_landing(system,floor)
        self.assertEqual(saved,floor.to_dict())
