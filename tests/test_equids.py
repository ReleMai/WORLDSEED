"""Animal identity, condition and the trade between speed and payload."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_blood_cargo as fixtures
from tests.test_draft_teams import stable
from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CargoCommand
from worldseed.systems import draft_teams as teams, hauling
from worldseed.systems.cargo_state import Cart, slots
from worldseed.systems.draft_profiles import COW, HORSE, MULE, DONKEY, PROFILES
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.state import LivingWorldState, CreatureState


def mixed(state, town):
    town.livestock_species_ids = list(PROFILES)
    for index, species in enumerate(PROFILES):
        uid = "livestock:town:pen:"+species+":0"
        state.creatures[uid] = CreatureState(uid, species, 15+index, 24, 0, 50, domestic=True,
                                            pen_id="pen", settlement_id=town.uid, stamina=85)


def working():
    state, town = stable(0)
    mixed(state, town)
    for a in list(state.creatures.values()):
        uid = a.species_id
        state.carts[uid] = cart = Cart(uid, 25, 26, 0, owner=town.uid)
        if not teams.assign(state, cart, a):
            raise AssertionError(a.uid)
    return state, town


class EquidTests(unittest.TestCase):
    def test_new_stock_depends_on_land_and_plan_version(self):
        def profile(version, wetness=40, slope=0, timber=30, trades=("livestock",)):
            env = SimpleNamespace(wetness=wetness, slope=slope, resources=SimpleNamespace(timber=timber))
            planner = SimpleNamespace(version=version, _env=lambda *xy:env)
            return SettlementSkeletonPlanner._livestock_profile(planner, (0,0), trades)
        self.assertEqual(profile(22, trades=("mining",)), [])
        for env, breed in (({}, HORSE), ({"slope":32}, MULE), ({"timber":70}, MULE),
                           ({"wetness":35,"slope":60}, DONKEY)):
            food = profile(21, **env)
            self.assertEqual(len(food), 2)
            self.assertEqual(profile(22, **env), food+[breed])
            self.assertEqual(profile(21, **env), food)

    def test_distinct_capacity_work_needs_and_round_trip(self):
        state, town = working()
        def animal(species):
            return state.draft_animals[state.carts[species].draft_uid]
        def speed(species, mass):
            return teams.pace(state,state.carts[species],mass)
        self.assertEqual(max(PROFILES,key=lambda s:speed(s,90000)), HORSE)
        self.assertEqual([teams.capacity(animal(k)) for k in PROFILES],
                         [365000,310000,280000,175000])
        self.assertGreater(speed(COW,325000),0)
        self.assertEqual(speed(HORSE,325000),0)
        self.assertEqual(speed(DONKEY,175001),0)
        for cart in state.carts.values():
            for _ in range(20):
                teams.step(state,cart,120000,25,26,0)
        teams.advance(SimpleNamespace(state=state),60)
        self.assertGreater(animal(MULE).stamina,animal(COW).stamina)
        self.assertGreater(animal(HORSE).hunger,animal(DONKEY).hunger)
        raw = state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).to_dict(),raw)
        raw["carts"][DONKEY]["animal"] = HORSE
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)
        for cart in state.carts.values():
            self.assertTrue(teams.release(state,cart))
        self.assertEqual(len(state.creatures),4)
        self.assertFalse(state.draft_animals)
        self.assertEqual(teams.available(state,town).species_id,COW)

    def test_yard_sources_a_fit_local_team_and_returns_it_after_rest(self):
        from worldseed.systems import dock_haul
        for species in (HORSE, MULE, DONKEY):
            with self.subTest(species=species):
                state, town = stable(0)
                mixed(state,town)
                for animal in state.creatures.values():
                    if animal.species_id != species:
                        animal.stamina = 3
                town.stocks = dict(dock_haul.CART_COST)
                porter = SimpleNamespace(uid="porter",x=25,y=26,z=0)
                cart = dock_haul.hitch_at(state,town,porter,porter,1)
                self.assertEqual(cart.animal,species)
                self.assertFalse(any(town.stocks.values()))
                uid = cart.draft_uid
                self.assertNotIn(uid,state.creatures)
                self.assertIsNone(teams.available(state,town))
                task = dock_haul.tow(state,cart,None)
                self.assertGreater(dock_haul.travel_speed(state,task),0)
                porter.x += 1
                dock_haul.follow(state,porter,task,25,26)
                self.assertEqual((cart.distance,state.draft_animals[uid].x),(1,26))
                teams.park(state,cart)
                sim = SimpleNamespace(state=state)
                teams.advance(sim,60)
                teams.advance(sim,60*9)
                self.assertIn(uid,state.creatures)
                self.assertFalse(cart.draft_uid)
                self.assertEqual(slots(cart),3)

    def test_named_market_offers_quote_and_return(self):
        from worldseed.ui.cargo_menu import _rows
        sim = fixtures.HandTests.make(self)
        s, actor = sim.state, sim.player_id
        ctx = SimpleNamespace(sim=sim,player_id=actor)
        sim.execute(CargoCommand(actor,"build","cart"))
        cart, = s.carts.values()
        _, town = stable(0)
        s.settlements[town.uid] = town
        s.visited_settlements.append(town.uid)
        mixed(s,town)
        inv = sim.entities.get(actor,Inventory)
        inv.add("core:copper_coin",200)
        def offers():
            return [(label,row) for label,row in _rows(ctx) if getattr(row,"op","")=="team"]
        with patch.object(sim.npc_commerce,"market_position",return_value=sim.player_pos):
            before = s.to_dict()
            rows = offers()
            self.assertEqual(s.to_dict(),before)
            self.assertEqual(len(rows),4)
            label, choice = next(row for row in rows if s.creatures[row[1].target].species_id==MULE)
            self.assertIn("Mule", label)
            self.assertEqual(choice.count,75)
            wallet, treasury = inv.count("core:copper_coin"), town.wealth
            wrong = CargoCommand(actor,"team",cart.uid,target=choice.target,count=1)
            self.assertEqual(hauling.operate(sim,wrong)[0],0)
            mule = s.creatures[choice.target]
            mule.thirst = 90
            self.assertEqual(hauling.operate(sim,choice)[0],0)
            self.assertNotIn(choice.target,[row.target for _,row in offers()])
            self.assertEqual((inv.count("core:copper_coin"),town.wealth), (wallet,treasury))
            mule.thirst = 0
            self.assertEqual(hauling.operate(sim,choice)[0],5)
            self.assertEqual((cart.animal,cart.draft_uid,slots(cart)),(MULE,mule.uid,6))
            self.assertNotIn(mule.uid,s.creatures)
            self.assertEqual((inv.count("core:copper_coin"),town.wealth), (wallet-75,treasury+75))
            self.assertFalse(offers())
            sim.settlement_population.active_pens[mule.pen_id] = ({(15,25)},[mule.uid])
            self.assertEqual(hauling.operate(sim,CargoCommand(actor,"release_ox",cart.uid))[0],5)
            self.assertIs(s.creatures[mule.uid],mule)
            self.assertEqual(slots(cart),3)

    def test_harness_is_visible_for_parked_and_moving_animals_only_in_sight(self):
        import pygame as pg
        from worldseed.core.coords import WorldPos
        from worldseed.presentation.caravan_art import caravan_surface, visible_carts
        state, _ = working()
        sim = SimpleNamespace(state=state,player_pos=WorldPos(25,27,0))
        self.assertEqual(list(visible_carts(sim,set())),[])
        nearby = {(25,26,0)}
        parked = [actor.look for actor in visible_carts(sim,nearby)]
        self.assertEqual({look.species for look in parked},set(PROFILES))
        def pictures(views):
            return {pg.image.tobytes(caravan_surface(pg,v),"RGBA") for v in views}
        self.assertEqual(len(pictures(parked)),4)
        for species in PROFILES:
            cart = state.carts[species]
            cart.puller = "player"
            self.assertEqual(len(list(visible_carts(sim,nearby))),3)
            moving = [a.look for a in visible_carts(sim,nearby|{(25,27,0)}) if a.look.front_hitch]
            self.assertEqual([v.species for v in moving],[species])
            self.assertTrue(pictures(moving))
            teams.park(state,cart)

    @unittest.skipUnless(sys.platform=="win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_blood_mixed_herd_conditions_and_scarcity_commit_exactly(self):
        state, town = working()
        town.stocks = {"core:barley":1, "core:wheat":1, "core:clean_water":3}
        for uid, cart in state.carts.items():
            animal = state.draft_animals[cart.draft_uid]
            animal.hunger, animal.thirst, cart.work = 31, 37, 80
        a = SimpleNamespace(state=state)
        b = SimpleNamespace(state=LivingWorldState.from_dict(state.to_dict()))
        with terrain_worker() as client, husbandry_batches(b,client,verify=True) as stats:
            for minute in (60, 120, 180, 5000000):
                teams.advance(a,minute)
                teams.advance(b,minute)
                self.assertEqual(a.state.to_dict(),b.state.to_dict())
                if minute == 60:
                    self.assertEqual(set(town.stocks.values()),{0})
            rows = [(n%86,n*23%101,n*69%101,n*73%101,n%53,n*39%750,n%7,n*3%9,n%4)
                    for n in range(8188)]
            rows.extend((85,100,100,100,1_000_000,2_000_000,1_000_000,1_000_000,k)
                        for k in range(4))
            self.assertEqual(list(b._draft_condition(rows)), teams.condition(rows))
            self.assertEqual((stats["draft"],stats["verified"],stats["fallback"],stats["errors"]),
                             (5,5,0,0))
