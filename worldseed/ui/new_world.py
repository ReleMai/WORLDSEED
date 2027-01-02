"""Editable setup draft. Nothing here creates a world or touches a save."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
import secrets

from worldseed.systems.appearance import APPEARANCE_CHOICES, STARTING_CLOTHES, starting_appearance
from worldseed.systems import night_start, workshop_start
from worldseed.ui import startup as rules

PRESETS = {
    'Pathfinder': (
        (7, 8, 7, 6, 8, 6),
        dict(athletics=5, survival=6, foraging=4, hunting=4, swimming=3, naturalism=2),
        ('hardy', 'keen_senses', 'woodsman', 'field_medic')),
    'Artisan': (
        (8, 6, 7, 9, 7, 5),
        dict(crafting=7, mining=5, woodcutting=5, trading=3, salvaging=4),
        ('quick_study', 'stonewise', 'haggler', 'woodsman', 'keen_senses')),
    'Guardian': (
        (9, 7, 9, 5, 6, 6),
        dict(melee=7, shield=6, athletics=5, medicine=4, survival=2),
        ('hardy', 'field_medic', 'keen_senses', 'quick_study')),
    'Blacksmith': (
        (9,6,8,8,6,5), dict(smithing=6, toolsmithing=4, mining=4, smelting=5, bladesmithing=5),
        ('hardy','stonewise','quick_study','haggler')),
    'Weaver': (
        (6,8,6,8,8,6), dict(weaving=6, spinning=5, tailoring=5, cordmaking=4, trading=4),
        ('hardy','haggler','keen_senses','quick_study')),
    'Innkeeper': (
        (6,6,7,8,7,8), dict(cooking=6, brewing=5, baking=5, haggling=4, conversation=4),
        ('hardy','haggler','field_medic','quick_study')),
    'Angler': (
        (6,8,7,6,9,6), dict(fishing=6, angling=5, swimming=5, netting=4, fish_curing=4),
        ('hardy','keen_senses','woodsman','field_medic')),
    'Scout': (
        (6,8,6,7,9,6), dict(listening=6, stealth=5, archery=5, survival=4, athletics=4),
        ('hardy','keen_senses','woodsman','quick_study')),
    'Herbalist': (
        (5, 6, 6, 9, 8, 8),
        dict(medicine=6, naturalism=5, farming=4, foraging=5, scholarship=4),
        ('field_medic', 'quick_study', 'keen_senses', 'arcane_attuned')),
}
POOLS = {
    'attributes': (rules.ATTRIBUTE_DEFS, rules.ATTRIBUTE_POINTS, rules.ATTRIBUTE_BASE, rules.ATTRIBUTE_MAX),
    'skills': (rules.SKILL_DEFS, rules.SKILL_POINTS, 0, rules.SKILL_MAX),
    'talents': (rules.TALENT_DEFS, rules.TALENT_POINTS, 0, 1),
}
MODES = {'wilderness': 'Wilderness', 'village': 'Village', night_start.ORIGIN: night_start.LABEL,
         workshop_start.ORIGIN: 'Workshop', 'bandit': 'A Bandit’s Life',
         workshop_start.POTTER: 'Potter', 'capital': 'Capital'}
CHOICES = {'origin': tuple(MODES), 'sex': ('male', 'female'),
           'profession': tuple(t.name for t in workshop_start.TRADES),
           'preset': tuple(PRESETS), **APPEARANCE_CHOICES}
FIELDS = {'world': 40, 'seed': 64, 'player': 36}


def preset_build(name):
    values, skills, talents = PRESETS[name]
    return {'attributes': {row[0]: values[i] if i<len(values) else rules.ATTRIBUTE_BASE
                           for i,row in enumerate(rules.ATTRIBUTE_DEFS)},
            'skills': {row[0]: skills.get(row[0], 0) for row in rules.SKILL_DEFS},
            'talents': sorted(talents)}


@dataclass
class Draft:
    world: str = 'New World'
    seed: str = field(default_factory=lambda: secrets.token_hex(8))
    player: str = 'Wanderer'
    origin: str = 'wilderness'
    sex: str = 'male'
    appearance: dict = field(default_factory=dict)
    profession: str = CHOICES['profession'][0]
    preset: str = 'Pathfinder'
    build: dict = field(default_factory=lambda: preset_build('Pathfinder'))

    def __post_init__(self):
        self.appearance = starting_appearance(self.origin, choices=self.appearance)

    @property
    def trade(self):
        return workshop_start.trade_for(self.seed.encode(), self.profession)

    def choice(self, key):
        return self.appearance[key] if key in self.appearance else getattr(self, key)

    def cycle(self, key, direction, exact=None):
        values = CHOICES[key]
        current = self.choice(key)
        index = values.index(current) if current in values else (-1 if direction > 0 else 0)
        value = exact if exact in values else values[(index + direction) % len(values)]
        if key in self.appearance:
            self.appearance[key] = value
        else:
            setattr(self, key, value)
        if key == 'preset':
            self.build = preset_build(value)
        if key == 'origin':
            # Preserve a hand-picked dye while swapping the cut of the outfit.
            previous = STARTING_CLOTHES.get(current, ('', 'linen'))[1]
            if self.appearance['tunic'] == previous:
                self.appearance['tunic'] = STARTING_CLOTHES.get(value, ('', 'linen'))[1]
            self.appearance = starting_appearance(value, choices=self.appearance)

    def left(self, pool):
        definitions, budget, minimum, _ = POOLS[pool]
        values = self.build[pool]
        if pool == 'talents':
            return budget - sum(cost for key, _, cost, _ in definitions if key in values)
        return budget - sum(value - minimum for value in values.values())

    def adjust(self, pool, key, direction):
        definitions, _, minimum, maximum = POOLS[pool]
        values = self.build[pool]
        if pool == 'talents':
            cost = next(row[2] for row in definitions if row[0] == key)
            if key in values:
                values.remove(key)
            elif self.left(pool) >= cost:
                values.append(key)
            else:
                return 'Remove a talent first to free points.'
        elif direction < 0 and values[key] > minimum:
            values[key] -= 1
        elif direction > 0 and values[key] < maximum and self.left(pool):
            values[key] += 1
        elif direction > 0 and not self.left(pool):
            return 'Lower another value first to free a point.'
        else:
            return 'At the limit for this value.'
        self.preset = 'Custom'
        return ''

    def summary(self, pool):
        values = self.build[pool]
        return ', '.join(row[1] if pool == 'talents' else f'{row[1]} {values[row[0]]}'
                         for row in POOLS[pool][0]
                         if (row[0] in values if pool == 'talents' else values[row[0]])) or 'None'

    def selection(self):
        # A repeated world name must never turn creation into an overwrite.
        stem = rules.safe_name(self.world)
        path = rules.DEFAULT_SAVE_DIR / f'{stem}.db'
        reserved = getattr(os.path, 'isreserved', None)
        if reserved(path) if reserved else path.is_reserved():
            stem = 'World_' + stem
            path = rules.DEFAULT_SAVE_DIR / f'{stem}.db'
        while path.exists():
            path = rules.DEFAULT_SAVE_DIR / f'{stem}_{secrets.token_hex(3)}.db'
        return rules.StartSelection(path, True, self.world, self.seed.encode().hex(), self.player,
                                    self.origin, self.build, self.sex, player_appearance=dict(self.appearance),
                                    profession=self.profession if self.origin == workshop_start.ORIGIN else None)
