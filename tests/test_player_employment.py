"""Local attendance, conserving payroll and permanent steward appointments."""
from itertools import product
import sys
import unittest

from tests import test_workplace_hiring as workplaces, test_dev75_commissions as quests
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.app import _action_palette, _interior_context_menu, _save
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import PlayerJobCommand
from worldseed.systems import player_employment as jobs, workplace_hiring as hiring, workshop_accounts
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import LivingWorldState, PropertyState, pos_key
from worldseed.ui import workplace_board
from worldseed.ui.session import NavigationStack, RouteState


class PlayerEmploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workplaces.WorkplaceTests.setUpClass()
        cls.registry = workplaces.WorkplaceTests.registry

    def fixture(self, market=False):
        f = workplaces.WorkplaceTests.village(self)
        sim, town, lead = f.sim, f.town, f.npc
        physical = sim.settlement_physicalization
        site = next(s for s in physical.skeleton_for(town.uid).structures
                    if s.function in hiring.BOARD_FUNCTIONS and (s.function == "market") == market
                    and (market or s.enclosed) and s.entrance and physical.frontage_for(s.uid))
        f.site = site.uid
        f.s.properties[f.site] = PropertyState(f.site, town.uid, "workshop", town.uid, 120, 4, 6)
        lead.workplace_id = f.site
        lead.age = 99
        lead.skills["farming"] = 10
        f.pos.value = physical.frontage_for(f.site)
        lead.x, lead.y = f.pos.value.x + 6, f.pos.value.y
        sim.npcs._index_npc(lead)
        sim.visible_tiles_set.add(pos_key(*site.entrance, 0))
        self.assertIn(f.site, hiring.nearby_sites(sim))
        self.assertIs(hiring.board_for(sim, f.site).foreman, lead)
        sim.clock.minute = f.s.clock_minute = sim.clock.minute // 1440 * 1440 + 480
        f.accept = PlayerJobCommand(f.pid, "accept", f.site, lead.uid, jobs.base_rate(lead))
        f.work = PlayerJobCommand(f.pid, "work", f.site, rate=f.accept.rate)
        f.resign = PlayerJobCommand(f.pid, "resign", f.site)
        return f

    def exercise(self, f):
        sim, town = f.sim, f.town
        cash, minute = f.inv.count("core:copper_coin"), sim.clock.minute
        sim.execute(f.accept)
        self.assertEqual(f.s.player_employment["site"], f.site)
        self.assertEqual(sim.clock.minute, minute)
        sim.execute(f.work)
        self.assertEqual(sim.clock.minute, minute + 60)
        self.assertEqual(f.inv.count("core:copper_coin"), cash + f.work.rate,
                         [line.message for line in sim.log[-3:]])
        self.assertEqual(f.s.player_employment["total"], 1)
        wages = [r for r in f.s.market_transactions.values() if r.kind == "player_wage"]
        self.assertEqual([(r.actor_uid, r.counterparty_uid, r.copper_value) for r in wages],
                         [(town.uid, "player", f.work.rate)])

    def test_paid_command_active_save_and_old_defaults(self):
        f = self.fixture()
        self.exercise(f)
        _save(f.ctx, backup=False)
        self.assertFalse(f.f.db.verify())
        raw = f.s.checkpoint_snapshot()
        self.assertEqual(LivingWorldState.from_dict(raw).player_employment, f.s.player_employment)
        self.assertFalse(jobs.valid(dict(raw, clock_minute=f.sim.clock.minute - 1)))
        for key, val in (("site", "missing"), ("today", 7), ("base", True), ("earned", 77), ("last_end", -1)):
            bad = dict(raw, player_employment={**raw["player_employment"], key: val})
            self.assertIn("invalid player employment", validate_sim_state(bad), key)
            with self.assertRaisesRegex(ValueError, "invalid player employment"):
                LivingWorldState.from_dict(bad)
        raw.pop("player_employment")
        self.assertFalse(LivingWorldState.from_dict(raw).player_employment)
        self.assertTrue(jobs.valid(raw))

    def test_no_remote_unearned_or_unfunded_wages_and_closure(self):
        f = self.fixture()
        sim, lead, start = f.sim, f.npc, f.pos.value
        f.pos.value = start.moved(0, 8)
        sim.execute(f.accept)
        self.assertFalse(f.s.player_employment)
        lead.x, lead.y = f.pos.value.x, f.pos.value.y + 1
        sim.npcs._index_npc(lead)
        sim.execute(f.accept)
        self.assertEqual(f.s.player_employment["site"], f.site)
        now = sim.clock.minute
        sim.execute(f.work)
        self.assertEqual(sim.clock.minute, now)
        f.pos.value = start
        sim.clock.minute = now - 1
        self.assertIn("08:00", jobs.begin(sim, f.work)[1])
        sim.clock.minute = now + 481
        self.assertIn("16:00", jobs.begin(sim, f.work)[1])
        sim.clock.minute = now
        f.town.wealth = 0
        sim.execute(f.work)
        self.assertEqual(sim.clock.minute, now)
        f.town.wealth = 30
        sim.execute(PlayerJobCommand(f.pid, "work", f.site, rate=13))
        sim.execute(PlayerJobCommand(f.pid + 1, "work", f.site, rate=1))
        self.assertEqual(sim.clock.minute, now)
        pending, _ = jobs.begin(sim, f.work)
        sim.clock.minute += 59
        self.assertIn("interrupted", jobs.complete(sim, pending))
        f.town.wealth = 0
        sim.clock.minute += 1
        self.assertIn("No wages", jobs.complete(sim, pending))
        sim.clock.minute += 1440 * 45
        jobs.review(sim)
        self.assertEqual(f.s.player_employment["earned"], 0)
        f.s.properties[f.site].condition = 20
        jobs.review(sim)
        self.assertFalse(f.s.player_employment)

    def test_service_cost_attendance_promotion_and_switching(self):
        f = self.fixture()
        sim, town = f.sim, f.town
        sim.execute(f.accept)
        funds, stock, copper = town.wealth, dict(town.stocks), f.inv.count("core:copper_coin")
        town.sanitation = 35
        for day in range(7):
            for hour in range(6):
                rate = f.accept.rate + (day >= 2) + (day >= 6)
                cmd = PlayerJobCommand(f.pid, "work", f.site, rate=rate)
                pending, message = jobs.begin(sim, cmd)
                self.assertIsNotNone(pending, message)
                sim.clock.minute += 60
                self.assertIn("Paid", jobs.complete(sim, pending))
                self.assertIn("interrupted", jobs.complete(sim, pending))
            self.assertIn("six", jobs.begin(sim, cmd)[1])
            f.s.clock_minute = sim.clock.minute
            self.assertTrue(jobs.valid(f.s.to_dict()))
            sim.clock.minute += 1080
        expected = 42 * f.accept.rate + 30 + 6
        self.assertEqual(town.sanitation, 77)
        self.assertEqual(town.stocks, stock)
        self.assertEqual(town.wealth, funds - expected)
        self.assertEqual(f.inv.count("core:copper_coin"), copper + expected)
        sim.clock.minute -= 1080
        sim.execute(f.resign)
        self.assertNotIn("site", f.s.player_employment)
        self.assertTrue(jobs.valid(f.s.to_dict()))
        sim.execute(f.accept)
        self.assertIn("six", jobs.begin(sim, f.work)[1])
        sim.clock.minute += 1440
        sim.execute(f.resign)
        self.assertFalse(f.s.player_employment)

    def test_workshop_preparation_and_relief_use_existing_staff_ledgers(self):
        f = self.fixture()
        sim, lead = f.sim, f.npc
        sim.execute(f.accept)
        day = sim.clock.minute // 1440
        book = workshop_accounts.open_day(lead, day)
        lead.x, lead.y = f.pos.value.x, f.pos.value.y
        sim.npcs._index_npc(lead)
        lead.rest = 24
        lead.work_assignment_day, lead.work_hours_today = day, 1
        for name in ("Prepare", "Relieve"):
            pending, _ = jobs.begin(sim, f.work)
            sim.clock.minute += 60
            self.assertIn(name, jobs.complete(sim, pending))
        self.assertEqual(lead.rest, 12)
        self.assertEqual(book["help_hours"], 1)
        self.assertEqual(book["batches"], 0)
        self.assertIs(workshop_accounts.prepared_shift(lead, sim.clock.minute), book)
        f.town.sanitation = 100
        self.assertIn("covered", jobs.begin(sim, f.work)[1])

    def test_indoor_reporting_and_context_escape(self):
        f = self.fixture()
        sim = f.sim
        sim.execute(f.accept)
        floor = sim.interiors.prepare_workplace(f.site)
        actor = InteriorActor(floor.uid, floor.entry_x, floor.entry_y)
        sim.interiors._put_actor("player", actor)
        state = f.s.to_dict()
        term = quests.Term([quests.hover("player_job"), "\r", "ESC", "ESC"], capacity=24)
        _interior_context_menu(f.ctx, term, actor.x, actor.y)
        self.assertEqual(f.s.to_dict(), state)
        term = quests.Term([quests.hover("player_job"), "\r", "\r"], capacity=24)
        _interior_context_menu(f.ctx, term, actor.x, actor.y)
        self.assertEqual(f.s.player_employment["total"], 1)

    def test_market_backlog_claimed_once(self):
        f = self.fixture(market=True)
        f.sim.execute(f.accept)
        f.town.market_load = 2
        pending, _ = jobs.begin(f.sim, f.work)
        f.sim.clock.minute += 60
        self.assertIn("freight", jobs.complete(f.sim, pending))
        self.assertEqual(f.town.market_load, 0)

    def test_board_and_interact_escape_retain_navigation_without_mutation(self):
        f = self.fixture()
        nav = NavigationStack(RouteState("chat", "Conversation", selected=1, scroll=1))
        initial = nav.snapshot(), f.s.to_dict()
        term = quests.Term([quests.hover("position"), "\r", "ESC", "ESC"])
        workplace_board.browse(f.ctx, term, nav, f.site)
        self.assertEqual((nav.snapshot(), f.s.to_dict()), initial)
        term = quests.Term([quests.hover("position"), "\r", "\r"])
        workplace_board.browse(f.ctx, term, nav, f.site)
        self.assertEqual(f.s.player_employment["site"], f.site)
        state = f.s.to_dict()
        term = quests.Term([quests.hover("player_job"), "\r", quests.hover("resign"), "\r",
                            "ESC", "ESC", "ESC"], capacity=20)
        _action_palette(f.ctx, term, group="interact")
        self.assertEqual(f.s.to_dict(), state)
        for frame, expected in zip(term.frames[-2:], ("resign", "player_job")):
            self.assertEqual(frame["rows"][frame["selected"]], expected)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_exact_blood_duty_matrix_and_whole_paid_command(self):
        a, b = self.fixture(), self.fixture()
        self.exercise(a)
        rows = []
        for minute, today, paid, funds, task in product(
                (479, 480, 960, 961), (0, 5, 6), (0, 11, 12, 35, 36), (0, 1, 2, 3, 4),
                ((2, 1, 16, 30), (1, 1, 16, 30), (0, 0, 16, 30), (0, 0, 15, 99), (0, 0, 0, 100))):
            rows.extend((minute, today, paid, 2, funds, *task))
        count = len(rows) // 9
        with terrain_worker() as client, industry_batches(b.sim, client, verify=True) as stats:
            self.assertEqual(b.sim.economy.industry.duties(count, rows), jobs.duties(count, rows))
            self.exercise(b)
        self.assertEqual(count, 1500)
        self.assertEqual(stats["duties"], 3)  # matrix, sign-in and completion
        self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(a.s.to_dict(), b.s.to_dict())
        self.assertEqual(a.inv.items, b.inv.items)
