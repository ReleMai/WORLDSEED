"""Charters for new road companies. The plan chooses once at founding."""
from typing import NamedTuple


class Charter(NamedTuple):
    names: tuple[str, ...]
    foot: tuple[str, str]
    scout: tuple[str, str]
    request: str
    title: str
    terms: str
    payment: int
    greeting: str
    quantity: int = 1


REGIONAL = {
    "dune_court": Charter(
        ("Salt Jackals", "Empty Casks", "White Scorpions"),
        ("thorn_pike", "spears"), ("brigand_bow", "marksmanship"),
        "core:water_run", "The fourth flask",
        "Three riders are heading out. The fourth flask is for whoever has to walk back. "
        "Bring four Water Flasks together, all yours to sell.", 24,
        "Hear that rattle? Empty flasks. I’ll pay for four full ones.", 4),
    "pine_march": Charter(
        ("Pitch Knives", "Fir Ravens", "Split Antlers"),
        ("red_hatchet", "axes"), ("barbed_hunting_spear", "spears"),
        "core:winter_patch", "A bed off the snow",
        "There’s a hole in my bedroll big enough to put a boot through. Skin game for a fresh hide, "
        "a ringtail pelt or a spotted lynx pelt. No stolen skins.", 26,
        "I woke up with frost in my boots. Do you hunt? I could use a skin."),
    "reed_coast": Charter(
        ("Eel Hooks", "Broken Oars", "Grey Terns"),
        ("barbed_fishing_trident", "spears"), ("hook_blade", "swords"),
        "core:tide_catch", "What’s running today?",
        "I need to know what’s biting. Go fishing after we shake on it. Bring back one whole raw fish "
        "of a kind you catch. No stolen fish.", 44,
        "I’ve had my fill of salt fish. I’ll pay for a fresh catch."),
}


def charter(district):
    return REGIONAL.get(district.get("tradition"))


def cargo(sim, district, company):
    """Fish need a successful catch since acceptance. Inventory is checked separately."""
    if company.request == "core:water_run":
        return ("core:clean_water",)
    if company.request == "core:winter_patch":
        return ("core:fresh_hide", "core:ringtail_pelt", "core:lynx_pelt")
    if "catch_after" not in district:
        return ()
    # A fishing attempt records the start minute and then advances the clock.
    # A cast immediately after accepting can share the minute of the handshake.
    since = district["catch_after"]
    return tuple(dict.fromkeys(row["item_id"] for row in reversed(sim.state.player_fishing_log)
                               if since <= row.get("minute", -1) <= sim.clock.minute
                               and row.get("item_id") in sim.registry.items
                               and "raw_fish" in sim.registry.items[row["item_id"]].tags))
