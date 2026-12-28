from __future__ import annotations

# Navigation definitions live outside app.py so adding a simulation system does
# not require editing input-loop control flow and visual layout in the same place.

WORLD_CONSOLE_ROOT = [
    ('alerts', '[!] Alerts & current problems'),
    ('character', '[@] Character & survival'),
    ('local', '[.] Local world & construction'),
    ('world', '[W] Map, places & lore journal'),
    ('society', '[$] Society, economy & politics'),
    ('knowledge', '[*] Knowledge, religion & magic'),
    ('records', '[#] Records, chronicle & world ledger'),
    ('system', '[~] Options & help'),
]

CONSOLE_CHARACTER = [
    ('character_sheet', 'Body, equipment & wounds'),
    ('health', 'Health, nutrition, disease & immunity'),
    ('inventory', 'Inventory & physical items'),
]

CONSOLE_LOCAL = [
    ('inspect', 'Current tile / room / environment'),
    ('look', 'Interactive look cursor'),
    ('room', 'Room / shelter analysis'),
]

CONSOLE_WORLD = [
    ('journal', 'Lore journal, quests & notes'),
    ('region', 'Map & known places'),
    ('settlements', 'Settlement browser'),
    ('ecology', 'Wildlife'),
]

CONSOLE_SOCIETY = [
    ('economy', 'Economy, labor & trade'),
    ('people', 'People, families & institutions'),
    ('factions', 'Factions, culture & politics'),
]

CONSOLE_KNOWLEDGE = [
    ('knowledge', 'Knowledge, books & languages'),
    ('magic', 'Magic, rituals & contamination'),
]

CONSOLE_RECORDS = [
    ('history', 'World chronicle & legends'),
    ('ledger', 'World ledger / individual records'),
]

CONSOLE_SYSTEM = [
    ('settings', 'Game & interface options'),
    ('help', 'Controls'),
]

ACTION_ROOT = [
    ('interact', '[E] Interact with this location'),
    ('survival', '[+] Survival & body'),
    ('work', '[#] Craft, build & farm'),
    ('combat', '[X] Combat'),
    ('world', '[W] Travel, trade & knowledge'),
    ('wait', '[.] Wait 10 minutes'),
]

ACTION_INTERACT = [
    ('g', 'Harvest / mine here or an adjacent resource'),
    ('talk', 'Talk to someone nearby'),
    ('stealth', 'Stealth / stalking stance — normal, stalk, crouch + sight cones'),
    ('p', 'Pick up items'),
    ('l', 'Look / examine'),
    ('i', 'Inventory / nearby storage'),
    ('quests', 'Town board & quests'),
]

ACTION_SURVIVAL = [
    ('e', 'Eat / prepared meals'),
    ('drink', 'Drink water'),
    ('fish', 'Fish nearby water — hand, spear, rod, or net'),
    ('rest', 'Rest / sleep'),
    ('f', 'Equipment, nutrition & treatment'),
]

ACTION_WORK = [
    ('c', 'Craft / salvage / component design'),
    ('collect_water', 'Collect clean water — vessel, well or boiling pot'),
    ('cook', 'Cook a meal'),
    ('process', 'Carry or process a carcass'),
    ('preserve', 'Dry, tan & preserve'),
    ('b', 'Build'),
    ('u', 'Dismantle / unbuild'),
    ('shaft', 'Excavate vertical shaft (pick + 2 wood)'),
    ('farm', 'Farming & crop care'),
]

ACTION_COMBAT = [
    ('x', 'Melee attack — choose quick, standard, power, or thrust'),
    ('hunt', 'Aim / fire readied ranged or thrown weapon'),
    ('dodge', 'Dodge — active full-body evasion for one exchange'),
    ('parry', 'Parry — intercept melee with the readied weapon'),
    ('guard', 'Shield guard — maximize interception coverage'),
    ('brace', 'Shield brace — trade coverage for impact stability'),
    ('bash', 'Shield bash — strike, stagger, and create physical space'),
    ('disengage', 'Disengage — retreat one tile without giving a free closing attack'),
    ('f', 'Ready / lower weapons & review wounds'),
    ('arena', 'Combat test arena / developer practice lab'),
]

ACTION_WORLD = [
    ('o', 'Trade at nearby market'),
    ('z', 'Read a carried book'),
    ('k', 'Magic / ritual'),
    ('down', 'Descend'),
    ('up', 'Ascend'),
]
