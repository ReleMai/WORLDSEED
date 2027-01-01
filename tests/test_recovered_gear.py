"""Real body and strongbox actions bind attributes once, on validated recovery."""
from copy import deepcopy
from unittest import TestCase

from tests import test_dev91_combat, test_frontier_company
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FrontierCommand, TacticalCommand, TakeFromContainerCommand, StoreCommand
from worldseed.systems import aftermath, frontier_actions
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import ContainerState, LivingWorldState, pos_key


class BodyEquipmentTests(TestCase):
    setUp = test_dev91_combat.AfterFightTests.setUp
    knock_out = test_dev91_combat.AfterFightTests.knock_out
    knife = "core:stone_knife"

    def test_invalid_batch_and_second_search_cannot_add_gear(self):
        sim = self.sim
        person = self.knock_out("person")
        person.inventory[self.knife] = 2
        sim.execute(TacticalCommand(1, person.uid, "finish"))
        from worldseed.ui.gear_compare import loot
        snapshot = deepcopy(sim.state.to_dict())
        card = loot(sim,person.uid,self.knife,2,"body")
        self.assertEqual(snapshot,sim.state.to_dict())
        before = set(sim.state.artifacts)
        deliveries = []
        sim._gathered_callback = lambda cmd, rows: deliveries.append(rows)
        keys = "|".join(lot.token for lot in aftermath.belongings(sim, person))
        sim.execute(TacticalCommand(1, person.uid, "loot_body", exchange_id=keys + "|gone"))
        self.assertEqual(set(sim.state.artifacts), before)
        for _ in range(2):
            sim.execute(TacticalCommand(1, person.uid, "loot_body", exchange_id=keys))
        self.assertEqual(self.inv.count(self.knife), 2)
        gear = [a for uid, a in sim.state.artifacts.items() if uid not in before]
        self.assertEqual(len(gear), 2)
        self.assertEqual((card["title"],card["quality"],card["rarity"]),
                         (gear[0].name,gear[0].quality,gear[0].components["gear"]["rarity"]))
        rows, = deliveries
        self.assertEqual([(e.item_id, e.amount) for e in rows],
                         [(self.knife, 1), (self.knife, 1), ('core:copper_coin', 12)])
        self.assertCountEqual([(e.mark.name, e.mark.traits) for e in rows if e.mark],
                              [(a.name, tuple(a.components['gear']['traits'].items())) for a in gear])
        for a in gear:
            self.assertEqual((a.owner, a.base_item), ("player", self.knife))
            self.assertEqual(a.components["gear"]["origin"], "body")
            self.assertEqual(a.provenance[-1]["from"], person.uid)
        raw = sim.state.to_dict()
        self.assertEqual(validate_sim_state(raw), [])
        self.assertEqual(LivingWorldState.from_dict(raw).artifacts, sim.state.artifacts)

    def test_storage_mixed_stack_uses_only_transferred_pieces_and_preserves_the_receipt(self):
        sim = self.sim
        p = sim.player_pos
        chest = ContainerState('cache', p.x, p.y, p.z, 'player', 100000, 100000,
                               {self.knife: 2}, source_id='core:wood_chest')
        sim.state.containers[pos_key(p.x, p.y, p.z)] = chest
        piece = sim.artifacts.create(self.knife, 'smith', 0, owner='container:cache',
                                     origin='craft', quality_hint=99, material_override='core:steel')
        self.inv.add(self.knife, 1)
        sim.artifacts.create(self.knife, 'smith', 0, origin='craft', material_override='core:copper')
        deliveries = []
        sim._gathered_callback = lambda cmd, rows: deliveries.append(rows)
        from worldseed.ui.gear_compare import loot
        from worldseed.ui.gear_text import RARITY
        from worldseed.ui.item_inspection import color
        sim.state.player_readied_weapon = self.knife
        before = deepcopy(sim.state.to_dict())
        card = loot(sim,"container:cache",self.knife,2)
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual((card["title"],card["finish"]),(piece.name,piece.material))
        self.assertEqual(color(card),RARITY[piece.components["gear"]["rarity"]])
        self.assertNotEqual(card["equipped"][0][1],piece.name)
        sim.state.player_readied_weapon = ""
        for count in (3, 2, 1):  # Too many, exact stock, then empty.
            sim.execute(TakeFromContainerCommand(1, self.knife, count, chest.uid))
        self.assertEqual(self.inv.count(self.knife), 3)
        sim.execute(StoreCommand(1, self.knife, 1, chest.uid))
        (marked, plain), = deliveries
        self.assertEqual((marked.amount, plain.amount, plain.mark), (1, 1, None))
        original = (piece.name, piece.material, piece.components['gear']['rarity'],
                    tuple(piece.components['gear']['traits'].items()))
        piece.name = 'Later name'
        piece.components['gear']['traits'].clear()
        mark = marked.mark
        self.assertEqual((mark.name, mark.material, mark.rarity, mark.traits), original)

    def test_live_plunder_does_not_generate_an_item(self):
        person = self.knock_out("person")
        knife, _ = aftermath.belongings(self.sim, person)
        self.sim.execute(TacticalCommand(1, person.uid, "plunder", exchange_id=knife.token))
        self.assertEqual(self.inv.count(self.knife), 1)
        self.assertFalse(self.sim.artifacts.best_owned(self.knife))

    def test_waiting_or_collecting_something_else_cannot_change_a_drop(self):
        outcomes = []
        for delayed in (False, True):
            if delayed:
                self.setUp()
            sim = self.sim
            person = self.knock_out("person")
            sim.execute(TacticalCommand(1, person.uid, "finish"))
            if delayed:
                sim.artifacts.create("core:iron_pick", "smith", sim.clock.minute)
                sim.clock.minute += 37
            knife, _ = aftermath.belongings(sim, person)
            sim.execute(TacticalCommand(1, person.uid, "loot_body", exchange_id=knife.token))
            item, = sim.artifacts.trade_candidates(self.knife, "player")
            outcomes.append((item.quality, item.name, item.material, item.components["gear"]))
        self.assertEqual(*outcomes)

    def test_existing_personal_gear_is_kept_with_wear_and_history(self):
        sim = self.sim
        person = self.knock_out("person")
        gear = sim.artifacts.create(self.knife, "maker", 0, owner=person.uid)
        gear.name = "Grandmother's Knife"
        gear.condition = 72
        sim.execute(TacticalCommand(1, person.uid, "finish"))
        knife, _ = aftermath.belongings(sim, person)
        sim.execute(TacticalCommand(1, person.uid, "loot_body", exchange_id=knife.token))
        self.assertEqual(sim.artifacts.trade_candidates(self.knife, "player"), [gear])
        self.assertEqual((gear.name, gear.condition, gear.creator), ("Grandmother's Knife", 72, "maker"))
        self.assertEqual(gear.components["gear"]["origin"], "body")
        self.assertTrue(any("Grandmother's Knife" in event.message for event in sim.log))


