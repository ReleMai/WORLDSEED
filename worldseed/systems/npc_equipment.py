"""Bounded personal equipment backed by the existing carried-goods authority."""
from __future__ import annotations

from collections import Counter

from .gear_slots import PAIRS, SLOTS, fits
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem


EQUIPMENT_SLOTS = frozenset((*SLOTS, *PAIRS, "sidearm"))

# These occupations carry a non-combat implement in their working hand.
CIVIL_TOOLS = frozenset({"farmer","potter","weaver","herder","healer","merchant",
                         "priest","scholar","brewer","miller","baker"})

# Selections are ordered, with compatible substitutes for supply shortages.
JOB_TOOLS = {
    "sailor": ("core:stone_knife", "core:crude_knife"),
    "dock_porter": ("core:stone_hammer", "core:stone_knife"),
    "miner": ("core:iron_pick", "core:stone_pick"),
    "lumberjack": ("core:stone_axe",),
    "coal_man": ("core:root_lifting_spade",),
    "farmer": ("core:crude_hoe", "core:digging_stick"),
    "smith": ("core:stone_hammer",),
    "carpenter": ("core:stone_axe", "core:stone_hammer"),
    "mason": ("core:stone_hammer",),
    "potter": ("core:digging_stick",),
    "cook": ("core:stone_knife", "core:crude_knife"),
    "butcher": ("core:stone_knife", "core:crude_knife"),
    "tanner": ("core:stone_knife", "core:stone_flake"),
    "weaver": ("core:bone_needle", "core:bone_awl"),
    "hunter": ("core:fishing_spear", "core:stone_knife"),
    "fisher": ("core:fishing_spear", "core:reed_rod"),
    "guard": ("core:iron_sword", "core:stone_axe"),
    "herder": ("core:bone_hand_shears", "core:horn_shod_staff"),
    "healer": ("core:ceramic_pestle", "core:bone_needle"),
    "merchant": ("core:parchment",),
    "scholar": ("core:bookbinders_needle", "core:bone_needle"),
    "priest": ("core:book",),
    "brewer": ("core:ceramic_pestle",),
    "miller": ("core:grooved_mill_pestle",),
    "baker": ("core:grooved_mill_pestle", "core:stone_knife"),
}


def personal_layers(npc):
    """One physical garment per key. Two shoes require two inventory units."""
    role = npc.occupation
    field = role in {"guard", "miner", "lumberjack", "hunter", "scout", "raider", "warden"}
    wealthy = npc.wealth >= 40 or role in {"general", "chieftain", "mayor", "treasurer", "fence"}
    boot = "core:walking_boot" if field or wealthy else "core:hide_shoe"
    kit = {"shirt": "core:linen_shirt", "left_foot": boot, "right_foot": boot,
           "legs": "core:leather_leggings" if field else "core:canvas_trousers"}
    if npc.age >= 16:
        if wealthy:
            kit["abdomen"] = "core:leather_sash"
            kit["necklace"] = "core:bead_necklace"
        if role in {"merchant", "farmer", "porter", "scholar", "fence", "quartermaster"}:
            kit["head"] = "core:felt_cap"
        elif role in {"scout", "raider", "fisher"}:
            kit["neck"] = "core:woven_scarf"
    return kit


def road_gear(role):
    """The road proxy and its promoted combatant wear exactly the same kit."""
    kit = {"shirt":"core:linen_shirt", "legs":"core:canvas_trousers",
           "left_foot":"core:walking_boot", "right_foot":"core:walking_boot"}
    if role == "guard":
        kit.update(head="core:iron_helmet", body="core:iron_lamellar_vest",
                   hand="core:iron_sword", offhand="core:wood_round_shield",
                   legs="core:reinforced_gaiters")
    elif role in ("merchant", "leader"):
        kit.update(head="core:felt_cap", body="core:sailcloth_travel_coat",
                   hand="core:alder_cane", abdomen="core:leather_sash",
                   legs="core:leather_leggings")
    else:
        kit.update(hand="core:horn_shod_staff", neck="core:woven_scarf")
    return kit


