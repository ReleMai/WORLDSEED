"""One-time endowment of a working household on a prepared town street."""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.sim.commands import EquipCommand

from . import smith_shop
from .appearance import starting_gear
from .civic_leagues import LEAGUES
from .knowledge import OCCUPATION_KNOWLEDGE
from .state import CasingIntelState
from .workshops import STATION_PIECE_ALIASES

ORIGIN = "workshop"
POTTER = "potter"
COPPER = 30
BASICS = ("stone_flake", "plant_cordage", "reclaim_plant_fiber", "crude_knife",
          "wicker_basket", "bandage", "splint", "craft_split_sound_wood")
GEAR = starting_gear(ORIGIN)

# Carry one ready charge and store spare metal and fuel in the household chest.
SMITH_RESERVES = {
    "core:iron_ore": 4, "core:copper_ore": 6, "core:tin_ore": 3, "core:coal": 8,
    "core:steel_billet": 2, "core:iron_bloom": 2, "core:wood": 7, "core:hide": 3,
    "core:root_lifting_spade": 1, "core:stone": 3, "core:clay_lump": 2,
    "core:leather": 3, "core:tool_handles": 2, "core:iron_pick": 1, "core:fiber": 3,
}


class NoFrontage(RuntimeError):
    """A prepared town had no safe place for a private shop."""


@dataclass(frozen=True, slots=True)
class Trade:
    name: str
    occupation: str
    skill: str
    fixture: str
    kit: tuple[tuple[str, int], ...]
    lessons: tuple[str, ...]

    @property
    def piece(self):
        return "core:" + self.fixture + "_piece"

    @property
    def station(self):
        return STATION_PIECE_ALIASES[self.piece]

    @property
    def first_recipe(self):
        return "core:" + self.lessons[0]


# The first lesson always has enough material for one job at this station.
# Use a sawbench without a built-in tool chest, leaving one actual store.
TRADES = (
    Trade("Carpenter", "carpenter", "woodcutting", "sawbench",
          (("stone_axe", 1), ("woodworking_mallet", 1), ("wood", 3), ("plant_cordage", 2)),
          ("wood_storage_box", "wood_round_shield", "craft_hardwood_blank", "craft_fitted_grip",
           "craft_wood_plane", "craft_carpenter_brace", "craft_laminated_bow_limbs")),
    Trade("Fisherman", "fisher", "fishing", "smoke_rack",
          (("reed_rod", 1), ("fiber_line", 2), ("carved_bone_hook", 1), ("largemouth_bass", 1)),
          ("smoke_bass", "reed_rod", "twist_mixed_cord_line", "fishing_net", "craft_split_fish_fillets",
           "craft_rack_dried_fish", "craft_twisted_reed_line", "craft_jointed_fishing_rod")),
    Trade("Blacksmith", "smith", "mining", "hooded_forge",
          (("smith_tongs", 1), ("smith_hammer", 1), ("armor_hammer", 1), ("wood", 1),
           ("iron_ore", 2), ("coal", 6), ("fiber", 1), ("hide", 1), ("plant_cordage", 2),
           ("tool_handles", 2), ("leather_scraps", 2)),
          ("iron_bloom", "copper_ingot", "lockpick", "iron_helmet", "craft_forge_fasteners",
           "craft_rivet_set", "craft_claw_hammer", "craft_iron_chisel", "iron_pick", "iron_sword",
           "steel_sword", "steel_helmet", "steel_pick", "craft_copper_sheet", "craft_shear_iron_offcuts",
           "craft_draw_copper_wire", "iron_heater_shield", "greatsword", "sledgehammer", "greataxe",
           "craft_smith_hammer", "craft_armor_hammer", "craft_smith_tongs")),
    Trade("Alchemist", "healer", "medicine", "herbalist_table",
          (("ceramic_pestle", 1), ("medicinal_herb", 3), ("berries", 1), ("yarrow", 1)),
          ("apothecary_tonic", "craft_bitter_herbal_extract", "craft_silverleaf_powder",
           "craft_marsh_resin_balm", "craft_filtered_herb_concentrate",
           "craft_orchid_lotus_essence", "craft_compound_botanical_tonic")),
    Trade("Farmer", "farmer", "farming", "millstone",
          (("crude_hoe", 1), ("harvest_sickle", 1), ("wheat_seed", 4), ("wheat", 3)),
          ("mill_flour", "save_seed_wild_grain", "save_seed_wild_carrot", "save_seed_wild_onion",
           "craft_compost_blend", "craft_wholegrain_flour", "craft_barley_meal", "craft_root_flour")),
)


# The independent village start doesn't participate in the guild profession roll.
POTTER_TRADE = Trade("Potter", "potter", "pottery", "pottery_wheel",
                     (("clay_lump", 6),), ("throw_clay_pot",))


def trade_for(seed: bytes, profession: str | None = None) -> Trade:
    """Only older, non-interactive launchers delegate this choice to the seed."""
    if profession is not None:
        for trade in TRADES:
            if profession == trade.name:
                return trade
        raise ValueError(f"Unknown workshop profession: {profession!r}")
    return TRADES[hash_u64(seed, "workshop.trade.v1") % len(TRADES)]


def town_kind(seed: bytes) -> str:
    return ("village", "hamlet", "capital")[hash_u64(seed, "workshop.town.v1") % 3]


