"""Food choices and read-only portion previews shared across display backends."""
from __future__ import annotations

from collections import Counter

from worldseed.config import MINUTES_PER_ACTION
from worldseed.core.clock import GameClock
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import CookMealCommand, EatCommand, EatMealCommand
from worldseed.systems import meal_quality, metabolism
from worldseed.systems.food import serving, serving_verb
from worldseed.systems.recovery import reserve_levels
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.widgets import select_menu


def _time_left(deadline: int, now: int) -> str:
    if not deadline:
        return "No expiry recorded"
    if now >= deadline:
        return "Spoiled"
    hours, minutes = divmod(deadline - now, 60)
    if not minutes:
        return f"{hours}h left"
    return (f"{hours}h " if hours else "") + f"{minutes}m left"


def _meal_details(meal, now, *, cooking=False, water_note=""):
    remaining = _time_left(meal.spoil_minute, now)
    expiry = remaining
    if meal.spoil_minute:
        verb = "Expired" if meal.spoiled(now) else "Expires"
        expiry = f"{verb} {GameClock(meal.spoil_minute).label()} · {remaining}"
    return dict(name=meal.name, icons=meal.ingredients, expiry=expiry, grade=meal.quality,
                spoiled=meal.spoiled(now), cooking=cooking, note=water_note,
                portions=[serving(meal, i) for i in range(meal.portions)])


def _item_details(item):
    return dict(name=item.name, icons=[item.id], expiry="No expiry recorded",
                spoiled=False, cooking=False, note="", portions=[dict(
                    satiety=item.nutrition, hydration=item.hydration, calories=item.calories,
                    protein=item.protein, carbs=item.carbs, fat=item.fat, fiber=item.fiber)])


def _confirm(term, nav, details, label):
    """The only commit target is the action button. ESC restores the parent."""
    route = nav.push(RouteState("meal_details", "Portions"))
    grade = details.get("grade")
    if grade is not None:
        details["name"] += f" · {meal_quality.label(grade)} q{grade} · {meal_quality.bonus(grade):+d} satiety per portion"
    lines = [details["name"], details["expiry"]]
    for index, part in enumerate(details["portions"]):
        which = str(index + 1) if details["cooking"] else ("Next" if index == 0 else "Then")
        lines.append(f"{which} · {part['calories']} kcal · satiety {part['satiety']} · water {part['hydration']}"
                     f" · protein {part['protein']}g · carbs {part['carbs']}g · fat {part['fat']}g · fiber {part['fiber']}g")
    if details["note"]:
        lines.append(details["note"])
    action = ("back", "Back") if details["spoiled"] or details.get("full") else ("commit", label)
    choice = select_menu(term, route.title, [action], state=route, subtitle="\n".join(lines),
                         presentation="meal_details", presentation_data=details)
    nav.pop()
    return choice == "commit"