def outfit(npc):
    job = npc.occupation
    field = job in {"lumberjack", "herder", "farmer", "hunter", "fisher"}
    if field:
        coat, legs = "pasture_winter_coat", "reinforced_gaiters"
    elif job == "merchant":
        coat, legs = ("alder_robe" if npc.wealth >= 80 else "counting_vest"), "layered_winter_trousers"
    elif job in {"scholar", "priest", "healer", "weaver"}:
        coat, legs = "sailcloth_travel_coat", "layered_winter_trousers"
    elif job in {"guard", "miner", "smith", "carpenter", "tanner", "mason"}:
        coat, legs = "leather_vest", "leather_leggings"
    else:
        coat, legs = "quilted_jerkin", "layered_winter_trousers"
    result = {slot:(iid,) for slot,iid in personal_layers(npc).items()}
    if npc.age >= 16 and (npc.wealth >= 15 or field or job in {"guard", "miner", "smith", "merchant"}):
        result["body"] = ("core:"+coat, "core:leather_vest")
        result["legs"] = ("core:"+legs, "core:leather_leggings", "core:canvas_trousers")
    if npc.age >= 16:
        weapon = "core:iron_sword" if npc.wealth >= 50 else "core:stone_knife" if npc.wealth >= 20 else "core:crude_knife"
        result["hand"] = JOB_TOOLS.get(job, (weapon,))
        if job in CIVIL_TOOLS:
            knife = "core:gilt_stiletto" if npc.wealth >= 50 else "core:stone_knife" if npc.wealth >= 20 else "core:crude_knife"
            result["sidearm"] = (knife,)
        if job == "guard":
            result["head"] = ("core:leather_hood",)
            result["offhand"] = ("core:wood_round_shield", "core:wicker_shield")
        elif job == "miner":
            result["head"] = ("core:padded_mining_cap",)
        elif job in {"smith", "coal_man", "carpenter", "mason"}:
            result["hands"] = ("core:riveted_work_gloves",)
        elif job in {"hunter", "lumberjack"}:
            result["head"] = ("core:bark_lined_forester_hood",)
    return result


def starting_equipment_stock(npcs, registry) -> dict[str, int]:
    """Initial town capital only, before any named-worker issuance.

    This is called only while creating a settlement, never while loading or
    activating existing saved people. No RNG stream or geography changes.
    """
    stock: Counter[str] = Counter()
    for npc in npcs:
        stock.update(options[0] for options in outfit(npc).values())
        if npc.occupation == "farmer":
            stock["core:waterskin"] += 1
        if npc.occupation == "smith":
            # A town-owned shovel for yard shifts, separate from personal kits.
            stock["core:root_lifting_spade"] += 1
    return {iid: qty for iid, qty in sorted(stock.items()) if iid in registry.items}


