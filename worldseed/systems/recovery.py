"""Local thermal exposure and rest benefits shared by simulation and inspection."""
from dataclasses import dataclass

from worldseed.entities.components import Vitals
from worldseed.systems.food import CRITICAL_RESERVE_MAX, REST_RESERVE_MINIMUM
from worldseed.systems.interior_furnishing import is_bed_piece


# A full day spends 48 food and 60 water, independent of frame rate.
HUNGER_MINUTES = 30
THIRST_MINUTES = 24


def reserve_levels(vitals: Vitals, start: int, end: int, *, satiety: int = 0, hydration: int = 0) -> tuple[int, int]:
    """Remaining food and water. Intake is capped before the action clock advances."""
    food = min(100, 100 - vitals.hunger + satiety)
    water = min(100, 100 - vitals.thirst + hydration)
    food -= end // HUNGER_MINUTES - start // HUNGER_MINUTES
    water -= end // THIRST_MINUTES - start // THIRST_MINUTES
    return max(0, food), max(0, water)


@dataclass(frozen=True, slots=True)
class ThermalConditions:
    ambient: int
    drift: int
    sheltered: bool
    comfort: int

    def after_hours(self, temperature: int, hours: int) -> int:
        if self.drift:
            return min(100, max(0, temperature + hours * self.drift))
        # Completely offset cold or heat allows the same return to equilibrium
        # as mild weather. Only nonzero exposure incurs the minimum penalty.
        return min(50, temperature + hours) if temperature < 50 else max(50, temperature - hours)