def choose_food(ctx, term):
    """Return a single command for the application to dispatch after inspection."""
    sim = ctx.sim
    now = sim.clock.minute
    meals = sorted((m for m in sim.state.prepared_meals.values() if m.owner == "player" and m.portions > 0),
                   key=lambda m: (m.spoiled(now), m.spoil_minute or float("inf"), m.uid))
    rows = []
    for meal in meals:
        status = _time_left(meal.spoil_minute, now)
        kcal = serving(meal)["calories"]
        rows.append(("meal:" + meal.uid, f"{meal.portions}× {meal.name} · {kcal} kcal · {status} · {meal_quality.label(meal.quality)}"))
    inv = ctx.entities.get(ctx.player_id, Inventory)
    for iid, count in inv.items.items():
        item = ctx.registry.items.get(iid)
        if item and count > 0 and item.nutrition > 0:
            rows.append(("item:" + iid, f"{count}× {item.name} · {item.calories} kcal" +
                         meal_quality.suffix(sim.state, "player", iid)))
    nav = NavigationStack(RouteState("food", "Eat"))
    if not rows:
        select_menu(term, "EAT", [("back", "Back")], state=nav.current,
                    subtitle="No food in your pack. Gather food or cook a meal first.")
        return None
    while True:
        choice = select_menu(term, "EAT", rows, state=nav.current,
                             subtitle="Next serving · Select to review nutrition and expiry.")
        if not choice:
            return None
        kind, _, uid = choice.partition(":")
        if kind == "meal":
            meal = sim.state.prepared_meals.get(uid)
            if meal is None:
                return None
            details = _meal_details(meal, now)
            command = EatMealCommand(ctx.player_id, uid)
        elif kind == "item" and uid in ctx.registry.items:
            details = _item_details(ctx.registry.items[uid])
            details["grade"] = meal_quality.next_grade(sim.state, "player", uid)
            command = EatCommand(ctx.player_id, uid)
        else:
            continue
        if not details["spoiled"]:
            v = ctx.entities.get(ctx.player_id, Vitals)
            part = details["portions"][0]
            minutes = 1 if sim.combat_active() else MINUTES_PER_ACTION
            grade = details.get("grade")
            extra = meal_quality.bonus(grade) if grade is not None else 0
            food, water = reserve_levels(v, now, now + minutes, satiety=max(1, part["satiety"] + extra), hydration=part["hydration"])
            details["note"] = f"After {minutes} min · Food {100-v.hunger} to {food} · Water {100-v.thirst} to {water}"
            details["full"] = not metabolism.fits(sim.state, part["satiety"], part["hydration"])
            if details["full"]:
                details["note"] = metabolism.FULL_MESSAGE
            elif kind == "item" and {"raw_meat", "raw_fish"}.intersection(ctx.registry.items[uid].tags):
                details["note"] += " · Raw food risks illness."
        verb = serving_verb(ctx.registry.items[uid]) if kind == "item" else "Eat"
        if _confirm(term, nav, details, f"{verb} one portion"):
            return command


def choose_recipe(ctx, term, methods, stations, water_access, weather_notes=None):
    """Collect ingredients, then review the full batch even when the pot is full."""
    sim, registry = ctx.sim, ctx.registry
    inv = ctx.entities.get(ctx.player_id, Inventory)
    nav = NavigationStack(RouteState("methods", "Cooking method"))
    while True:
        mid = select_menu(term, "COOKING METHOD", methods, state=nav.current)
        if mid not in registry.cooking_methods:
            return None
        method = registry.cooking_methods[mid]
        route = nav.push(RouteState("ingredients", method.name))
        selected = []
        while True:
            counts = Counter(selected)
            rows = []
            ready, why = sim.food.can_cook(mid, selected, inv, stations, water_access.can_drink)
            if weather_notes and weather_notes.get(method.station):
                why = weather_notes[method.station]
            if ready:
                meal = sim.food.preview_meal(mid, selected, sim.clock.minute)
                quantity = "1 portion" if meal.portions == 1 else f"{meal.portions} portions"
                rows.append(("review", f"Review {quantity} · {meal.calories} kcal total"))
            if len(selected) < method.max_ingredients:
                for iid, n in sorted(inv.items.items()):
                    item = registry.items.get(iid)
                    left = n - counts[iid]
                    if item and left > 0 and set(item.tags).intersection(method.allowed_tags):
                        rows.append((iid, f"Add {item.name} · {left} in pack · {item.calories} kcal"))
            if selected:
                rows.append(("remove", "Remove " + registry.items[selected[-1]].name))
            if not rows:
                rows.append(("back", "No suitable ingredients in your pack. Go back."))
            summary = ", ".join(registry.items[i].name for i in selected)
            pick = select_menu(term, f"{method.name}  {len(selected)}/{method.max_ingredients}", rows,
                               state=route, subtitle=" · ".join(filter(None, [why, summary])))
            if pick in (None, "back"):
                nav.pop()
                break
            if pick == "review":
                minutes = sim.cooking_minutes(method.minutes)
                note = f"{minutes} min"
                if method.requires_water:
                    note += " · " + water_access.cooking_note
                details = _meal_details(meal, sim.clock.minute + minutes, cooking=True, water_note=note)
                if _confirm(term, nav, details, "Cook meal"):
                    return CookMealCommand(ctx.player_id, mid, tuple(selected))
            elif pick == "remove":
                selected.pop()
            elif pick in registry.items:
                selected.append(pick)
