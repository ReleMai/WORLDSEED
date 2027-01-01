"""Local resident physiology. Aggregate households retain their ration cadence."""
from types import SimpleNamespace

from worldseed.systems import household_budget, metabolism

DAY_KCAL = 1800
HUNGER_KCAL = 24
_EXTRA = dict(stamina=100, active_hours=0, deficient_hours=0, thirsty_hours=0,
              kcal_eaten=0, kcal_spent=0, water_drunk=0, last_hour=-1, work_day=-1,
              work_seen=0, dry_hours=0, last_meal=-1, last_kcal=0)


def initial():
    return {**metabolism.initial(), **_EXTRA}


def body_for(npc):
    if not npc.metabolism:
        npc.metabolism = initial()
    return npc.metabolism


def valid(body):
    if body == {}:
        return True
    if not isinstance(body, dict) or not _EXTRA.keys() <= body.keys():
        return False
    if any(type(body[key]) is not int or body[key] < min(0, start) for key, start in _EXTRA.items()):
        return False
    return (body["stamina"] <= 100 and body["work_seen"] <= 24
            and body["dry_hours"] <= body["thirsty_hours"] <= body["active_hours"]
            and body["deficient_hours"] <= body["active_hours"]
            and metabolism.valid({k: v for k, v in body.items() if k not in _EXTRA}))


def drink(npc, amount):
    """Called after proving access to a source or spending a carried flask."""
    body = body_for(npc)
    npc.thirst = max(0, npc.thirst - amount)
    body["water_drunk"] += amount
    if npc.thirst < 95:
        body["dry_hours"] = 0


def _deficient(body):
    return (body["energy"] < 200 or body["protein"] < 20 or body["carbs"] < 20
            or body["vitamins"] < 15 or body["minerals"] < 15 or body["electrolytes"] < 20)


def _hourly_balance(npc, body, minute):
    absorbed = 0
    for _ in range(6):
        if not body["stomach_ml"]:
            break
        metabolism.digest(body)
        absorbed += body["last_absorbed"]
    body["last_absorbed"] = absorbed
    npc.thirst = min(100, npc.thirst + 5)
    npc.rest = min(100, npc.rest + 2)
    vitals = SimpleNamespace(stamina=body["stamina"], thirst=npc.thirst)
    metabolism.spend_hour(body, vitals, minute, 0)
    npc.thirst = vitals.thirst
    return vitals


def hourly_residents(actors, households, minute):
    """Blood may project balances ahead of consumption. Always retain actor order."""
    return actors


def _prepare_hour(npc, body, hour):
    """Prepare a due hour on the supplied body without touching the actor."""
    contiguous = body["last_hour"] in (-1, hour - 1)
    body["last_hour"] = hour
    body["active_hours"] += 1
    if body["work_day"] != npc.work_assignment_day:
        body["work_day"] = npc.work_assignment_day
        body["work_seen"] = 0
    jobs = max(0, npc.work_hours_today - body["work_seen"]) if contiguous else 0
    body["work_seen"] = npc.work_hours_today
    strenuous = npc.occupation in {"miner", "lumberjack", "farmer", "smith"}
    walking = bool(npc.tasks and npc.tasks[0].get("kind") == "move")
    effort = jobs * (48 if strenuous else 30) + 12 * walking
    body["effort"] = min(3000, body["effort"] + effort)
    return effort