class ChestEquipmentTests(TestCase):
    setUpClass = classmethod(test_frontier_company.DistrictTests.setUpClass.__func__)
    setUp = test_frontier_company.DistrictTests.setUp

    def test_issuing_gear_does_not_roll_titles_or_strip_company_colours(self):
        sim = self.sim
        chief = self.d["chief"]
        for iid in ("core:ruby_sword", "core:rook_mail"):
            instance, = sim.artifacts.trade_candidates(iid, chief)
            self.assertEqual(instance.name, sim.registry.items[iid].name)
            self.assertNotIn("gear", instance.components)
            if iid == "core:rook_mail":
                self.assertEqual(instance.components["body"]["livery"], self.d["faction"])

    def test_chest_and_pack_transfers_keep_the_same_roll(self):
        sim = self.sim
        self.d["member"] = True
        self.d["rank"] = 1
        site = self.d["sites"]["loot_tent"]
        plan = sim.interiors.prepare_workplace(site)
        chest = next(f for f in plan.furniture if f.uid.startswith("frontier:"))
        iid = "core:hollow_crown"
        cmd = FrontierCommand(1, chest.uid, "take:" + iid)
        sim.execute(cmd)
        self.assertEqual(self.d["loot"][iid], 1)
        self.assertFalse(sim.artifacts.trade_candidates(iid, site))
        spot = sim.interiors.fixture_target(plan, chest)
        sim.interiors._put_actor("player", InteriorActor(plan.uid, *spot))
        self.assertIn(cmd.action, dict(frontier_actions.fixture_options(sim, plan, chest)))
        self.assertFalse(sim.artifacts.trade_candidates(iid, site))
        from worldseed.ui.gear_compare import loot
        snapshot = deepcopy(sim.state.to_dict())
        card = loot(sim,site,iid,1,"chest")
        self.assertEqual(snapshot,sim.state.to_dict())
        result = sim.execute(cmd)
        reply = result.chat_reply
        self.assertNotIn(iid, self.d["loot"])
        gear, = sim.artifacts.trade_candidates(iid, "player")
        self.assertEqual((card["title"],card["quality"],card["rarity"]),
                         (gear.name,gear.quality,gear.components["gear"]["rarity"]))
        self.assertIn(gear.name, reply)
        item, = result.events
        self.assertEqual(item.mark.name, gear.name)
        self.assertEqual(dict(item.mark.traits), gear.components['gear']['traits'])
        self.assertEqual(gear.components["gear"]["origin"], "chest")
        self.assertEqual(gear.provenance[-1]["from"], site)
        original = deepcopy(gear.components)
        box = ContainerState("store", 0, 0, 0, "player", 100000, 100000)
        self.assertTrue(sim.building.store(box, self.inv, iid)[0])
        self.assertTrue(sim.building.take(box, self.inv, iid)[0])
        sim.execute(cmd)
        self.assertEqual(sim.artifacts.trade_candidates(iid, "player"), [gear])
        self.assertEqual(gear.components, original)
        self.assertEqual(self.inv.count(iid), 1)
        # A raider can bring the same weapon back to this chest.
        self.assertTrue(self.inv.remove(iid, 1))
        self.d["loot"][iid] = 1
        sim.artifacts.transfer_uid(gear.uid, site, sim.clock.minute, "Road raid")
        sim.execute(cmd)
        self.assertEqual(sim.artifacts.trade_candidates(iid, "player"), [gear])
        self.assertEqual(gear.components, original)
        self.assertEqual(self.inv.count(iid), 1)
        self.assertEqual(validate_sim_state(sim.state.to_dict()), [])

    def test_purchase_and_plain_storage_never_generate_a_roll(self):
        sim = self.sim
        iid = "core:rook_mail"
        frontier_actions.move_item(sim, self.d, iid, "loot_tent")
        self.assertEqual(self.inv.count(iid), 1)
        box = ContainerState("store", 0, 0, 0, "player", 100000, 100000)
        self.assertTrue(sim.building.store(box, self.inv, iid)[0])
        self.assertTrue(sim.building.take(box, self.inv, iid)[0])
        self.assertFalse(sim.artifacts.trade_candidates(iid, "player"))
