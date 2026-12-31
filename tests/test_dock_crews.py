"""Follow one shipment through actual NPC hands, cart slots and a crewed crossing."""
from types import SimpleNamespace as Obj
import sys
import unittest
from unittest.mock import patch

from tests.test_blood_fleets import market, money, start, ORE, WOOD, CORD
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems import dock_work, ocean_trade
from worldseed.systems.ai import NPCSystem
from worldseed.systems.cargo_state import cargo_errors, loads
from worldseed.systems.fleet_state import manifest, valid_fleet
from worldseed.systems.regional_markets import inbound
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.ui.town_accounts import town_accounts


def harbor(reg, *, carts=True, ox=True):
    sim = market(reg)
    e, state = sim.economy, sim.state
    town = state.settlements["A"]
    if carts:
        town.stocks.update({WOOD: 18, CORD: 4, "core:iron_bloom": 1})
    if ox:
        town.livestock_species_ids = ["core:cow"]
        from worldseed.systems.state import CreatureState
        state.creatures["ox"] = CreatureState("ox", "core:cow", town.x, town.y, 0, 78,
                                              domestic=True, pen_id="yard", settlement_id=town.uid)
    sim.ports = {}
    for uid, x in (("A", 0), ("C", 80)):
        yard = Obj(function="shipyard", uid="yard"+uid, entrance=(x, 4), destroyed=False)
        dock = Obj(function="dock", uid="pier"+uid, entrance=(x+9, 5), destroyed=False)
        sim.ports[uid] = Obj(plan=Obj(version=21), structures=[yard, dock])
        for role in ("sailor", "dock_porter"):
            npc = NPCState(role+uid, role+" Name", 30, role, [], x, 5, 0, uid, "west",
                           workplace_id=dock.uid, work_assignment_day=0)
            state.npcs[npc.uid] = npc
    ai = sim.npcs = NPCSystem(state, e.seed, e.history)
    ai.attach_economy(e)
    ai.settlement_physicalization = Obj(skeleton_for=sim.ports.get)
    sim.player_pos = WorldPos(1, 5)
    return sim


def act(sim, npc, minute, *, move=True):
    """Use the ordinary action clock, with a straight passable test street."""
    ai, e = sim.npcs, sim.economy
    town = sim.state.settlements[npc.settlement_id]
    if not npc.tasks:
        ai.generate_plan(npc, town, minute, "work")
    if not npc.tasks:
        return
    if npc.tasks[0]["kind"] == "move":
        if not move:
            npc.tasks.pop(0)
        else:
            origin = npc.x
            goal = npc.tasks[0]["x"]
            dx = 1 if origin < goal else -1
            task = npc.tasks[0]
            ai.world = Obj()
            line = [WorldPos(i, 5) for i in range(origin, goal+dx, dx)]
            with patch.object(ai, "movement_passable", return_value=True), patch.object(
                    ai, "_plan_walk", return_value=line):
                for i in range(20):
                    ai.execute_tick(npc, town, minute+i, sim.player_pos)
                    if npc.tasks[0] is not task:
                        break
    task = npc.tasks[0]
    ai.execute_tick(npc, town, minute+25, sim.player_pos)
    assert "complete_minute" in task
    ai.execute_tick(npc, town, task["complete_minute"], sim.player_pos)


class CrewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def voyage(self, sim):
        s, e = sim.state, sim.economy
        total = money(s)
        ship = start(sim)
        self.assertEqual((ship.handling, ship.yard_minutes), ("load", 60))
        qty = ship.goods[ORE]
        before = ship.escrow
        e.process_caravans(60)
        self.assertEqual((ship.progress, ship.escrow), (0, before))
        sailor, porter = s.npcs["sailorA"], s.npcs["dock_porterA"]
        act(sim, sailor, 60)
        self.assertEqual(ship.captain, sailor.uid)
        self.assertNotIn(sailor, sim.npcs.nearby_npcs(WorldPos(9,5)))
        for minute in (60, 120, 180):
            act(sim, porter, minute)
        self.assertEqual(ship.yard_minutes, 0)
        snapshots = []
        for t in range(240, 1350, 45):
            act(sim, porter, t)
            snapshot = s.to_dict()
            self.assertTrue(valid_fleet(snapshot))
            self.assertFalse(list(cargo_errors(snapshot)))
            self.assertEqual(manifest(s, ship), {ORE: qty})
            self.assertEqual(inbound(s)["C", ORE], qty)
            self.assertEqual(total, money(s))
            self.assertEqual(s.settlements["C"].stocks[ORE], 0)
            if s.cargo:
                restored = LivingWorldState.from_dict(snapshot)
                self.assertEqual(restored.cargo, s.cargo)
                self.assertEqual(restored.merchant_ships, s.merchant_ships)
            snapshots.append(snapshot)
            if ship.handled == qty:
                break
        self.assertEqual((ship.handled, ship.hauls), (qty, {}))
        self.assertTrue(any(v.get("cargo") for v in snapshots))
        e.process_caravans(1380)
        self.assertEqual((ship.handling, ship.progress), ("", 0))
        e.process_caravans(1620)
        self.assertEqual(ship.handling, "unload")
        self.assertEqual(ship.escrow, before)
        receiver = s.npcs["dock_porterC"]
        receiver.x = 89
        sim.npcs._index_npc(receiver)
        for t in range(1630, 2540, 45):
            act(sim, receiver, t)
            snapshots.append(s.to_dict())
            if ship.handled == qty:
                break
        self.assertEqual(ship.handled, qty)
        e.process_caravans(2580)
        self.assertEqual((ship.deliveries, s.settlements["C"].stocks[ORE]), (1, qty))
        self.assertEqual((ship.escrow, s.cargo, total), (0, {}, money(s)))
        sim.ports.clear()
        e.route_planner.ocean_lanes = lambda: ()
        ocean_trade.dispatch(e, 2880, {})
        e.process_caravans(3200)
        self.assertEqual(ship.captain, "")
        self.assertIn(sailor, sim.npcs.nearby_npcs(WorldPos(9,5)))
        self.assertEqual(total, money(s))
        snapshots.append(s.to_dict())
        return snapshots

    def test_named_deck_watches_reserve_workers_once_and_preserve_discovery(self):
        sim = harbor(self.reg)
        s, town = sim.state, sim.state.settlements["A"]
        initial_people = tuple(s.npcs)
        general = town.labor_pool["general"]
        ship = start(sim)
        self.assertEqual(tuple(ship.crew), ("mate", "boatswain"))
        self.assertEqual(len({ship.pilot, *ship.crew.values()}), 3)
        self.assertEqual(ship.crew, start(harbor(self.reg)).crew)
        self.assertEqual((town.labor_pool["general"], town.labor_pool["sailor"]), (general-3, 3))
        self.assertEqual(ocean_trade.reserve_crews(s), {"A":3})
        self.assertEqual(tuple(s.npcs), initial_people)
        self.assertFalse(town_accounts(s, town))
        s.visited_settlements = s.discovered_settlements = ["A"]
        sailor = s.npcs["sailorA"]
        sailor.name = ship.crew["mate"]  # Resolve a name collision at real embarkation.
        act(sim, sailor, 15)
        self.assertNotIn(sailor.name, ship.crew.values())
        self.assertEqual(ship.captain, sailor.uid)
        self.assertEqual(ocean_trade.reserve_crews(s), {"A":3})
        before = s.to_dict()
        ledger = "\n".join(town_accounts(s, town))
        self.assertIn("Mate " + ship.crew["mate"], ledger)
        self.assertIn("Boatswain " + ship.crew["boatswain"], ledger)
        self.assertNotIn(sailor.name, ledger)
        self.assertNotIn(ship.pilot, ledger)
        self.assertEqual(before, s.to_dict())
        self.assertEqual(LivingWorldState.from_dict(before).merchant_ships[ship.uid].crew,ship.crew)
        s.introduced_npcs = s.discovered_npcs = [sailor.uid]
        self.assertIn("Captain " + sailor.name, str(town_accounts(s, town)))

    def test_deck_roles_follow_available_hands_and_return_home(self):
        for hands in (1,2,3):
            sim = market(self.reg)
            sim.economy.world = Obj(settlement_plan_version=21)
            town = sim.state.settlements["A"]
            town.labor_pool["general"] = hands
            ship = start(sim)
            self.assertEqual(len(ship.crew), hands-1)
            self.assertEqual(ocean_trade.reserve_crews(sim.state), {"A":hands})
            roster = dict(ship.crew)
            sim.economy.process_caravans(360)
            self.assertEqual(ship.port, "C")
            self.assertEqual(ocean_trade.reserve_crews(sim.state), {"A":hands})
            ocean_trade.dispatch(sim.economy, 1440, {})
            self.assertEqual(ship.crew, roster)
            sim.economy.process_caravans(1800)
            self.assertEqual(ship.port, "A")
            self.assertEqual(ocean_trade.reserve_crews(sim.state), {})
            self.assertEqual(ship.crew, roster)

    def test_legacy_missing_deck_and_corrupt_rosters(self):
        sim = harbor(self.reg)
        ship = start(sim)
        raw = sim.state.to_dict()
        row = raw["merchant_ships"][ship.uid]
        del row["crew"]
        self.assertEqual(LivingWorldState.from_dict(raw).merchant_ships[ship.uid].crew, {})
        for roster in ([], {"captain": "Captain"}, {"mate": 1}, {"mate": "X"*129},
                       {"mate": "not\na name"}, {"mate": ship.pilot}, {"boatswain": "No mate"},
                       {"mate": "Double", "boatswain": "Double"}):
            row["crew"] = roster
            self.assertFalse(valid_fleet(raw))

    def test_captain_paid_laborer_and_ox_cart_round_trip(self):
        sim = harbor(self.reg)
        snapshots = self.voyage(sim)
        cart, = sim.state.carts.values()
        self.assertEqual((cart.puller, cart.animal), ("", "core:cow"))
        self.assertTrue(any(sum(v["holder"] == cart.uid for v in s.get("cargo", {}).values()) > 1
                            for s in snapshots))

    def test_hand_cart_and_personal_lifts(self):
        for cart in (False, True):
            with self.subTest(cart=cart):
                sim = harbor(self.reg, carts=cart, ox=False)
                self.voyage(sim)
                self.assertEqual(bool(sim.state.carts), cart)

    def test_no_remote_caulk_or_duplicated_lift_and_lod_reconciliation(self):
        sim = harbor(self.reg)
        s = sim.state
        ship = start(sim)
        porter = s.npcs["dock_porterA"]
        porter.x = 5
        act(sim, porter, 0, move=False)
        self.assertEqual(ship.yard_minutes, 60)
        porter.x = 0
        ship.yard_minutes = 0
        act(sim, porter, 30)
        self.assertEqual(len(loads(s, porter.uid)), 1)
        raw = s.to_dict()
        raw["merchant_ships"][ship.uid]["hauls"][porter.uid] *= 2
        self.assertFalse(valid_fleet(raw))
        town = s.settlements["A"]
        s.visited_settlements = s.discovered_settlements = ["A"]
        before = s.to_dict()
        self.assertIn("Loading", str(town_accounts(s, town)))
        self.assertEqual(before, s.to_dict())
        expected = manifest(s, ship)
        sim.ports.clear()
        sim.economy.process_caravans(120)
        self.assertEqual((ship.goods, s.cargo, ship.handling), (expected, {}, ""))
        self.assertFalse(porter.tasks)
        self.assertFalse(any(cart.puller for cart in s.carts.values()))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_exact_native_handling_and_sailing(self):
        a, b = harbor(self.reg), harbor(self.reg)
        with terrain_worker(require_full=True) as client, markets_batches(a, client, True) as stats:
            self.assertEqual(self.voyage(a), self.voyage(b))
        self.assertGreater(stats["handling"], 0)
        self.assertGreater(stats["sail"], 0)
        self.assertEqual((stats["errors"],stats["fallback"]), (0,0))
        self.assertEqual(stats["verified"],stats["batches"])