def advance_hour(npc, minute):
    """Charge only the current active hour, even on resuming a distant actor."""
    body = body_for(npc)
    hour = minute // 60
    if hour <= body["last_hour"]:
        return
    effort = _prepare_hour(npc, body, hour)
    vitals = _hourly_balance(npc, body, minute)
    previous = body["kcal_spent"]
    body["kcal_spent"] += body["last_burn"]
    # Carry the fractional point through the existing cumulative counter.
    # Wait for a serving in transit through the stomach before seeking more.
    burn = body["kcal_spent"] // HUNGER_KCAL - previous // HUNGER_KCAL
    hungry = 45 if body["energy"] + body["digest_calories"] < 500 else 0
    npc.hunger = min(100, max(hungry, npc.hunger + burn))
    deficit = _deficient(body)
    body["deficient_hours"] += int(deficit)
    body["thirsty_hours"] += int(npc.thirst >= 95)
    body["dry_hours"] = body["dry_hours"] + 1 if npc.thirst >= 95 else 0
    recovery = 10 if npc.goal == "rest" else (3 if not deficit else 1)
    body["stamina"] = max(0, min(100, vitals.stamina + recovery - effort // 8 - 4 * (npc.thirst >= 80)))
    if body["stamina"] < 25:
        npc.rest = min(100, npc.rest + 2)
    # Exhaustion can incapacitate. Death still runs through the existing
    # wound and illness systems with their own grave and population handling.
    if hour % 6 == 0 and (body["dry_hours"] >= 6 or
                          (body["fat_g"] <= 4000 and body["energy"] < 200)):
        npc.hp = max(1, npc.hp - 2)


def work_penalty(npc):
    body = getattr(npc, "metabolism", None)
    if not body:
        return 0
    return (10 * (body["energy"] < 200) + 10 * (body["stamina"] < 25)
            + 10 * (body["protein"] < 20 or body["lean_g"] < 53000)
            + 10 * (npc.thirst >= 85))


def work_minutes(npc, base):
    return base + (base * work_penalty(npc) + 99) // 100


def food_value(item, body):
    """Value a scarce serving by fuel, then modestly favor missing nutrients."""
    score = item.calories
    if body:
        if body["protein"] < 30:
            score += min(180, item.protein * 8)
        if body["vitamins"] < 30 and any(g in item.food_groups for g in ("vegetable", "fruit")):
            score += 130
        if body["fat"] < 20:
            score += min(100, item.fat * 8)
    return score


def daily_food_cost(system, town):
    """Quote a finite energy basket at actual local asks. No goods change hands."""
    offers = household_budget.food_offers(system, town)
    if not system.registry:
        return household_budget.quote_meals(offers, 2, 0)[0]
    left, total = DAY_KCAL, 0
    def value(offer):
        price, iid, _ = offer
        return price * 10000 // max(1, system.registry.items[iid].calories), price, iid
    for price, iid, stock in sorted(offers, key=value):
        kcal = system.registry.items[iid].calories
        if not kcal:
            continue
        count = min(stock, (left + kcal - 1) // kcal)
        total += price * count
        left -= kcal * count
        if left <= 0:
            break
    return total


def select_meal(registry, npc, available, prices=None, cash=0):
    """Plan a bounded serving from one fixture, carried goods or market offers."""
    body = npc.metabolism
    space = metabolism.STOMACH_ML - body.get("stomach_ml", 0)
    goal = 950 if npc.hunger >= 45 or body.get("energy", 1900) < 700 else 800
    def rank(iid):
        item = registry.items[iid]
        score = max(1, food_value(item, body))
        price = prices[iid] if prices else 1
        return price * 10000 // score, -score, iid
    selected = {}
    units = 0
    for iid in sorted(available, key=rank):
        item = registry.items[iid]
        price = prices[iid] if prices else 0
        size = metabolism.serving_ml(item.nutrition, item.hydration)
        quantity = min(available[iid], (goal + item.calories - 1) // max(1, item.calories),
                       space // size, 8 - units)
        if price:
            quantity = min(quantity, cash // price)
        if quantity <= 0:
            continue
        selected[iid] = quantity
        cash -= quantity * price
        units += quantity
        goal -= quantity * item.calories
        space -= quantity * size
        if goal <= 0 or units >= 8:
            break
    return selected


def eat(npc, registry, meal, minute):
    """Only consume the nutrient values of units already debited from a source."""
    body = body_for(npc)
    totals = dict(calories=0, protein=0, carbs=0, fat=0, fiber=0, hydration=0)
    for iid, quantity in meal.items():
        item = registry.items[iid]
        for key in totals:
            totals[key] += quantity * getattr(item, key)
        groups = {g: max(2, item.nutrition // 2) for g in item.food_groups}
        for _ in range(quantity):
            metabolism.ingest(body, item.nutrition, item.hydration, item.calories,
                              item.protein, item.carbs, item.fat, item.fiber, groups)
    kcal = totals["calories"]
    body["kcal_eaten"] += kcal
    body["last_kcal"] = kcal
    body["last_meal"] = minute
    # A full 950 kcal loaf still satisfies 45 points. Small snacks no longer
    # deliver the same fixed satiety bonus as a substantial hot meal.
    npc.hunger = max(0, npc.hunger - min(45, max(1, kcal // 21)))
    npc.thirst = max(0, min(100, npc.thirst - totals["hydration"]))
    return totals
