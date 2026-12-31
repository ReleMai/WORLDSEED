"""Local, conserving orders, route leases, optional native parity and saved contracts."""
from copy import copy
from itertools import product
import sys
import unittest
from types import SimpleNamespace

from tests import test_dev75_commissions as quests, test_phase4_miners as mines
from tests import test_player_employment as paid, test_workplace_logistics as logistics
from tests.test_phase4_professions import fixture_piece
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.app import _save
from worldseed.core.coords import WorldPos
from worldseed.sim.commands import MinePumpCommand, PlayerJobCommand
from worldseed.systems import contract_batches, industry, mine_crews as crew, mine_pumps, player_employment as jobs
from worldseed.systems.ai import NPCSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.fleet_state import MerchantShip
from worldseed.systems.metallurgy import MetallurgySystem
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.pump_state import MinePump, pump_errors
from worldseed.systems.state import ContainerState, CropPlot, LivingWorldState, pos_key
from worldseed.ui import workplace_board
from worldseed.ui.session import NavigationStack, RouteState


class SpecialistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        paid.PlayerEmploymentTests.setUpClass()
        cls.registry = paid.PlayerEmploymentTests.registry

    def crew(self):
        state, town, npc, world, physical, _, goods, mining = mines.Phase4MinerProfessionTests.fixture(self)
        site = SimpleNamespace(uid=npc.workplace_id, function="mine_site", entrance=(0, 0),
                               condition=100, destroyed=False)
        physical.structure_by_id = lambda uid: site
        physical.cell_at = lambda pos: None
        physical.market_points = {town.uid: WorldPos(0, 0)}
        history = logistics.NullHistory()
        economy = EconomySystem(state, self.registry, b"crew", history)
        ai = NPCSystem(state, b"crew", history, world)
        ai.attach_settlement_population(physical, None)
        ai.attach_economy(economy)
        ai.attach_mining_profession(mining)
        ai.storage_access = NPCStorageAccess(state, world, physical, None, goods)
        ai.commerce = NPCCommerceSystem(state, self.registry, economy, goods, physical, ai.storage_access)
        npc.work_assignment_day = 0
        town.stocks = crew.costs(3)
        pump = state.mine_pumps["5,5,0"] = MinePump(5, 5, 0, False, fuel=0, condition=0)
        return ai, town, npc, pump

    def visit(self, ai, town, npc, pump):
        ai.generate_plan(npc, town, 480, "work")
        self.assertEqual(npc.tasks[-1]["action"], "pump_service")
        self.assertEqual(town.stocks, crew.costs(3))
        self.assertEqual(pump.crew_uid, npc.uid)
        self.assertFalse(crew.plan(ai, npc, town, 481))
        carried = False
        for minute in range(480, 660):
            if not npc.tasks:
                break
            ai.execute_tick(npc, town, minute, WorldPos(0, 0))
            if npc.inventory.get(crew.FUEL):
                self.assertFalse(any(town.stocks.get(item) for item in crew.costs(3)))
                self.assertTrue(all(npc.inventory.get(item) == 1 for item in crew.costs(3)))
                carried = True
        self.assertTrue(carried)
        self.assertEqual((npc.x, npc.y), (5, 5))
        self.assertEqual((pump.visits, pump.fuel, pump.condition, pump.crew_uid), (1, 360, 100, ""))
        self.assertFalse(any(npc.inventory.get(item) for item in crew.costs(3)))
        self.assertEqual(npc.work_hours_today, 1)
        self.assertFalse(crew.plan(ai, npc, town, 660))

    def test_shift_fetches_walks_and_services_at_the_real_mouth(self):
        self.visit(*self.crew())

    def test_work_store_transfer_and_broken_route_retain_issued_goods(self):
        ai, town, npc, pump = self.crew()
        store = ContainerState("storage:mine", 2, 2, 0, town.uid, 200000, 200000, items=crew.costs(3),
                               kind="property", settlement_id=town.uid, property_id=npc.workplace_id)
        ai.state.containers["2,2,0"] = store
        ai.generate_plan(npc, town, 480, "work")
        self.assertEqual(npc.tasks[1]["container_uid"], store.uid)
        for minute in range(480, 620):
            if not npc.tasks:
                break
            if npc.inventory.get(crew.FUEL):
                # A rockfall cuts off access after collection.
                ai.world.set_terrain(WorldPos(5, 5, -1), "core:cave_wall")
            ai.execute_tick(npc, town, minute, WorldPos(0, 0))
        self.assertEqual((pump.visits, pump.crew_uid), (0, ""))
        self.assertFalse(store.items)
        self.assertEqual(town.stocks, crew.costs(3))
        self.assertEqual({iid: npc.inventory.get(iid) for iid in crew.costs(3)}, crew.costs(3))

    def test_insufficient_capacity_and_missing_issue_never_consume_private_gear(self):
        ai, town, npc, pump = self.crew()
        npc.inventory["core:wood"] = 100000
        ai.generate_plan(npc, town, 480, "work")
        for minute in range(480, 550):
            if not npc.tasks:
                break
            ai.execute_tick(npc, town, minute, WorldPos(0, 0))
        self.assertFalse(npc.tasks or pump.crew_uid)
        self.assertEqual(town.stocks, crew.costs(3))
        npc.x = npc.y = 5
        npc.inventory = crew.costs(3)
        npc.tasks = crew.plan(ai, npc, town, 550)
        self.assertFalse(crew.perform(ai, npc, town, npc.tasks[-1], 580))
        self.assertEqual(npc.inventory, crew.costs(3))
        self.assertEqual(pump.condition, 0)

    def test_lease_survives_reload_expires_and_obeys_opt_out(self):
        ai, town, npc, pump = self.crew()
        sim = SimpleNamespace(player_id=1, state=ai.state, player_pos=WorldPos(5, 5),
                              interiors=SimpleNamespace(player_presence=lambda: None))
        toggle = MinePumpCommand(1, 5, 5, "crew")
        self.assertEqual(mine_pumps.operate(sim, toggle)[0], 1)
        self.assertFalse(pump.automatic)
        self.assertFalse(crew.plan(ai, npc, town, 480))
        self.assertEqual(mine_pumps.operate(sim, toggle)[0], 1)
        self.assertTrue(pump.automatic)
        npc.tasks = crew.plan(ai, npc, town, 480)
        raw = ai.state.to_dict()
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.mine_pumps["5,5,0"], pump)
        self.assertEqual(restored.npcs[npc.uid].tasks, npc.tasks)
        row = raw["mine_pumps"]["5,5,0"]
        row["crew_uid"] = "missing"
        self.assertTrue(list(pump_errors(raw)))
        for key in ("crew_uid", "crew_until", "visits", "automatic"):
            del row[key]
        self.assertTrue(LivingWorldState.from_dict(raw).mine_pumps["5,5,0"].automatic)
        self.assertFalse(crew.perform(ai, npc, town, npc.tasks[-1], pump.crew_until))
        self.assertFalse(npc.tasks or pump.crew_uid)
        self.assertEqual(town.stocks, crew.costs(3))

    def hire(self, f):
        rate = jobs.base_rate(f.npc) + 1
        f.sim.execute(PlayerJobCommand(f.pid, "specialist", f.site, f.npc.uid, rate))
        return PlayerJobCommand(f.pid, "work", f.site, rate=rate)

    def work(self, f, command, before_finish=None):
        pending, reason = jobs.begin(f.sim, command)
        self.assertIsNotNone(pending, reason)
        f.sim.clock.minute = f.s.clock_minute = pending.start + 60
        if before_finish:
            before_finish()
        return jobs.complete(f.sim, pending)

    def test_specialist_navigation_freight_no_free_wages_and_save(self):
        f = paid.PlayerEmploymentTests.fixture(self, market=True)
        nav = NavigationStack(RouteState("chat", "Conversation", selected=1, scroll=1))
        initial = nav.snapshot(), f.s.to_dict()
        term = quests.Term([quests.hover("specialist"), "\r", "ESC", "ESC"])
        workplace_board.browse(f.ctx, term, nav, f.site)
        self.assertEqual((nav.snapshot(), f.s.to_dict()), initial)
        term = quests.Term([quests.hover("specialist"), "\r", "\r"])
        workplace_board.browse(f.ctx, term, nav, f.site)
        job = f.s.player_employment
        self.assertEqual(job["specialty"], "freight handler")
        f.town.market_load = 8
        command = PlayerJobCommand(f.pid, "work", f.site, rate=job["base"])
        before = f.inv.count("core:copper_coin")
        self.assertIn("Paid", self.work(f, command))
        self.assertEqual(f.town.market_load, 4)
        self.assertIn("No wages", self.work(f, command, lambda: setattr(f.town, "market_load", 3)))
        self.assertEqual(f.inv.count("core:copper_coin") - before, command.rate)
        _save(f.ctx, backup=False)
        self.assertFalse(f.f.db.verify())
        raw = f.s.checkpoint_snapshot()
        self.assertEqual(LivingWorldState.from_dict(raw).player_employment, job)
        self.assertFalse(jobs.valid(dict(raw, player_employment={**job, "specialty": "fake"})))

    def test_shipwright_requires_moored_hull_materials_and_owner_funds(self):
        self.shipwright(paid.PlayerEmploymentTests.fixture(self))

    def shipwright(self, f):
        f.sim.settlement_physicalization.structure_by_id(f.site).function = "shipyard"
        cmd = self.hire(f)
        ship = MerchantShip("ship:1", f.npc.uid, f.town.uid, f.town.uid, condition=72)
        f.s.merchant_ships[ship.uid] = ship
        f.npc.wealth = 500
        f.town.stocks.update({"core:wood": 2, crew.CORD: 1})
        before = f.town.wealth + f.npc.wealth
        f.npc.wealth = 0
        self.assertIsNone(jobs.begin(f.sim, cmd)[0])
        f.npc.wealth = 500
        self.assertIn("No wages", self.work(f, cmd, lambda: setattr(ship, "destination", "away")))
        self.assertEqual(ship.condition, 72)
        ship.destination = ""
        self.assertIn("Paid", self.work(f, cmd))
        self.assertEqual(ship.condition, 100)
        self.assertEqual(f.town.stocks["core:wood"] + f.town.stocks[crew.CORD], 0)
        self.assertLess(f.npc.wealth, 500)
        self.assertEqual(f.town.wealth + f.npc.wealth + cmd.rate, before)

    def test_pump_engineer_reimbursed_only_at_mouth(self):
        f = paid.PlayerEmploymentTests.fixture(self)
        f.sim.settlement_physicalization.structure_by_id(f.site).function = "mine_site"
        cmd = self.hire(f)
        f.pos.value = p = f.pos.value.moved(7, 2)
        f.sim.world = mines.FakeWorld(self.registry)
        f.sim.world.set_terrain(p, "core:cave_mouth")
        f.sim.world.set_terrain(p.moved(0, 0, -1), "core:shaft")
        pump = MinePump(p.x, p.y, 0, False, fuel=0, condition=0)
        f.s.mine_pumps[pos_key(p.x, p.y, 0)] = pump
        for item in crew.costs(3):
            f.inv.add(item, 1)
        cash, wealth = f.inv.count("core:copper_coin"), f.town.wealth
        self.assertIn("Paid", self.work(f, cmd))
        self.assertEqual((pump.visits, pump.condition, pump.fuel), (1, 100, 360))
        self.assertGreater(wealth - f.town.wealth, cmd.rate)
        self.assertEqual(wealth - f.town.wealth, f.inv.count("core:copper_coin") - cash)

    def test_field_hand_targets_unclaimed_farm_duties(self):
        f = paid.PlayerEmploymentTests.fixture(self)
        physical = f.sim.settlement_physicalization
        physical.structure_by_id(f.site).function = "barn"
        cmd = self.hire(f)
        f.pos.value = p = f.pos.value.moved(7, 2)
        field = SimpleNamespace(uid="parcel:field", owner_uid=f.town.uid)
        physical.field_at = lambda pos: field if p == pos else None
        cell_at = physical.cell_at
        physical.cell_at = lambda pos: (SimpleNamespace(settlement_id=f.town.uid, structure_id="")
                                        if pos == p else cell_at(pos))
        plot = f.s.crops[pos_key(p.x, p.y, 0)] = CropPlot("core:wheat", p.x, p.y, 0, 0, weeds=7, vermin=42)
        f.town.property_owners[field.uid] = "player"
        self.assertIsNone(jobs.begin(f.sim, cmd)[0])
        del f.town.property_owners[field.uid]
        self.assertIn("Trap vermin", self.work(f, cmd))
        self.assertEqual((plot.vermin, plot.weeds), (0, 7))
        self.assertIn("Pull weeds", self.work(f, cmd))
        self.assertEqual(plot.weeds, 0)
        self.assertIsNone(jobs.begin(f.sim, cmd)[0])

    def test_artisan_reserves_only_unrepresented_work_and_debits_inputs_once(self):
        proc = self.registry.settlement_processes["core:iron_smelt"]
        inputs = {"core:iron_ore": 2, "core:coal": 1}
        state, town, npc, store, economy, work, proc = logistics.WorkplaceLogisticsTests.fixture(
            self, items=inputs, workers=proc.workers*2)
        site = SimpleNamespace(uid=npc.workplace_id, function="smithy", destroyed=False, condition=100)
        forge = fixture_piece("forge", "core:forge_piece", site.uid, 2, 2)
        work.physicalization = SimpleNamespace(structure_by_id=lambda uid: site,
                                                skeleton_for=lambda uid: SimpleNamespace(pieces=[forge]))
        job = state.player_employment = dict(site=site.uid, town=town.uid, specialty="artisan",
                                             process="", finished=False, order_day=-1, hired=0, base=1)
        assignments = [(proc, proc.workers)]
        contract_batches.reserve(economy, town, 1, assignments, {"smith": [npc]})
        self.assertEqual(job["order_day"], -1)
        assignments = [(proc, 2*proc.workers)]
        contract_batches.reserve(economy, town, 1, assignments, {"smith": [npc]})
        self.assertEqual(assignments[0][1], proc.workers)
        self.assertEqual(job["process"], proc.id)
        self.assertEqual(store.items, inputs)
        sim = SimpleNamespace(state=state, registry=self.registry, economy=economy, workplace_logistics=work,
                              clock=SimpleNamespace(minute=1500), metallurgy=MetallurgySystem(state, self.registry, b"test"))
        batch = contract_batches.available(sim, town, site, 1500)
        self.assertTrue(batch)
        self.assertTrue(contract_batches.finish(sim, town, SimpleNamespace(foreman=npc), batch))
        self.assertFalse(contract_batches.finish(sim, town, SimpleNamespace(foreman=npc), batch))
        self.assertEqual(store.items, {"core:iron_bloom": 1})
        self.assertFalse(contract_batches.available(sim, town, site, 1500))

    def test_automatic_daily_order_reduces_town_output_until_staffed(self):
        def allocate(hired):
            registry = copy(self.registry)
            process = registry.settlement_processes["core:iron_smelt"]
            registry.settlement_processes = {process.id: process}
            inputs = {"core:iron_ore": 200, "core:coal": 100}
            fixture = SimpleNamespace(registry=registry)
            state, town, npc, store, econ, work, proc = logistics.WorkplaceLogisticsTests.fixture(
                fixture, stocks=inputs)
            town.population = 1200
            town.knowledge = ["tech:smelting"]
            site = SimpleNamespace(uid=npc.workplace_id, function="smithy", destroyed=False, condition=100)
            forge = fixture_piece("forge", "core:forge_piece", site.uid, 2, 2)
            work.physicalization = SimpleNamespace(structure_by_id=lambda uid: site,
                                                    skeleton_for=lambda uid: SimpleNamespace(pieces=[forge]))
            if hired:
                state.player_employment = dict(site=site.uid, town=town.uid, specialty="artisan",
                                               process="", finished=False, order_day=-1, hired=0, base=1)
            assignments = econ._reserve_labor(town, 1)
            self.assertEqual(len(assignments), 1)
            for process, count in assignments:
                econ._run_process(town, process, count, 1, 1440)
            return state, town, store

        _, local, normal = allocate(False)
        held, town, shop = allocate(True)
        self.assertEqual(held.player_employment["order_day"], 1)
        self.assertEqual(held.player_employment["process"], "core:iron_smelt")
        def generated(town, store):
            return town.stocks.get(crew.IRON, 0) + store.items.get(crew.IRON, 0)

        self.assertEqual(generated(town, shop) + 1, generated(local, normal))
        self.assertEqual(town.stocks[crew.FUEL] + shop.items.get(crew.FUEL, 0),
                         local.stocks[crew.FUEL] + normal.items.get(crew.FUEL, 0) + 1)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_blood_boundaries_and_exact_named_worker_state(self):
        a, b = self.crew(), self.crew()
        self.visit(*a)
        rows = []
        for row in product((0, 1), (0, 20, 21, 92, 93, 100), (0, 120, 121, 2880), (0, 1, 96, 512),
                           (0, 1), (0, 1), (0, 1), (0, 1)):
            rows.extend(row)
        count = len(rows) // 8
        with terrain_worker() as client, industry_batches(b[0], client, verify=True) as stats:
            self.assertEqual(b[0].economy.industry.maintenance(count, rows), industry.maintenance(count, rows))
            self.visit(*b)
        self.assertEqual(count, 3072)
        self.assertGreaterEqual(stats["maintenance"], 2)
        self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(a[0].state.to_dict(), b[0].state.to_dict())

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_blood_shipwright_refit_exact_state_and_payroll(self):
        first, second = (paid.PlayerEmploymentTests.fixture(self) for _ in range(2))
        self.shipwright(first)
        with terrain_worker() as client, industry_batches(second.sim, client, verify=True) as stats:
            self.shipwright(second)
        self.assertGreater(stats["maintenance"], 0)
        self.assertGreater(stats["duties"], 0)
        self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(first.s.to_dict(), second.s.to_dict())
        self.assertEqual(first.inv.items, second.inv.items)
