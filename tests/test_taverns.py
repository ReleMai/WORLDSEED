"""Physical guest rooms, a finite menu and persistent, time-limited access."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from tests import test_dev90_chat as chat
from worldseed.sim.commands import RestCommand
from worldseed.systems import inn_staff, meal_quality, taverns
from worldseed.systems.interior_floors import prepare_floors
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture
from worldseed.systems.interior_templates import profile_for
from worldseed.systems.interiors import exit_reachable
from worldseed.systems.state import ContainerState, LivingWorldState
from worldseed.ui.tavern import counter
from worldseed.world.regional_plan import StructurePlanState


class TavernTests(TestCase):
    def setUp(self):
        chat.ChatTests.setUp(self)
        self.target.occupation = "innkeeper"
        self.target.workplace_id = "building"
        self.sim.clock.minute = self.sim.state.clock_minute = 480
        ground = self.ground = chat.ChatTests.inside(self)
        ground.width, ground.height = 24000, 20000
        ground.entry_x, ground.entry_y = 3500, 2000
        self.site = site = StructurePlanState("building", "town", "core:inn", "inn",
            footprint=[(x, y) for x in range(4) for y in range(4)], entrance=(1, 1), enclosed=True)
        from worldseed.systems.interior_templates import rooms_for_profile
        ground.rooms, ground.walls, (ground.entry_x, ground.entry_y) = rooms_for_profile(
            ground.uid, profile_for(site), ground.width, ground.height)
        self.upper = prepare_floors(self.sim.interiors, ground, site, profile_for(site), new_ground=True)[1]
        ground.walls.clear()
        ground.furniture.append(InteriorFurniture("bar", "core:water_barrel_piece", 4000, 500, 800, 800))
        self.store = ContainerState("cask", 9, 9, 0, "home", 100000, 100000, {"core:bread": 4},
              settlement_id="home", property_id=ground.building_id, interior_space_id=ground.uid,
              interior_furniture_uid="bar", profile_id="core:inn_barrel")
        self.sim.state.containers["indoor-storage:cask"] = self.store
        self.sim.interiors._storage_by_space[ground.uid] = {"bar": self.store}

    def terms(self, subject):
        return [c for _, c in counter(self.sim, self.target).payload["terms"] if c.subject == subject]

    def test_room_map_is_observational_and_selects_only_lodging(self):
        before = deepcopy(self.sim.state.to_dict())
        frames = chat.ChatTests.graphical(self, ["UI_SELECT:0", "UI_ACTION:plot:0", "UI_ACTION:chat:root", "ESC"])
        data = frames[1][0]
        self.assertTrue(data["plan_map"][1])
        self.assertTrue(all("night" in row for row in data["offers"]))
        self.assertEqual(frames[3][0]["topic"],"chat")
        self.assertEqual(before,self.sim.state.to_dict())

    def test_narrow_graphical_escape_preserves_quote_and_world(self):
        before = deepcopy(self.sim.state.to_dict())
        frames = chat.ChatTests.graphical(self, ["UI_SELECT:0", "UI_SELECT:1", "ESC", "ESC", "ESC"])
        self.assertEqual([data["topic"] for data, _ in frames],
                         ["chat", "tavern", "confirm", "tavern", "chat"])
        self.assertEqual(frames[3][1], "tavern:1")
        self.assertEqual(before, self.sim.state.to_dict())

    def test_aged_inventory_coins_and_surplus_are_conserved(self):
        s, bread = self.sim.state, "core:bread"
        self.town.stocks[bread] = 40
        meal_quality.mark(s, "container:cask", bread, 2, 91)
        cmd = self.terms("inn_food")[-1]
        self.assertEqual(cmd.amount, 2)
        coins = lambda: self.inv.count(taverns.COIN) + self.target.wealth + self.town.wealth
        start = coins()
        self.sim.execute(cmd)
        self.assertEqual(coins(), start)
        self.assertEqual(self.inv.count(bread), 2)
        self.assertEqual(meal_quality.next_grade(s, "player", bread), 91)
        self.assertEqual(self.town.stocks[bread] + self.store.items[bread], 42)
        self.town.stocks[bread] = 0
        self.sim.execute(self.terms("inn_food")[-1])
        self.assertEqual(self.terms("inn_food"), [])
        self.assertEqual(self.inv.count(bread), 6)

    def test_counter_rejects_wrong_price_closed_locked_or_distant(self):
        cmd = self.terms("inn_food")[0]
        self.sim.execute(replace(cmd, copper=0))
        self.sim.execute(replace(cmd, amount=-1))
        self.store.locked = True
        self.sim.execute(cmd)
        self.store.locked = False
        self.sim.clock.minute = 1310
        self.sim.execute(cmd)
        self.sim.clock.minute = 480
        self.sim.interiors.player_presence().x = 6000
        self.sim.execute(cmd)
        self.assertEqual(self.inv.count(taverns.COIN), 200)
        self.assertEqual(self.store.items["core:bread"], 4)

    def test_multilevel_room_real_bed_payment_access_and_checkout(self):
        s = self.sim.state
        rows = self.terms("inn_room")
        self.assertGreaterEqual(len({r.item_id for r in rows}), 2)
        cmd = rows[0]
        self.assertFalse(s.tavern_stay)
        self.sim.execute(cmd)
        self.sim.execute(cmd)
        self.assertEqual(self.inv.count(taverns.COIN), 200 - cmd.copper)
        self.assertEqual(s.tavern_stay["until"], 2040)
        self.assertEqual(self.terms("inn_room"), [])
        self.assertEqual(taverns.rest_minutes(self.sim, self.ground), 0)
        entry = SimpleNamespace(role="entrance", property_id=self.site.uid, owner_uid="home", settlement_id="home",
                                keyholder_uids=[], guest_access_until={})
        s.clock_minute = 1400
        self.assertTrue(self.sim.property_security.authorized_player(entry))
        entry.role = "interior_door"
        self.assertFalse(self.sim.property_security.authorized_player(entry))
        for row in rows[::3]:
            bed = next(b for b in self.upper.furniture if b.uid == row.item_id)
            point = self.sim.interiors.fixture_target(self.upper, bed)
            self.assertTrue(exit_reachable(self.upper, *point))
            self.sim.interiors._put_actor("player", InteriorActor(self.upper.uid, *point))
            minutes = self.sim._rest(RestCommand(1, 300))
            self.assertEqual(minutes, 300 if row == cmd else 0)
        self.sim.clock.minute = s.clock_minute = 2040
        entry.role = "entrance"
        self.assertFalse(self.sim.property_security.authorized_player(entry))
        self.assertEqual(taverns.rest_minutes(self.sim, self.upper), 0)

    def test_persistent_lease_rejects_bad_dates_and_missing_beds(self):
        self.sim.execute(self.terms("inn_room")[0])
        raw = self.sim.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).tavern_stay, self.sim.state.tavern_stay)
        for key, value in [("until", 400), ("until", True), ("bed", "missing"), ("space", self.ground.uid)]:
            corrupt = deepcopy(raw)
            corrupt["tavern_stay"][key] = value
            with self.assertRaisesRegex(ValueError, "tavern"):
                LivingWorldState.from_dict(corrupt)
        del raw["tavern_stay"]
        self.assertEqual(LivingWorldState.from_dict(raw).tavern_stay, {})

    def test_promote_existing_surplus_labor_once_without_moving_households(self):
        state = self.sim.state
        skel = SimpleNamespace(structures=[self.site], plan=SimpleNamespace(housing_capacity=2))
        people = [self.guard, self.target]
        for n in people:
            n.occupation, n.workplace_id = "cook", "kitchen"
        positions = [(n.x,n.y,n.home_id) for n in people]
        for actors in (people, list(reversed(people))):
            self.assertEqual(inn_staff.upgrade_staff(b"seed", state, self.town, skel, actors), [])
        self.assertEqual(sorted(n.occupation for n in people), ["cook", "innkeeper"])
        self.assertEqual(positions, [(n.x,n.y,n.home_id) for n in people])


    def test_shift_meal_requires_local_stock_and_a_reachable_fixture(self):
        from worldseed.systems.state import HouseholdState
        s = self.sim.state
        self.target.family_uid = "family"
        self.target.hunger = 60
        self.target.inventory.clear()
        s.households["family"] = HouseholdState("family", "home", [self.target.uid])
        self.store.profile_id = "core:pantry_cabinet"
        actor = s.interior_actors[self.target.uid]
        def serve():
            return inn_staff.staff_meal(self.sim.interiors, self.target, self.ground, actor, 600)
        self.store.locked = True
        self.assertFalse(serve())
        self.store.locked = False
        self.assertTrue(serve())
        self.assertEqual(self.store.items["core:bread"], 4)
        actor.x = 3500
        self.assertTrue(serve())
        self.assertLess(self.target.hunger, 60)
        self.assertEqual(self.store.items["core:bread"], 2)
        self.assertEqual(self.target.inventory.get("core:bread"), 1)

    def test_busy_well_releases_shift_without_giving_a_free_drink(self):
        from unittest.mock import patch
        from worldseed.systems import npc_water
        system = self.sim.npcs.professions
        self.target.thirst = 95
        with patch.object(npc_water, "materialized", return_value=True), \
                patch.object(npc_water, "draw_tasks", return_value=[]), \
                patch.object(system, "_withdraw_tasks", return_value=[]):
            plan = npc_water.plan_drink(system, self.target, self.town, 500)
        self.assertEqual(plan[0]["reason"], "water")
        self.assertEqual(self.target.thirst, 95)
        self.assertTrue(npc_water.retry_later(self.target, self.town, 559))
        self.assertFalse(npc_water.retry_later(self.target, self.town, 560))
        self.target.inventory[npc_water.WATER] = 1
        self.assertFalse(npc_water.retry_later(self.target, self.town, 505))


    def test_shift_survives_a_cross_town_walk_but_urgent_thirst_preempts(self):
        keeper, ai = self.target, self.sim.npcs
        keeper.x, keeper.y = self.sim.player_pos.x + 100, self.sim.player_pos.y
        self.assertTrue(ai._tick_managed(keeper, self.sim.player_pos))
        keeper.hunger, keeper.thirst, keeper.rest = 50, 35, 55
        self.assertEqual(ai.select_utility_goal(keeper, self.town, 500)[0], "work")
        keeper.thirst = 90
        self.assertEqual(ai.select_utility_goal(keeper, self.town, 500)[0], "drink")
