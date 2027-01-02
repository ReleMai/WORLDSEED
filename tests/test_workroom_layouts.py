"""Physical interiors, conservation of treatment supplies and workstation art."""
from collections import Counter
from types import SimpleNamespace as NS
from unittest import TestCase, skipIf
from unittest.mock import patch

from tests import test_public_furnishings as public
from worldseed.systems import clinic, npc_visits
from worldseed.systems.building_shells import shell_from_plan
from worldseed.systems.furniture_storage import materialize_storage
from worldseed.systems.household_goods import supply_floor
from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interior_furnishing import door_aprons, furnish_plan
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.interior_templates import interior_profiles
from worldseed.systems.interiors import InteriorSystem, build_interior, position_clear
from worldseed.systems.room_groups import exterior_aprons
from worldseed.systems.state import LivingWorldState, NPCState, PropertyState, SettlementState
from worldseed.world.regional_plan import StructurePlanState


class WorkroomLayouts(TestCase):
    @classmethod
    def setUpClass(cls):
        public.PublicFurnishingsTests.setUpClass()
        cls.registry = public.PublicFurnishingsTests.registry

    def build(self, kind, variation, sources=()):
        site = StructurePlanState("building:test", "town", "core:house", kind,
                                  footprint=[(x,y) for x in range(7) for y in range(5)],
                                  enclosed=True, entrance=(3,4), building_form="cottage")
        door = NS(uid="door", property_id=site.uid, structure_plan_id=site.uid, role="entrance",
                  x=3, y=4, z=0, owner_uid="town")
        shell = shell_from_plan(site,"town",[door])
        pieces = [NS(uid=name,role="fixture",piece_id="core:"+name+"_piece") for name in sources]
        # Exercise each branch with a fixed shell and profile.
        from worldseed.systems import interior_templates as templates
        original = templates.hash_u64
        def choose(seed,*args):
            return variation if seed == b"ground-layout" else original(seed,*args)
        with patch.object(templates, "hash_u64", choose):
            plan = build_interior(site,door,pieces=pieces,shell=shell)
        return plan, shell

    def test_room_geometry_count_and_egress(self):
        functions = {f for p in interior_profiles() for f in p["functions"] if f!="*"}
        for kind in sorted(functions):
            count = 20 if kind == "residence" else 4
            layouts = set()
            for n in range(count):
                plan, shell = self.build(kind,n)
                layouts.add(tuple((r.rect.x,r.rect.y,r.rect.w,r.rect.h) for r in plan.rooms))
                self.assertTrue(position_clear(plan,plan.entry_x,plan.entry_y), (kind,n))
                if kind in ("pottery","brewery","clinic","residence"):
                    furnish_plan(plan,self.registry,aprons=exterior_aprons(plan,shell))
                    self.assertTrue(approaches_clear(plan),(kind,n))
                    self.assertFalse(any(f.rect.overlaps(g) for g in door_aprons(plan)
                                         for f in plan.furniture),(kind,n))
            self.assertEqual(len(layouts),count,kind)

    def prepared(self, kind, variation=0):
        sources = {"pottery":("pottery_wheel","kiln"), "brewery":("brewery_vat","house_chest"),
                   "clinic":("herbalist_table","apothecary_shelf")}
        plan, shell = self.build(kind, variation, sources[kind])
        furnish_plan(plan,self.registry,aprons=exterior_aprons(plan,shell))
        state = LivingWorldState(interiors={plan.uid:plan})
        state.settlements["town"] = SettlementState("town","Town",0,0,1,1,100,"c","r","f")
        state.properties[plan.building_id] = PropertyState(plan.building_id,"town",kind,"town",20,1,2)
        sim = NS(state=state, registry=self.registry, seed=b"room-test")
        materialize_storage(state,plan,self.registry)
        sim.interiors = InteriorSystem(sim)
        supply_floor(sim,plan,sim.interiors._storage_by_space[plan.uid])
        return sim, plan

    def test_workplaces_have_operable_fittings_and_once_only_specialist_stocks(self):
        for n in range(4):
            for kind, expected, goods in [
                ("pottery", {"pottery_wheel":2,"kiln":1}, "clay_lump"),
                ("brewery", {"keg_cradle":1,"keg_stack":1,"brewery_vat":1}, "small_ale"),
                ("clinic", {"hospital_bed":2,"instrument_table":1}, "surgeon_kit")]:
                sim,p = self.prepared(kind,n)
                self.assertTrue(approaches_clear(p))
                fixtures = Counter(f.piece_id for f in p.furniture)
                for k,v in expected.items():
                    self.assertGreaterEqual(fixtures["core:"+k+"_piece"],v,(kind,n))
                self.assertFalse(any("desk" in k or "bookcase" in k for k in fixtures))
                bindings = sim.interiors._storage_by_space[p.uid]
                self.assertTrue(any(s.items.get("core:"+goods) for s in bindings.values()))
                if kind == "brewery":
                    self.assertGreaterEqual(sum(bool(s.items) for s in bindings.values()),5)
                for store in bindings.values():
                    store.items.clear()
                supply_floor(sim,p,bindings)
                self.assertFalse(any(s.items for s in bindings.values()))

    def test_clinical_staff_walk_to_supplies_and_patient(self):
        for role in ("doctor", "nurse"):
            sim,plan = self.prepared("clinic")
            workers = [NPCState(str(i),"Staff",30,"unemployed",[],1,1,0,"town","f") for i in range(2)]
            site = NS(uid=plan.building_id,function="clinic",destroyed=False)
            clinic.staff_clinics(NS(structures=[site]),[],workers)
            worker = next(n for n in workers if clinic.clinical_role(n)==role)
            patient = NPCState("patient","Pat",42,"smith",[],1,1,0,"town","f",hp=50,pain=8)
            patient.tasks = [{"kind":"perform","action":"heal","visit_property":plan.building_id}]
            system = sim.interiors
            sim.state.npcs.update({patient.uid:patient,worker.uid:worker})
            actor = InteriorActor(plan.uid,plan.entry_x,plan.entry_y)
            visitor = InteriorActor(plan.uid,plan.entry_x,plan.entry_y,action="receiving care")
            system._put_actor(patient.uid,visitor)
            visitor.x,visitor.y = next(npc_visits._places(system,plan,visitor,"heal"))
            system._put_actor(worker.uid,actor)
            for minute in range(90):
                origin = actor.x,actor.y
                if not clinic.rounds(system,worker,actor,plan,minute):
                    break
                self.assertTrue(position_clear(plan,actor.x,actor.y))
                self.assertLessEqual(max(abs(actor.x-origin[0]),abs(actor.y-origin[1])),1000)
            self.assertGreater(patient.hp,50,role)
            self.assertLess(patient.pain,8)
            self.assertGreater(len(sim.state.physical_goods_transfers),1)
            self.assertEqual(worker.inventory,{"core:"+("surgeon_kit" if role=="doctor" else "nurse_bag"):1})
            self.assertFalse(clinic.rounds(system,worker,actor,plan,91))

    @skipIf(public.pg is None, "Pygame unavailable")
    def test_pixellab_cutouts_are_loaded_in_all_orientations(self):
        from worldseed.presentation.fixture_art import NEW_FITTINGS
        from worldseed.presentation.trade_art import frame, kind
        for name in NEW_FITTINGS:
            for facing in range(4):
                art = frame(public.pg,kind("core:"+name+"_piece","fixture"),facing)
                self.assertGreater(min(art.get_size()),40,name)
                self.assertEqual(art.get_at((0,0)).a,0,name)