class NPCEquipmentSystem:
    """Issue existing supply once and keep gear as inventory references.

    An unsuccessful attempt leaves no marker, allowing future supply to serve
    a worker. The equipment map and cumulative issuance audit are bounded per
    named NPC; there is no second wallet, roster or private stock ledger.
    """

    def __init__(self, state, registry):
        self.state = state
        self.registry = registry
        self.goods = SettlementPhysicalGoodsSystem(state, registry)

    def _valid(self, slot: str, item_id: str) -> bool:
        item = self.registry.items.get(item_id)
        if item is None or slot not in EQUIPMENT_SLOTS:
            return False
        if slot == "hand":
            return item_id in {"core:book", "core:parchment"} or bool({"tool", "weapon"}.intersection(item.tags))
        if slot == "sidearm":
            return item.weapon_damage > 0 and not item.two_handed
        return item.equip_slot == slot or slot in fits(item)

    def reconcile(self, npc) -> None:
        used: Counter[str] = Counter()
        kept = {}
        for slot, iid in sorted(npc.equipment.items()):
            if self._valid(slot, iid) and int(npc.inventory.get(iid, 0)) > used[iid]:
                kept[slot] = iid
                used[iid] += 1
        npc.equipment = kept

    def _containers(self, npc, town, by_property=None):
        # Personal property and assigned employer stores only. Shared municipal
        # storage is available through town stock, not by raiding another home.
        sources = (self.state.containers.values() if by_property is None else
                   (c for key in {npc.home_id, npc.workplace_id} for c in by_property.get(key, ())))
        return sorted(
            (c for c in sources
             if c.settlement_id == town.uid and c.kind == "property"
             and ((c.property_id == npc.home_id and c.owner == npc.uid)
                  or (npc.workplace_id and c.property_id == npc.workplace_id))),
            key=lambda c: (c.property_id != npc.workplace_id, c.uid),
        )

    def provision(self, npc, town, minute: int, containers=()) -> int:
        self.reconcile(npc)
        if not npc.alive or npc.uid in self.state.combat_recovery:
            return 0
        desired = outfit(npc)
        equipped = 0
        for slot, candidates in desired.items():
            if slot in npc.equipment:
                continue
            reserved = Counter(npc.equipment.values())
            carried = next((iid for iid in candidates
                            if self._valid(slot, iid)
                            and int(npc.inventory.get(iid, 0)) > reserved[iid]), None)
            if carried is None:
                for iid in candidates:
                    if not self._valid(slot, iid):
                        continue
                    # A prayer book is part of the personal kit. Never remove a
                    # catalogued manual from a shelf as a generic hand prop.
                    source = next((c for c in containers if iid != "core:book"
                                   and int(c.items.get(iid, 0)) > 0), None)
                    moved = self.goods.issue_equipment(npc, town, iid, minute, container=source)
                    if moved:
                        carried = iid
                        break
            if carried is not None:
                npc.equipment[slot] = carried
                equipped += 1
        if npc.occupation == "farmer" and not npc.inventory.get("core:waterskin"):
            # Reusable cargo, not an armor slot. Debit existing public supply.
            equipped += self.goods.issue_equipment(npc, town, "core:waterskin", minute)
        return equipped

    def settle_kit(self, npc, town):
        """Materialize missing founder capital once, including legacy promotions.

        Always issue existing supplies first. A previously supplied slot is
        never endowed again if that item was lost or taken from its wearer.
        """
        stage = 2 if npc.age >= 16 else 1
        if not npc.alive or npc.uid in self.state.combat_recovery or npc.outfitted >= stage:
            return 0
        issued = 0
        audit = self.state.physical_goods_transfers.get(f"npc-equipment:{npc.uid}")
        for slot, options in outfit(npc).items():
            if slot in npc.equipment or (npc.outfitted and slot in {"body", "legs"}):
                continue
            # The second shoe is a separate issuance, even in a promotion
            # where a first shoe was already withdrawn from town supplies.
            if audit and any(audit.items.get(iid, 0) > list(npc.equipment.values()).count(iid)
                             for iid in options):
                continue
            iid = options[0]
            if not self._valid(slot, iid) or self.goods.carry_fit(npc, iid) < 1:
                continue
            town.stocks[iid] = town.stocks.get(iid, 0) + 1
            if self.goods.issue_equipment(npc, town, iid, self.state.clock_minute):
                npc.equipment[slot] = iid
                issued += 1
        if (npc.occupation == "farmer" and not npc.inventory.get("core:waterskin")
                and not (audit and audit.items.get("core:waterskin"))
                and self.goods.carry_fit(npc, "core:waterskin")):
            town.stocks["core:waterskin"] = town.stocks.get("core:waterskin", 0) + 1
            issued += self.goods.issue_equipment(npc, town, "core:waterskin", self.state.clock_minute)
        if stage==2 and npc.occupation=="guard" and town.faction_id:
            from .livery import issue_coat
            from .artifacts import ArtifactSystem
            issue_coat(self.state,self.registry,ArtifactSystem(self.state,self.registry,b"livery"),
                       npc,town.faction_id,self.state.clock_minute)
        npc.outfitted = stage
        return issued

    def provision_settlement(self, town, representatives=None, *, activation=False) -> int:
        representatives = (n for n in self.state.npcs.values() if n.settlement_id == town.uid) if representatives is None else representatives
        # Holds live stores, never their balances. A later worker sees every
        # earlier withdrawal in this pass without scanning the town again.
        stores = {}
        for container in self.state.containers.values():
            if container.settlement_id == town.uid and container.kind == "property":
                stores.setdefault(container.property_id, []).append(container)
        equipped = 0
        for npc in sorted(representatives, key=lambda n: n.uid):
            equipped += self.provision(npc, town, self.state.clock_minute, self._containers(npc, town, stores))
            if activation:
                equipped += self.settle_kit(npc, town)
        return equipped
