"""New labor, physical attendance and player work must use existing ledgers."""
from types import SimpleNamespace
import sys
import unittest

from tests import test_dev75_commissions as quests
from tests import test_dev75_employment as employment
from tests import test_npc_production_economy as factory
from tools.blood_terrain.labor import labor_batches
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.systems import workplace_hiring as hiring
from worldseed.systems.commission_offers import offers
from worldseed.systems.npc_schedule import schedule_at
from worldseed.systems.state import LaborReservationState, LivingWorldState, NPCState, PropertyState, pos_key
from worldseed.ui import chat, workplace_board
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.world.regional_plan import RoomPlanState, StructurePlanState


class WorkplaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        employment.EmploymentTests.setUpClass()
        cls.registry = employment.EmploymentTests.registry

    def camp(self, size=2):
        f = factory.NPCProductionEconomyTests().fixture()
        f.registry = self.registry
        f.site = f.npc.workplace_id
        f.npc.skills["woodcutting"] = 8
        f.worker = NPCState("applicant", "Lou", 19, "unemployed", [], 1, 0, 0, f.town.uid, "",
                            home_id="worker:home", family_uid="worker", wealth=1)
        f.state.npcs[f.worker.uid] = f.worker
        f.ai._index_npc(f.worker)
        f.plan = f.physical.skeleton_for(f.town.uid)
        f.plan.structures = [StructurePlanState(f.site, "camp", "", "logging_camp")]
        f.plan.rooms = [RoomPlanState("store", f.site, "storage")]
        f.state.properties[f.site] = PropertyState(f.site, f.town.uid, "workshop", f.town.uid, 200, 5, 4)
        f.economy.workplace_logistics = SimpleNamespace(physicalization=f.physical)
        f.economy.attach_physical_labor_authority(f.professions)
        f.ai.attach_economy(f.economy)
        f.ai.attach_settlement_population(f.physical, None)
        f.proc = self.registry.settlement_processes["core:logging"]
        uid = f"labor:{f.town.uid}:{f.proc.id}"
        f.row = LaborReservationState(uid, f.town.uid, f.proc.id, "lumberjack", size*f.proc.workers, 0,
                                      True, [f.npc.uid])
        f.state.labor_reservations[uid] = f.row
        return f

    def allocate(self, f, private=False):
        workers, _ = f.economy._labor_supply_context(f.town)
        f.economy._bind_representative_labor(f.town, 0, {f.proc.id: {f.npc.uid}} if private else {},
                                             workers=workers)

    def test_unemployed_hire_walks_works_and_gets_paid(self):
        f = employment.EmploymentTests().oven()
        worker = f.helper
        worker.occupation = "unemployed"
        now = f.state.clock_minute
        self.assertFalse(schedule_at(worker, f.ai.seed, now).is_work)
        f.jobs.daily_update(now)
        self.assertTrue(schedule_at(worker, f.ai.seed, now).is_work)
        money = worker.wealth + f.npc.wealth
        wage = worker.employment["rate"]
        f.ai._choose_goal_and_plan(worker, f.town, now)
        self.assertEqual(worker.tasks[-1].get("action"), "hired_shift")
        for minute in range(now, now + 90):
            f.ai.execute_tick(worker, f.town, minute, WorldPos(0, 0))
            if worker.wealth > 1:
                break
        self.assertEqual(worker.wealth, 1 + wage)
        self.assertEqual(worker.wealth + f.npc.wealth, money)
        f.jobs.release(f.town, worker, now + 90, "Done")
        self.assertFalse(schedule_at(worker, f.ai.seed, now).is_work)

    def test_crew_claim_precedes_physical_production_and_survives_roundtrip(self):
        f = self.camp()
        original = f.town.stocks.copy()
        self.allocate(f)
        self.assertEqual((f.worker.occupation, f.worker.workplace_id, f.worker.work_room_id),
                         ("lumberjack", f.site, "store"))
        self.assertCountEqual(f.row.representative_uids, [f.worker.uid, f.npc.uid])
        self.assertEqual(f.economy._run_process(f.town, f.proc, f.row.workers, 0), 0)
        self.assertEqual(f.town.stocks, original)
        f.ai.generate_plan(f.worker, f.town, 600, "work")
        self.assertTrue(any(t.get("profession_task") for t in f.worker.tasks))
        actor = LivingWorldState.from_dict(f.state.to_dict()).npcs[f.worker.uid]
        self.assertEqual((actor.workplace_id, actor.assigned_process_id), (f.site, f.proc.id))

    def test_no_phantom_opening(self):
        for gate in ("crew", "poor", "capacity", "ruin", "ill", "child", "private", "party"):
            with self.subTest(gate=gate):
                f = self.camp(1 if gate == "crew" else 2)
                if gate == "poor":
                    f.town.wealth = 0
                if gate == "capacity":
                    f.state.properties[f.site].capacity = 1
                if gate == "ruin":
                    f.plan.structures[0].destroyed = True
                if gate == "ill":
                    f.worker.hp = 12
                if gate == "child":
                    f.worker.age = 15
                if gate == "party":
                    f.state.player_party.append(f.worker.uid)
                self.allocate(f, gate == "private")
                self.assertFalse(f.worker.workplace_id)
                self.assertEqual(f.row.representative_uids, [f.npc.uid])

    def test_foreman_meets_applicant_and_no_retroactive_shift(self):
        f = self.camp()
        current = f.state.to_dict()
        board = hiring.notices(f.ai, f.town, 630)[f.site]
        self.assertIs(board.foreman, f.npc)
        self.assertEqual(board.openings, [f.row])
        self.assertEqual(current, f.state.to_dict())
        f.worker.x = 3
        f.ai._socialize(f.worker, f.npc, 630)
        self.assertEqual(f.worker.occupation, "unemployed")
        f.worker.x = 1
        f.ai._socialize(f.worker, f.npc, 650)
        self.assertEqual(f.worker.occupation, "lumberjack")
        self.assertEqual(f.worker.memories[-1]["type"], "job_offer")
        self.assertEqual(f.row.representative_uids, [f.npc.uid])
        self.assertFalse(hiring.notices(f.ai, f.town, 650)[f.site].openings)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_blood_crew_binding_matches_python_full_state(self):
        f, g = self.camp(), self.camp()
        self.allocate(f)
        with (terrain_worker() as client, labor_batches(g, client, verify=True) as stats,
              industry_batches(g, client, verify=True) as careers):
            self.allocate(g)
        self.assertEqual(f.state.to_dict(), g.state.to_dict())
        self.assertGreater(stats["verified"], 0)
        self.assertEqual(stats["errors"], 0)
        self.assertEqual((careers["apprentice"], careers["verified"], careers["fallback"]), (1, 1, 0))

    def village(self):
        fixture = quests.QuestTests()
        fixture.registry = self.registry
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        return fixture

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_whole_town_allocation_exact_with_24_job_seekers(self):
        def applicants():
            fixture = self.village()
            sim, town = fixture.sim, fixture.town
            for n in sim.state.npcs.values():
                n.occupation = "unemployed"
            sim.npcs.rebuild_spatial_index()
            town.resource_specializations = ["farming", "logging"]
            town.stocks = {"core:wood": 18, "core:stone": 50, "core:wheat_seed": 60, "core:wheat": 50}
            return sim, town

        sim, town = applicants()
        sim.economy._reserve_labor(town, sim.clock.minute // 1440)
        native, second = applicants()
        with (terrain_worker() as client, labor_batches(native, client, verify=True) as jobs,
              industry_batches(native, client, verify=True) as careers):
            native.economy._reserve_labor(second, native.clock.minute // 1440)
        self.assertEqual(native.state.to_dict(), sim.state.to_dict())
        self.assertEqual(len(sim.state.npcs), 24)
        placements = [n for n in sim.state.npcs.values() if n.occupation != "unemployed"]
        self.assertEqual(len(placements), careers["apprentice"])
        self.assertGreater(len(placements), 0)
        self.assertTrue(all(n.workplace_id and n.assigned_process_id for n in placements))
        self.assertTrue(any(n.occupation == "lumberjack" for n in placements))
        self.assertTrue(any(n.assigned_process_id == "core:field_wheat" for n in placements))
        for stats in (jobs, careers):
            self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
            self.assertEqual(stats["verified"], stats["batches"])

    def test_workplace_menu_escape_and_contract_at_real_front_door(self):
        fixture = self.village()
        sim, town, npc = fixture.sim, fixture.town, fixture.npc
        physical = sim.settlement_physicalization
        site = next(s for s in physical.skeleton_for(town.uid).structures
                    if s.enclosed and s.entrance and s.function not in {"residence"} and
                    s.function in hiring.BOARD_FUNCTIONS and physical.frontage_for(s.uid))
        sim.state.properties[site.uid] = PropertyState(site.uid, town.uid, "workshop", town.uid, 120, 4, 6)
        npc.workplace_id = site.uid
        npc.age = 99
        npc.skills["farming"] = 10
        fixture.pos.value = physical.frontage_for(site.uid)
        npc.x, npc.y = fixture.pos.value.x + 6, fixture.pos.value.y
        sim.npcs._index_npc(npc)
        sim.visible_tiles_set.add(pos_key(*site.entrance, 0))
        self.assertIn(site.uid, hiring.nearby_sites(sim))
        parent = NavigationStack(RouteState("chat", "Conversation", selected=1, scroll=1))
        baseline, state = parent.snapshot(), sim.state.to_dict()
        board = hiring.board_for(sim, site.uid)
        self.assertIs(board.foreman, npc, (town.uid, npc.settlement_id, [n.uid for n in board.staff]))
        self.assertIn("foreman", dict(chat.choices(sim, npc, parent.current)))
        term = quests.Term(["UI_SELECT:0", "ESC", "ESC"])
        self.assertIsNone(workplace_board.browse(fixture.ctx, term, parent, site.uid))
        self.assertEqual(parent.snapshot(), baseline)
        self.assertEqual(state, sim.state.to_dict())
        quote = offers(sim, npc.uid, at_board=True)[0]
        initial = npc.wealth
        fixture.pos.value = fixture.pos.value.moved(0, 8)
        fixture.command("accept", quote)
        self.assertFalse(sim.state.player_commissions)
        fixture.pos.value = physical.frontage_for(site.uid)
        fixture.command("accept", quote)
        self.assertEqual(npc.wealth, initial - quote.copper)
        fixture.inv.add(quote.item, quote.quantity)
        self.assertIn("Return", fixture.command("deliver", quote))
        fixture.meet()
        self.assertIn("Paid", fixture.command("deliver", quote))
