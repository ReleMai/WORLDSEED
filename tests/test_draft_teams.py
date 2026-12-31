"""One animal, one yoke and a conserved share of the fodder store."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems import draft_teams as draft
from worldseed.systems.cargo_state import Cart, cargo_errors
from worldseed.systems.state import LivingWorldState, SettlementState, CreatureState


def stable(count=1):
    s = LivingWorldState(clock_minute=0)
    town = SettlementState("town","Stable",0,0,20,25,55,"c","r","f",
                           livestock_species_ids=[draft.COW])
    s.settlements[town.uid] = town
    for ordinal in range(count):
        uid = f"livestock:town:pen:core:cow:{ordinal}"
        s.creatures[uid] = CreatureState(uid, draft.COW, 15+ordinal, 24, 0, 78,
                                         domestic=True, pen_id="pen", settlement_id=town.uid,
                                         last_product_day=9, stamina=85)
    return s, town


def hitch(state, town, key="cart"):
    state.carts[key] = cart = Cart(key,25,26,0,owner=town.uid)
    draft.assign(state, cart, draft.available(state,town))
    return cart


class DraftTeamTests(unittest.TestCase):
    def test_lease_conserves_the_pen_and_blocks_double_hiring(self):
        state, town = stable()
        uid, = state.creatures
        first = hitch(state, town)
        self.assertEqual(first.draft_uid, uid)
        self.assertFalse(state.creatures)
        self.assertEqual(hitch(state, town, "other").draft_uid, "")
        raw = state.to_dict()
        reloaded = LivingWorldState.from_dict(raw)
        self.assertEqual(raw, reloaded.to_dict())
        cart = reloaded.carts[first.uid]
        self.assertTrue(draft.release(reloaded, cart))
        self.assertEqual(reloaded.creatures[uid].last_product_day, 9)
        self.assertFalse(reloaded.draft_animals)
        raw["creatures"][uid] = raw["draft_animals"][uid]
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)
        raw["creatures"].clear()
        raw["carts"]["other"].update(draft_uid=uid, animal=draft.COW)
        self.assertTrue(list(cargo_errors(raw)))

    def test_legacy_paid_hire_upgrades_once_even_without_town_or_pen(self):
        raw = LivingWorldState().to_dict()
        raw["carts"] = {"old": dict(uid="old", x=1, y=2, z=0, animal="core:cow", owner="player")}
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(len(state.draft_animals), 1)
        ox = state.draft_animals[state.carts["old"].draft_uid]
        self.assertTrue(ox.name)
        self.assertEqual(LivingWorldState.from_dict(state.to_dict()).to_dict(), state.to_dict())
        self.assertTrue(draft.release(state,state.carts["old"]))
        self.assertFalse(state.creatures)
        self.assertFalse(state.draft_animals)

    def test_laden_work_costs_more_and_a_parked_ox_recovers(self):
        s,town = stable(2)
        a, b = hitch(s,town), hitch(s,town,"b")
        for _ in range(25):
            for cart, weight in ((a,10000),(b,180000)):
                draft.step(s,cart,weight,26,27,0)
        light, heavy = s.draft_animals[a.draft_uid], s.draft_animals[b.draft_uid]
        self.assertGreater(draft.pace(s,a,10000), draft.pace(s,b,180000))
        sim = SimpleNamespace(state=s)
        draft.advance(sim,60)
        self.assertGreater(light.stamina,heavy.stamina)
        before = heavy.stamina
        draft.advance(sim,60)
        self.assertEqual(heavy.stamina,before)
        draft.advance(sim,120)
        self.assertGreater(heavy.stamina,before)
        self.assertEqual(b.distance,25)
        heavy.thirst=90
        self.assertEqual(draft.pace(s,b,0),0)
        draft.advance(sim,600)
        self.assertFalse(s.draft_animals)
        self.assertEqual(len(s.creatures),2)

    def test_rejects_unreserved_feed_before_writing_and_falls_back_once(self):
        state,town = stable()
        cart = hitch(state,town)
        ox = state.draft_animals[cart.draft_uid]
        ox.hunger, ox.thirst = 30, 35
        worker = Mock()
        worker.simulation.return_value = ([85,0,0,1,1],0)
        sim = SimpleNamespace(state=state)
        before = state.to_dict()
        with husbandry_batches(sim, worker, verify=True):
            with self.assertRaises(AssertionError):
                draft.advance(sim,60)
            self.assertEqual(state.to_dict(),before)
        with husbandry_batches(sim, worker, verify=False) as stats:
            draft.advance(sim,60)
            self.assertEqual((stats["errors"],stats["fallback"]),(1,1))
            self.assertEqual((ox.hunger,ox.thirst),(32,38))
            self.assertEqual(ox.last_need_minute,60)
            self.assertFalse(town.stocks)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_python_blood_hourly_and_long_gap_state_matches_exactly(self):
        state, town = stable(2)
        town.stocks = {"core:barley":1, "core:clean_water":1}
        for key in ("first", "second"):
            cart = hitch(state, town, key)
            ox = state.draft_animals[cart.draft_uid]
            ox.hunger, ox.thirst, cart.work = 30, 35, 120
        a = SimpleNamespace(state=state)
        b = SimpleNamespace(state=LivingWorldState.from_dict(state.to_dict()))
        with terrain_worker() as client, husbandry_batches(b, client, verify=True) as stats:
            for minute in (60, 120, 180, 5000000):
                draft.advance(a, minute)
                draft.advance(b, minute)
                self.assertEqual(a.state.to_dict(), b.state.to_dict())
                if minute == 60:
                    self.assertEqual(set(town.stocks.values()), {0})
                    self.assertEqual(sorted(c.thirst for c in state.draft_animals.values()), [1,39])
            rows = [(n%86, n*23%101, n*69%101, n*73%101, n%53, n*39%750,
                     n%7, n*3%9) for n in range(4095)]
            rows.append((85,100,100,100,1_000_000,2_000_000,1_000_000,1_000_000))
            self.assertEqual(list(b._draft_condition(rows)), draft.condition(rows))
            self.assertEqual((stats["draft"],stats["verified"],stats["fallback"],stats["errors"]), (5,5,0,0))