def _train(sim, trade):
    inv = sim.entities.get(sim.player_id, Inventory)
    for item in GEAR.values():
        inv.add(item, 1)
    for name, count in (*trade.kit, ("stone_knife", 1), ("copper_coin", COPPER),
                        ("bread", 2), ("clean_water", 2)):
        inv.add("core:" + name, count)
    sim.crafting.sync_discoveries(inv)
    for item in GEAR.values():
        sim._equip(EquipCommand(sim.player_id, item))
    training = [(trade.skill, 4), ("crafting", 3)]
    if trade.occupation == "smith":
        training.extend([("smithing", 3), ("smelting", 3), ("toolsmithing", 2),
                         ("armorsmithing", 2), ("bladesmithing", 2)])
    for skill, floor in training:
        sim.state.player_skills[skill] = max(floor, sim.state.player_skills.get(skill, 0))
    for fact in OCCUPATION_KNOWLEDGE.get(trade.occupation, ()):
        sim.crafting.learn(fact)
    for name in (*BASICS, *trade.lessons):
        recipe = sim.registry.recipes["core:" + name]
        if recipe.knowledge:
            sim.crafting.learn(recipe.knowledge)
        sim.crafting.record_recipe(recipe.id)


def _register_town(state, town):
    # An open lot can sit just beyond the town's normal discovery radius.
    state.discovered_settlements = sorted(set(state.discovered_settlements) | {town.uid})
    state.visited_settlements = sorted(set(state.visited_settlements) | {town.uid})
    if town.faction_id in state.factions:
        state.discovered_factions = sorted(set(state.discovered_factions) | {town.faction_id})


def _introduce(sim, town, trade):
    """Guilds consist of working residents. Standing follows their real trust."""
    state = sim.state
    _register_town(state, town)
    if town.faction_id in state.factions:
        state.player_faction_reputation[town.faction_id] = 12
    local = [n for n in state.npcs.values() if n.alive and n.settlement_id == town.uid]
    local.sort(key=lambda n: (hash_u64(sim.seed, "workshop.neighbours.v1", town.uid, n.uid), n.uid))
    # Meet at least three quarters of named residents, with a contact in
    # every represented guild, even in small hamlets.
    contacts = {n.uid for n in local[:(3 * len(local) + 3) // 4]}
    trades = set()
    for _, members in LEAGUES.values():
        trades.update(members)
        delegate = next((n for n in local if n.occupation in members and n.age >= 16), None)
        if delegate:
            contacts.add(delegate.uid)
    for n in local:
        if n.uid not in contacts:
            continue
        trust = 22 if n.occupation == trade.occupation else 16 if n.occupation in trades else 11
        n.relationships["player"] = dict(affection=5, trust=trust, fear=0, respect=trust, familiarity=34)
    state.discovered_npcs = sorted(set(state.discovered_npcs) | contacts)
    state.introduced_npcs = sorted(set(state.introduced_npcs) | contacts)
    return len(contacts)


def begin(sim, profession=None):
    """Place a new Workshop or Potter household before the first play frame."""
    from .workshop_home import settle
    if sim.state.homesteads or sim.interiors.player_presence():
        raise ValueError("A workshop household has already been settled.")
    potter = sim.state.player_origin == POTTER
    trade = POTTER_TRADE if potter else trade_for(sim.seed, profession)
    town, plan = settle(sim, trade)
    if town.culture_id:
        from .language import for_town
        code = for_town(sim.state,town) if town.culture_id in sim.state.cultures else town.culture_id
        sim.state.player_languages[code] = 100
    if potter:
        # Village clothes and the chosen character build are already equipped.
        _register_town(sim.state, town)
        inv = sim.entities.get(sim.player_id, Inventory)
        for name, quantity in trade.kit:
            inv.add("core:" + name, quantity)
        sim.crafting.sync_discoveries(inv)
        sim.crafting.record_recipe(trade.first_recipe)
        if getattr(sim.world, "settlement_plan_version", 1) >= 22:
            from .inn_staff import open_at_generation
            open_at_generation(sim, (n for n in sim.state.npcs.values()
                                     if n.alive and n.settlement_id == town.uid
                                     and n.uid not in sim.state.interior_actors))
    else:
        _train(sim, trade)
        count = _introduce(sim, town, trade)
    notes = dict(ownership="You", entry=plan.name, occupation=trade.name, work=town.name,
                 use="Private workshop", entrance=f"{plan.exterior_x}, {plan.exterior_y}",
                 residents="1", capacity="1", rent="None",
                 tool=sim.registry.items["core:" + trade.kit[0][0]].name)
    notes["station:" + trade.station] = sim.registry.settlement_pieces[trade.piece].name
    if trade.occupation == "smith":
        chest = sim.interiors.container_for_furniture(plan.furniture[-1].uid)
        # Leave room for the working kit beside the 88 kg of reserve stock.
        chest.capacity_mass_g = max(chest.capacity_mass_g, 130_000)
        chest.items.update(SMITH_RESERVES)
        for key in smith_shop.COSTS:
            notes["station:" + key.removesuffix("_piece")] = sim.registry.settlement_pieces[key].name
    if potter:
        notes["tool"] = notes["station:" + trade.station]
        notes["station:core:kiln"] = sim.registry.settlement_pieces["core:kiln_piece"].name
    sim.state.casing_intel[plan.building_id] = CasingIntelState(
        plan.building_id, town.uid, owner_uid="player", owner_known=True, entrance_known=True,
        last_observed_minute=sim.clock.minute, household_notes=notes)
    from .housing import investigate
    investigate(sim, plan.furniture[-1].uid)
    if potter:
        sim._message(f"Your home in {town.name} is ready. Shape your clay at the wheel, then fire it in the kiln.")
        return sim.player_pos
    sim._message(f"{trade.name} of {town.name} · You know {count} locals and have the guilds’ trust.")
    if trade.occupation == "smith":
        sim._message("Start at the smelter. Carry the crucible to the mold with tongs. Your chest holds extra ore and fuel.")
        return sim.player_pos
    recipe = sim.registry.recipes[trade.first_recipe]
    sim._message(f"Your first job is ready. Open Crafting and choose {recipe.name}.")
    return sim.player_pos
