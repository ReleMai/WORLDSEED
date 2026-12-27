"""Simulation-owned digestion and energy. All rates use absolute game boundaries."""
from __future__ import annotations

STOMACH_ML = 1800
ABSORB_ML = 90  # Ten game minutes. Last transfer takes the entire remainder.
_LIMITS = {"protein": 160, "carbs": 400, "fat": 160,
           "vitamins": 100, "minerals": 100, "electrolytes": 100}
_PENDING = ("calories", *_LIMITS)
FULL_MESSAGE = "Too full for this serving. Let your meal digest first."


def initial():
    body = dict(stomach_ml=0, energy=1900, protein=90, carbs=250, fat=90,
                vitamins=75, minerals=75, electrolytes=75, lean_g=55000, fat_g=13000,
                effort=0, last_burn=0, last_absorbed=0)
    body.update(("digest_" + key, 0) for key in _PENDING)
    return body


def valid(body):
    if not isinstance(body, dict) or body.keys() != initial().keys():
        return False
    if any(type(value) is not int or value < 0 for value in body.values()):
        return False
    if not (35000 <= body["lean_g"] <= 80000 and 2000 <= body["fat_g"] <= 60000):
        return False
    if not (body["energy"] <= 3207 and body["stomach_ml"] <= STOMACH_ML
            and body["effort"] <= 3000 and body["last_burn"] <= 3300):
        return False
    if any(body[key] > cap for key, cap in _LIMITS.items()):
        return False
    return body["stomach_ml"] > 0 or not any(body["digest_" + key] for key in _PENDING)


def serving_ml(satiety, hydration):
    # Satiety is already divided between servings. Pack volume includes
    # packaging and does not measure how much of a cooked batch is eaten.
    return min(1200, max(45, 14 * max(0, satiety) + 5 * max(0, hydration)))


def fits(state, satiety, hydration):
    return state.player_metabolism["stomach_ml"] + serving_ml(satiety, hydration) <= STOMACH_ML


def ingest(body, satiety, hydration, calories, protein, carbs, fat, fiber, groups):
    """Pool the actual serving's nutrients without keeping one object per bite."""
    bulk = serving_ml(satiety, hydration)
    body["stomach_ml"] = min(STOMACH_ML, body["stomach_ml"] + bulk)
    # Trace nutrients are game indices inferred from authored food groups.
    values = dict(calories=calories, protein=protein, carbs=carbs, fat=fat,
                  vitamins=2 * (groups.get("vegetable", 0) + groups.get("fruit", 0)),
                  minerals=groups.get("protein", 0) + groups.get("grain", 0) + fiber,
                  electrolytes=(protein + carbs + fiber) // 4 + max(0, hydration) // 3)
    for key, value in values.items():
        body["digest_" + key] += max(0, value)


def _fuel(body, change):
    energy = body["energy"] + change
    # Integer food energy is retained across rounding and body mass changes.
    if energy > 3200:
        growth = min(60000 - body["fat_g"], (energy - 3200) // 8)
        body["fat_g"] += growth
        energy -= growth * 8
    elif energy < 0:
        if body["protein"] < 20:
            tissue = min(body["lean_g"] - 35000, -energy // 10)
            body["lean_g"] -= tissue
            energy += tissue * 2
        used = min(body["fat_g"] - 2000, (-energy + 7) // 8)
        body["fat_g"] -= used
        energy += used * 8
    body["energy"] = max(0, min(3207, energy))


def digest(body):
    body["last_absorbed"] = 0
    volume = body["stomach_ml"]
    if not volume:
        return
    moved = min(ABSORB_ML, volume)
    for key in _PENDING:
        pending = "digest_" + key
        amount = body[pending] * moved // volume
        body[pending] -= amount
        if key == "calories":
            _fuel(body, amount)
            body["last_absorbed"] += amount
        else:
            body[key] = min(_LIMITS[key], body[key] + amount)
    body["stomach_ml"] -= moved


def exert(state, kcal):
    body = getattr(state, "player_metabolism", None)
    if body:
        body["effort"] = min(3000, body["effort"] + kcal)


def spend_hour(body, vitals, minute, drift):
    """A cold body spends more energy. Sweat costs both water and salts."""
    heat = max(0, drift)
    effort = min(body["effort"], 240)
    body["effort"] -= effort
    sweat = min(4, effort // 50 + heat)
    cold_cost = 12 + (4 if body["fat"] < 15 else 0)
    burn = 72 + effort + min(60, max(0, -drift) * cold_cost)
    body["last_burn"] = burn
    _fuel(body, -burn)
    # Recovery draws on absorbed protein and energy, never the stomach pool.
    if body["lean_g"] < 55000 and body["energy"] > 2000 and body["protein"] > 60:
        rebuilt = min(5, 55000 - body["lean_g"], body["protein"] - 60)
        body["lean_g"] += rebuilt
        body["protein"] -= rebuilt
        _fuel(body, -2 * rebuilt)
    losses = dict(protein=1 + int(minute % 120 == 0), carbs=5 + effort // 12, fat=int(minute % 120 == 0),
                  vitamins=int(minute % 120 == 0), minerals=int(minute % 120 == 0),
                  electrolytes=1 + sweat + int(vitals.thirst > 75))
    for key, amount in losses.items():
        body[key] = max(0, body[key] - amount)
    if sweat and effort:
        vitals.thirst = min(100, vitals.thirst + sweat)
    if body["electrolytes"] < 20 or body["carbs"] < 20 or body["energy"] < 200:
        vitals.stamina = max(0, vitals.stamina - 3)


def attribute_penalty(state, key):
    body = getattr(state, "player_metabolism", None)
    if not body:
        return 0
    if key == "strength":
        return int(body["protein"] < 20) + int(body["lean_g"] < 53000)
    if key == "endurance":
        return int(body["electrolytes"] < 20) + int(body["energy"] < 200)
    return 0


def healing_percent(state, npc=None):
    if npc is not None:
        body = getattr(npc, "metabolism", None)
        if body and body["active_hours"]:
            return max(65, min(110, 100 + min(10, max(0, body["protein"] - 90) // 2)
                               - max(0, 30 - body["protein"]) - max(0, 20 - body["vitamins"])
                               - max(0, npc.thirst - 80)))
        household = state.households.get(npc.family_uid)
        quality = household.nutrition_quality if household and household.last_consumed_minute >= 0 else 50
        return max(65, min(110, 100 + (quality - 50) // 4 - max(0, npc.hunger - 70) // 2))
    body = getattr(state, "player_metabolism", None)
    if not body:
        return 100
    return max(65, min(110, 100 + min(10, max(0, body["protein"] - 90) // 2)
                        - max(0, 30 - body["protein"]) - max(0, 20 - body["vitamins"])))


def immune_stress(state):
    body = getattr(state, "player_metabolism", None)
    if not body:
        return 0
    return min(20, max(0, 25 - body["vitamins"]) + max(0, 25 - body["minerals"]))
