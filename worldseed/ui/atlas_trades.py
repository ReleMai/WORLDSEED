"""Heraldic shop signs sized for the atlas pins and place index."""
from .field_style import ART


# Each profession has a different silhouette. The enamel colours distinguish
# suppliers, workshops, public buildings and the watch at a glance.
TRADE = (24, 79, 69)
WORK = (125, 56, 35)
TOWN = (40, 67, 96)
WATCH = (86, 47, 79)
SIGNS = {
    "archive": ("book", TOWN), "armory": ("steel_tower_shield", WATCH),
    "bakery": ("rustic_bread", TRADE), "barn": ("wheat", TRADE),
    "barracks": ("steel_helmet", WATCH), "brewery": ("brown_ale", WORK),
    "butcher": ("game_ribs", TRADE), "captain_pavilion": ("hollow_crown", WATCH),
    "clinic": ("nurse_bag", TOWN), "command_post": ("field_colors", WATCH),
    "fishery": ("bluegill", TRADE), "guardhouse": ("buckler", WATCH),
    "inn": ("hop_beer", TRADE), "logging_camp": ("craft_felling_axe", WORK),
    "loot_tent": ("storage_box", WATCH), "market": ("basket", TRADE),
    "mason_yard": ("dressed_stone", WORK), "mayoral_manor": ("civic_seal", TOWN),
    "meeting_hall": ("parchment", TOWN), "mill": ("flour", WORK),
    "mine_site": ("iron_pick", WORK), "outskirt_camp": ("walking_boot", TOWN),
    "pottery": ("clay_pot", WORK), "prison": ("cell_key", WATCH),
    "raider_tent": ("greataxe", WATCH), "residence": ("key", TOWN),
    "school": ("feather", TOWN), "scout_lodge": ("short_bow", WATCH),
    "shrine": ("relic", TOWN), "smithy": ("sledgehammer", WORK),
    "stockade": ("watch_pike", WATCH), "tannery": ("fresh_hide", WORK),
    "treasury": ("copper_coin", TOWN), "watchhouse": ("watch_horn", WATCH),
    "weavery": ("woven_cloth", WORK), "workshop": ("craft_claw_hammer", WORK),
}


def sign(name):
    role = name.casefold().replace(" ", "_")
    return "sign:"+role if role in SIGNS else "building"


def enamel(pg, role, size):
    asset, colour = SIGNS[role]
    image = pg.image.load(str(ART/"sprites/items"/(asset+".png")))
    image = image.subsurface(image.get_bounding_rect(min_alpha=45))
    plate = pg.Surface((96,96),pg.SRCALPHA)
    for r, ink in ((48,(55,32,24)), (45,(238,180,92)), (42,colour)):
        pg.draw.circle(plate,ink,(48,48),r)
    badge = pg.transform.smoothscale(image,image.get_rect().fit(0,0,68,68).size)
    rect = badge.get_rect(center=(48,48))
    edge = pg.mask.from_surface(badge).to_surface(setcolor=(255,236,174),unsetcolor=(0,0,0,0))
    for dx,dy in ((-3,0),(0,-3),(3,0),(0,3)):
        plate.blit(edge,rect.move(dx,dy))
    plate.blit(badge,rect)
    return pg.transform.smoothscale(plate,(size,size))
