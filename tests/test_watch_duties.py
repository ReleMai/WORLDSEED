"""Prison storage, public information, physical lock rounds and relief shifts."""
from types import SimpleNamespace
from unittest import TestCase

from tests import test_frontier_company as company
from worldseed.systems import (cell_doors, custody, frontier_actions, inn_staff, language,
                               lock_rounds, npc_schedule, stolen_goods, watch_duty, watch_evidence)
from worldseed.systems.state import NPCState, LivingWorldState


class CustodyTests(TestCase):
    setUpClass = classmethod(company.DistrictTests.setUpClass.__func__)
    setUp = company.DistrictTests.setUp
    person = company.DistrictTests.person

    def test_effects_return_once_without_laundering_claims(self):
        sim, d = self.sim, self.d
        bread = "core:bread"
        weapon = next(i for i, row in sim.registry.items.items() if row.weapon_damage>0)
        self.inv.add(bread, 4)
        self.inv.add(weapon, 1)
        stolen_goods.mark(sim.state, bread, 1, owner=self.person("warden").uid)
        count = self.inv.count(bread)
        self.assertTrue(custody.hold(sim, d, "prison", "player"))
        d["sentence"] = sim.clock.minute + 60
        box = sim.state.containers["indoor-storage:"+d["evidence_box"]]
        self.assertEqual(0, self.inv.count(weapon))
        self.assertEqual(count, box.items[bread])
        self.assertEqual(1, stolen_goods.count(sim.state, bread, holder="container:"+box.uid))
        copied = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(copied.frontier, sim.state.frontier)
        custody.finish_sentence(sim, d["sentence"]-1)
        self.assertEqual(0, self.inv.count(bread))
        custody.finish_sentence(sim, d["sentence"])
        watch_evidence.return_effects(sim,d)
        self.assertEqual(count-1,self.inv.count(bread))
        self.assertGreaterEqual(box.items[weapon],1)
        self.assertEqual(1,box.items[bread])
        self.assertNotIn("player",d["captives"])

    def test_gate_and_keeper_record(self):
        sim, d = self.sim, self.d
        keeper = self.person("warden")
        self.assertNotIn("cell_record",dict(frontier_actions.choices(sim,keeper)))
        sim.state.introduced_npcs.append(keeper.uid)
        sim.state.player_languages[language.spoken(sim.state,keeper)] = 100
        keeper.relationships["player"] = {"trust": 7}
        self.assertIn("cell_record",dict(frontier_actions.choices(sim,keeper)))
        self.assertTrue(custody.hold(sim,d,"prison","player"))
        custody.release(sim,d,"player")
        plan = sim.interiors.current_plan()
        room = watch_evidence.room_in(plan)
        self.assertTrue(cell_doors.bounds(plan,room))
        actor = sim.interiors.player_presence()
        old = actor.x, actor.y
        self.assertFalse(sim.interiors.furniture_in_reach(plan.uid+":furnishing:evidence",reach=100000))
        actor.x,actor.y = room.rect.x+500,room.rect.y+500
        self.assertTrue(custody.locked(sim,plan,old,actor))
        cell_doors.free(sim,d,watch_evidence.GATE,"pick")
        self.assertTrue(custody.locked(sim,plan,old,actor))
        cell_doors.free(sim,d,watch_evidence.GATE,"pick",opened=True)
        self.assertFalse(custody.locked(sim,plan,old,actor))
        custody.release(sim,d,d["poacher"])
        self.assertNotIn("cell_record",dict(frontier_actions.choices(sim,keeper)))


class DutyTests(TestCase):
    def test_watch_light_only_after_dusk(self):
        watch = SimpleNamespace(occupation="guard",uid="town:guard",alive=True)
        self.assertFalse(watch_duty.carries_torch(SimpleNamespace(),23*60))
        self.assertFalse(watch_duty.carries_torch(watch,12*60))
        self.assertTrue(watch_duty.carries_torch(watch,23*60))
        watch.alive = False
        self.assertFalse(watch_duty.carries_torch(watch,23*60))

    def test_relief_and_opening(self):
        crew = [NPCState(str(i),"Keeper",30,"unemployed",[],1,2,0,"town","f") for i in range(2)]
        inn = SimpleNamespace(function="inn", enclosed=True, destroyed=False, uid="bar", entrance=(1,2))
        inn_staff.hire(SimpleNamespace(structures=[inn]),crew)
        self.assertEqual(["day","night"], [n.backstory["bar_shift"] for n in crew])
        for minute in range(0,2880,15):
            shift = watch_duty.phase(minute,0)
            self.assertTrue(npc_schedule.schedule_at(crew[shift],b"day",minute).is_work)

    def test_closing_round_rechecks_for_late_arrivals(self):
        plan = SimpleNamespace(building_id="mill",uid="interior:mill",floor_count=1)
        door = SimpleNamespace(uid="mill:entrance",property_id="mill",role="entrance",
                               x=10,y=10,z=0,locked=False,schedule_locked=False,picked=False,forced=False)
        n = NPCState("miller","Miller",40,"cook",[],10,11,0,"town","f",workplace_id="mill")
        state = SimpleNamespace(interiors={plan.uid:plan})
        occupants = [("player",object())]
        calls = []
        interiors = SimpleNamespace(actors_in_space=lambda space_id: tuple(occupants),
                                    enter_work_npc=lambda worker,uid: calls.append((worker.uid,uid)) or True)
        job = lock_rounds.Round(door,True,1200,checked=True)
        security = SimpleNamespace(rounds={n.uid:job},authorized_actor=lambda d,uid: uid==n.uid,
                                   doors_for_property=lambda b:[door])
        sim = SimpleNamespace(state=state,interiors=interiors,property_security=security)
        self.assertTrue(lock_rounds.outside(sim,n,1201))
        self.assertEqual(calls,[(n.uid,door.uid)])
        self.assertFalse(door.locked)
        self.assertFalse(door.schedule_locked)
        occupants.clear()
        self.assertTrue(lock_rounds.outside(sim,n,1202))
        self.assertTrue(door.locked)
        self.assertTrue(door.schedule_locked)
        self.assertFalse(security.rounds)

    def test_employee_opens_scheduled_lock_in_person(self):
        n = NPCState("key","Keeper",30,"cook",[],10,11,0,"town","f",workplace_id="bakery")
        door = SimpleNamespace(uid="bakery:entrance",property_id="bakery",settlement_id="town",
                               x=10,y=10,z=0,keyholder_uids=[],owner_uid=n.uid,
                               role="entrance",locked=True,schedule_locked=True,picked=False,forced=False)
        plan = SimpleNamespace(building_id="bakery",uid="interior:bakery",floor_count=1)
        state = SimpleNamespace(npcs={n.uid:n},interiors={plan.uid:plan},interior_actors={},player_party=[])
        sim = SimpleNamespace(state=state,npcs=SimpleNamespace(nearby_npcs=lambda *args: [n]),
                              interiors=SimpleNamespace(actors_in_space=lambda space_id: ()))
        security = sim.property_security = SimpleNamespace(
            sim=sim,rounds={},authorized_actor=lambda d,uid: uid==n.uid,
            doors_for_property=lambda b:[door])
        self.assertTrue(lock_rounds.schedule(security,door,False,400))
        self.assertTrue(door.locked)
        self.assertTrue(lock_rounds.outside(sim,n,401))
        self.assertFalse(door.locked)
        self.assertTrue(lock_rounds.schedule(security,door,True,1300))
        door.picked=True
        self.assertFalse(lock_rounds.outside(sim,n,1301))
        self.assertFalse(door.locked)