def thermal_conditions(sim, *, minute: int | None = None, effects: dict | None = None) -> ThermalConditions:
    if minute is None:
        minute = sim.clock.minute
    if effects is None:
        effects = sim.state.player_food_effects
    pos = sim.player_pos
    fields = sim.world.generator.sample_fields(pos)
    weather = sim.environment.weather.at(minute, pos.x, pos.y)
    ambient = -25 + fields.temperature * 65 // 65535 + int(weather.get("temp_delta", 0))
    insulation = sum(sim.registry.items[iid].insulation
                     for iid in sim.state.player_equipment.values() if iid in sim.registry.items)
    if getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None:
        enclosed = True
        env = {"shelter": 24, "warmth": 8, "comfort": 5}
    else:
        enclosed = bool(sim.building.room_at(pos).get("sheltered"))
        env = sim.building.environmental_bonuses(pos)
    shelter = int(env.get("shelter", 0)) // 6
    protection = (8 if enclosed else 0) + shelter + int(env.get("warmth", 0)) // 4
    resilience = min(6, sim.player_attribute("endurance") // 2 + sim.player_skill("survival") // 3)
    cold_resist = 3 if effects.get("cold_resist", 0) > minute else 0
    cold = 5 - ambient - insulation - protection - resilience - cold_resist
    heat = ambient - 32 - resilience
    drift = 0
    if cold > 0:
        drift = -max(1, cold // 8)
    elif heat > 0:
        drift = max(1, heat // 7)
    return ThermalConditions(ambient, drift, enclosed or shelter > 0, int(env.get("comfort", 0)))


def _heal_hour(state, recovery: bool) -> None:
    kept = []
    for wound in state.player_wounds:
        age = int(wound.get("age_hours", 0)) + 1
        wound["age_hours"] = age
        heal = 1 + int(bool(wound.get("bandaged"))) + int(recovery)
        if wound.get("fracture"):
            if not wound.get("splinted"):
                # One-third speed without losing the fraction on short steps.
                heal = age * heal // 3 - (age - 1) * heal // 3
            elif age >= 72:
                wound["fracture"] = False
                heal += 1
        wound["severity"] = max(0, int(wound.get("severity", 0)) - heal)
        if wound["severity"] or wound.get("fracture") or int(wound.get("bleeding", 0)) > 0:
            kept.append(wound)
    state.player_wounds = kept
    for part, hp in state.player_body_parts.items():
        state.player_body_parts[part] = min(100, hp + 1)


def _hourly_exposure(sim, vitals: Vitals, minute: int, effects: dict) -> None:
    _heal_hour(sim.state, effects.get("recovery", 0) > minute)
    thermal = thermal_conditions(sim, minute=minute, effects=effects)
    vitals.body_temp = thermal.after_hours(vitals.body_temp, 1)
    for active, damage, source, kind in (
        (100 - vitals.hunger <= CRITICAL_RESERVE_MAX, 1, "Starvation", "hunger"),
        (100 - vitals.thirst <= CRITICAL_RESERVE_MAX, 2, "Dehydration", "thirst"),
        (vitals.blood < 50, 1, "Low blood volume", "blood_loss"),
        (vitals.body_temp < 20, 1, "Hypothermia", "temperature"),
        (vitals.body_temp > 85, 1, "Heat exhaustion", "temperature"),
    ):
        if active and vitals.hp > 0:
            loss = min(vitals.hp, damage)
            vitals.hp -= loss
            sim._record_damage("taken", loss, source, "Player", kind, minute=minute)


def advance_vitals(sim, vitals: Vitals, start: int, end: int, effects: dict) -> None:
    """Charge crossed clock boundaries, independent of work progress frames."""
    from worldseed.systems.swimming import exposure
    indoors = getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None
    swimming = not indoors and exposure(sim, sim.player_pos).mode == "swimming"
    stamina_until = int(effects.get("stamina", 0)) - 1
    # Unattended FULL catch-up cannot keep a deceased player alive for a
    # multi-year weather replay. SAFE catch-up skips physiology altogether.
    while start < end and vitals.hp > 0:
        at = min(end, (start // 60 + 1) * 60)
        food, water = reserve_levels(vitals, start, at)
        vitals.hunger, vitals.thirst = 100 - food, 100 - water
        if swimming:
            steps = at // 5 - start // 5
            effort = steps * max(1, 3 - sim.player_attribute("endurance") // 6)
            deficit = max(0, effort - vitals.stamina)
            vitals.stamina = max(0, vitals.stamina - effort)
            if deficit:
                loss = min(vitals.hp, deficit * 2)
                vitals.hp -= loss
                sim._record_damage("taken", loss, "Swimming exhaustion", "Player", "drowning", minute=at)
                sim._message("You are drowning from exhaustion! Move to shallows, shore or a bridge!")
        else:
            earned = at // 10 - start // 10
            bonus = max(0, min(at, stamina_until) // 20 - start // 20)
            vitals.stamina = min(100, vitals.stamina + earned + bonus)
        if at % 60 == 0:
            # On the hour, healing precedes that minute's clotting, as it
            # does in a one-minute realtime update.
            if sim.state.player_wounds:
                sim._tick_player_wounds(vitals, until=at - 1)
            _hourly_exposure(sim, vitals, at, effects)
        if sim.state.player_wounds:
            sim._tick_player_wounds(vitals, until=at)
        start = at


@dataclass(frozen=True, slots=True)
class RestConditions:
    thermal: ThermalConditions
    place: str
    comfort: int
    blockers: tuple[str, ...]
    well_fed_hours: int

    @property
    def summary(self) -> str:
        if self.blockers:
            return "Recovery blocked. " + ", ".join(self.blockers).capitalize() + "."
        bonus = f" Well fed +1 HP/h for {self.well_fed_hours}h." if self.well_fed_hours else ""
        return f"Rest +1 HP, +1 blood per hour if safe on waking.{bonus}"


def well_fed_hours(sim) -> int:
    return max(0, (sim.state.player_food_effects.get("well_fed", 0) - sim.clock.minute) // 60)


def rest_conditions(sim) -> RestConditions:
    thermal = thermal_conditions(sim)
    vitals = sim.entities.get(sim.player_id, Vitals)
    comfort = thermal.comfort
    interiors = getattr(sim, "interiors", None)
    if interiors and interiors.player_presence() is not None:
        plan = interiors.current_plan()
        bed = plan and any(is_bed_piece(f.piece_id) and interiors.furniture_use_status(f.uid) == "available"
                           for f in plan.furniture)
        place = "bed" if bed else "indoor floor"
        if bed:
            comfort += sim.registry.structures["core:bed"].comfort
    else:
        _, _, rest = sim.building.best_rest_structure(sim.player_pos)
        place = rest.name if rest else "ground"
    blockers = []
    if any(w.get("bleeding", 0) > 0 for w in sim.state.player_wounds):
        blockers.append("bandage bleeding")
    if any(w.get("fracture") and not w.get("splinted") for w in sim.state.player_wounds):
        blockers.append("splint fractures")
    if 100 - vitals.hunger < REST_RESERVE_MINIMUM:
        blockers.append("eat")
    if 100 - vitals.thirst < REST_RESERVE_MINIMUM:
        blockers.append("drink")
    if not thermal.sheltered:
        blockers.append("find shelter")
    if thermal.drift < 0 or vitals.body_temp < 20:
        blockers.append("warm up")
    elif thermal.drift > 0 or vitals.body_temp > 85:
        blockers.append("cool down")
    return RestConditions(thermal, place, comfort, tuple(blockers), well_fed_hours(sim))


def finish_rest(sim, minutes: int, bonus_hours: int) -> str:
    """Apply rest once after committed time, independent of progress frame count."""
    vitals = sim.entities.get(sim.player_id, Vitals)
    conditions = rest_conditions(sim)
    hours = minutes // 60
    vitals.stamina = min(100, vitals.stamina + minutes // 5 + conditions.comfort // 2)
    vitals.pain = max(0, vitals.pain - minutes // 90 - conditions.comfort // 10)
    hp, blood = vitals.hp, vitals.blood
    if hp > 0 and not conditions.blockers:
        # A meal may expire during the night. Credit only its full active hours.
        vitals.hp = min(vitals.max_hp, hp + hours + min(hours, bonus_hours))
        vitals.blood = min(100, blood + hours)
    detail = conditions.summary if conditions.blockers else f"HP +{vitals.hp - hp}, blood +{vitals.blood - blood}."
    return f"You rest for {minutes} minutes. {detail} Stamina {vitals.stamina}, pain {vitals.pain}."
