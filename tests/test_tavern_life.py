"""Travellers share real rooms and spend real money, on simulation boundaries only."""
from copy import deepcopy
from itertools import product
from types import SimpleNamespace
import sys
import unittest

from tests import test_dev87_crowds as doors, test_taverns as inn
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.core.rng import hash_u64
from worldseed.systems import industry, taverns, tavern_rounds, tavern_visits
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.npc_schedule import schedule_at
from worldseed.systems.state import LivingWorldState, HouseholdState, NPCState, PropertyState
from worldseed.ui.tavern import counter


class EveningTests(unittest.TestCase):
    def setUp(self):
        inn.TavernTests.setUp(self)
        self.s = self.sim.state
        self.town.prices[tavern_rounds.ALE] = 3
        self.parlor = self.ground.rooms[0].rect
        self.patrons = []
        self.time(1020)

    def time(self, minute):
        self.s.clock_minute = self.sim.clock.minute = minute

    def seat(self, count=2):
        # Choose two different deterministic d6 rolls and willing players.
        rolls = set()
        for i in range(100):
            uid = f"traveller:{i}"
            die = hash_u64(self.sim.seed, "inn-dice", uid, 34) % 6
            if (any(hash_u64(self.sim.seed, "inn-round", uid, h) % 100 > 35 for h in (34, 35))
                    or die in rolls):
                continue
            rolls.add(die)
            n = NPCState(uid, uid, 23, "miner", [], 9, 9, 0, "home", "", rest=40, wealth=90)
            n.family_uid = uid
            self.s.households[uid] = HouseholdState(uid, "home", [uid])
            n.needs["social"] = 80
            n.tasks = [dict(kind="perform", action="tavern", visit_property=self.ground.building_id,
                            next_round=1020, closing=1140, inn_evening=1040)]
            self.s.npcs[uid] = n
            x = self.parlor.x + self.parlor.w//2 + len(self.patrons)*1300
            y = self.parlor.y + self.parlor.h//2
            self.sim.interiors._put_actor(uid, InteriorActor(self.ground.uid, x, y, x, y))
            self.patrons.append(n)
            if len(self.patrons) == count:
                return
        self.fail("Could not find deterministic players")

    def play(self, minute=1020):
        self.time(minute)
        tavern_rounds.play(self.sim.interiors, self.ground, self.town, minute)

    def coins(self):
        return (self.inv.count(taverns.COIN) + self.target.wealth + self.town.wealth
                + sum(n.wealth for n in self.patrons))

    def test_player_wins_first_room_visitors_win_rest_and_checkout_is_exclusive(self):
        self.seat()
        self.s.properties["building"] = PropertyState("building", "home", "inn", "home", 50, 1, 2)
        terms = inn.TavernTests.terms(self, "inn_room")
        self.assertEqual(len(terms), 6)
        start = self.coins()
        taverns.exchange(self.sim, self.target, terms[0])
        self.patrons[0].rest = 75
        self.play()
        self.assertEqual(self.coins(), start)
        self.assertEqual(list(self.s.tavern_guests), [self.patrons[0].uid])
        self.assertEqual(len({r["room"] for _, r in taverns.occupants(self.s, "building", 1020)}), 2)
        self.assertFalse(list(taverns.guest_rooms(self.sim, self.ground)))
        self.assertFalse(list(taverns.occupants(self.s, "building", 2040)))
        tavern_visits.open_tables(self.sim.npcs, 2040)
        self.assertFalse(self.s.tavern_guests)

    def test_npcs_win_first_stale_quote_fails_saved_occupancy_rejects_duplicates(self):
        self.seat()
        self.s.properties["building"] = PropertyState("building", "home", "inn", "home", 50, 1, 1)
        cmd = inn.TavernTests.terms(self, "inn_room")[0]
        self.play()
        stock = self.inv.count(taverns.COIN)
        self.assertIn("no longer", taverns.exchange(self.sim, self.target, cmd))
        self.assertEqual(stock, self.inv.count(taverns.COIN))
        before = deepcopy(self.s.to_dict())
        self.assertIn("other guest", counter(self.sim, self.target).payload["reply"])
        self.assertEqual(before, self.s.to_dict())
        uid, lease = next(iter(self.s.tavern_guests.items()))
        loaded = LivingWorldState.from_dict(before)
        self.assertEqual(loaded.tavern_guests, self.s.tavern_guests)
        door = SimpleNamespace(role="entrance", property_id="building", owner_uid="home",
                               keyholder_uids=[], guest_access_until={})
        self.assertTrue(self.sim.property_security.authorized_actor(door, uid))
        self.time(2040)
        self.assertFalse(self.sim.property_security.authorized_actor(door, uid))
        before["tavern_stay"] = lease
        with self.assertRaisesRegex(ValueError, "double booked"):
            LivingWorldState.from_dict(before)
        del before["tavern_stay"]
        before["tavern_guests"] = {"missing": lease}
        with self.assertRaisesRegex(ValueError, "unknown tavern"):
            LivingWorldState.from_dict(before)
        del before["tavern_guests"]
        self.assertEqual(LivingWorldState.from_dict(before).tavern_guests, {})

    def simulate_evening(self):
        self.seat()
        start = self.coins()
        ale = tavern_rounds.ALE
        self.town.stocks[ale] = 6
        self.sim.interiors._remove_actor("player")
        self.play()
        again = deepcopy(self.s.to_dict())
        self.play()
        self.assertEqual(again, self.s.to_dict())
        self.play(1050)
        for n in self.patrons:
            self.assertEqual(tavern_rounds.intoxication(n, 1050), 110)
            self.assertIn("drunk", self.s.interior_actors[n.uid].action)
            self.assertEqual(tavern_rounds.intoxication(n, 1160), 0)
            self.assertLess(n.needs["social"], 80)
            self.assertIn("dice", self.s.interior_actors[n.uid].action)
        a, b = self.patrons
        self.assertGreater(a.relationships[b.uid]["trust"], 0)
        wins, losses = [sum(e["amount"] for h in self.s.households.values()
                            for e in h.ledger if e["kind"] == label)
                        for label in ("dice_winnings", "dice_losses")]
        self.assertGreater(wins, 0)
        self.assertEqual(wins, losses)
        self.assertEqual(self.store.items[ale] + self.town.stocks[ale], 2)
        self.assertEqual(self.coins(), start)
        return self.s.to_dict()

    def test_drink_socialize_gamble_offscreen_conserve_and_reload(self):
        raw = self.simulate_evening()
        loaded = LivingWorldState.from_dict(raw)
        self.assertEqual(tavern_rounds.intoxication(loaded.npcs[self.patrons[0].uid], 1050), 110)

    def test_closed_counter_unreachable_seats_and_party_members_do_not_pay(self):
        self.seat()
        a, b = self.patrons
        self.store.items[tavern_rounds.ALE] = 2
        actor = self.s.interior_actors[a.uid]
        actor.waypoints.append([actor.x + 500, actor.y])
        self.s.player_party.append(b.uid)
        self.play()
        actor.waypoints.clear()
        self.s.player_party.clear()
        self.sim.interiors._remove_actor(self.target.uid)
        self.play(1050)
        self.assertEqual(self.store.items[tavern_rounds.ALE], 2)
        self.assertFalse(self.s.tavern_guests)
        self.assertEqual((a.wealth, b.wealth), (90, 90))
        self.assertFalse(a.relationships)

    def test_drunk_greeting_requires_an_introduced_patron(self):
        from worldseed.systems.conversation import _greeting
        self.simulate_evening()
        guest = self.patrons[0]
        self.assertIn("met", _greeting(self.sim, guest))
        self.s.introduced_npcs.append(guest.uid)
        before = deepcopy(self.s.to_dict())
        self.assertIn("ale", _greeting(self.sim, guest))
        self.assertEqual(before, self.s.to_dict())

    def test_empty_bar_and_hardship_cannot_spend_or_create_stock(self):
        self.seat()
        a, b = self.patrons
        self.s.households[a.uid].food_shortage = 1
        b.wealth = 5
        self.play()
        self.assertFalse(self.s.tavern_guests)
        self.assertEqual((a.wealth, b.wealth), (90, 5))
        self.assertNotIn(tavern_rounds.ALE, self.store.items)
        self.assertGreater(a.relationships[b.uid]["trust"], 0)

    def test_a_renter_takes_real_stairs_rests_then_comes_down(self):
        self.seat(1)
        self.play()
        n, = self.patrons
        actor = self.s.interior_actors[n.uid]
        prior = n.rest
        for _ in range(100):
            plan = self.s.interiors[actor.space_id]
            tavern_visits.visit(self.sim.interiors, n, actor, plan, self.town, 1140)
            if actor.action == "sleeping in a rented room":
                break
        lease = self.s.tavern_guests[n.uid]
        self.assertEqual(actor.space_id, lease["space"])
        bed = next(b for b in self.upper.furniture if b.uid == lease["bed"])
        self.assertEqual((actor.x, actor.y), self.sim.interiors.fixture_target(self.upper, bed))
        self.assertLess(n.rest, prior)
        for _ in range(80):
            tavern_visits.visit(self.sim.interiors, n, actor, self.upper, self.town, 1800)
            if actor.space_id == self.ground.uid:
                break
        self.assertEqual(actor.space_id, self.ground.uid)

    def test_free_time_uses_actual_door_and_children_never_join(self):
        sim, town, shell, entries = doors.setup("inn")
        floor = next(iter(sim.state.interiors.values()))
        keeper = doors.resident("keeper", 3, 5)
        keeper.occupation, keeper.workplace_id = "innkeeper", shell.uid
        sim.state.npcs[keeper.uid] = keeper
        sim.interiors._put_actor(keeper.uid, InteriorActor(floor.uid, floor.entry_x, floor.entry_y))
        now = 1140
        places = tavern_visits.open_tables(sim.npcs, now)[town.uid]
        for i in range(100):
            guest = doors.resident("guest:" + str(i), 3, 5)
            if (schedule_at(guest, sim.seed, now).activity in ("leisure", "personal")
                    and hash_u64(sim.seed, "inn-evening", guest.uid, now//60) % 100 < 45):
                break
        sim.state.npcs[guest.uid] = guest
        sim.npcs.rebuild_spatial_index()
        guest.age = 17
        tavern_visits.invite(sim.npcs, guest, town, now, places)
        self.assertFalse(guest.tasks)
        guest.age = 30
        entries["south"].locked = entries["east"].locked = True
        tavern_visits.invite(sim.npcs, guest, town, now, places)
        self.assertFalse(guest.tasks)
        entries["south"].locked = False
        tavern_visits.invite(sim.npcs, guest, town, now, places)
        self.assertEqual(guest.tasks[0]["interior_visit_door_uid"], "south")
        self.assertTrue(sim.interiors.enter_visit_npc(guest, "south", now))
        guest.tasks.pop(0)
        actor = sim.state.interior_actors[guest.uid]
        for _ in range(50):
            tavern_visits.visit(sim.interiors, guest, actor, floor, town, now)
            if "next_round" in guest.tasks[0]:
                break
        self.assertEqual(guest.tasks[0]["next_round"], 1170)
        self.assertEqual((actor.x, actor.y), (actor.target_x, actor.target_y))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_native_round_matrix_and_whole_evening_state(self):
        rows = []
        for row in product((0, 4, 999999), (0, 100), (0, 100), (0, 255),
                           (0, 104, 105, 180), (0, 3, 100), (0, 1, 24), (0, 45, 99), (16, 17, 23)):
            rows.extend(row)
        count = len(rows)//9
        expected = self.simulate_evening()
        self.setUp()
        with terrain_worker() as worker, industry_batches(self.sim, worker, verify=True) as stats:
            self.assertEqual(industry.tavern(count, rows), self.sim.economy.industry.tavern(count, rows))
            self.assertEqual(expected, self.simulate_evening())
        self.assertEqual((stats["verified"], stats["tavern"], stats["errors"], stats["fallback"]), (3, 3, 0, 0))
