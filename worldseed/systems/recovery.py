"""Local thermal exposure and rest benefits shared by simulation and inspection."""
from dataclasses import dataclass

from worldseed.entities.components import Vitals
from worldseed.systems import metabolism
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
    chill: int = 0
    covered: bool = False
    warming: bool = False

    def after_hours(self, temperature: int, hours: int) -> int:
        if self.drift:
            return min(100, max(0, temperature + hours * self.drift))
        # Completely offset cold or heat allows the same return to equilibrium
        # as mild weather. Only nonzero exposure incurs the minimum penalty.
        return min(50, temperature + hours) if temperature < 50 else max(50, temperature - hours)


def thermal_conditions(sim, *, minute: int | None = None, effects: dict | None = None,
                       weather: dict | None = None) -> ThermalConditions:
    if minute is None:
        minute = sim.clock.minute
    if effects is None:
        effects = sim.state.player_food_effects
    pos = sim.player_pos
    fields = sim.world.generator.sample_fields(pos)
    if weather is None:
        weather = sim.environment.weather.at(minute, pos.x, pos.y)
    ambient = -25 + fields.temperature * 65 // 65535 + int(weather.get("temp_delta", 0))
    insulation = sum(sim.registry.items[iid].insulation
                     for iid in sim.state.player_equipment.values() if iid in sim.registry.items)
    if getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None:
        enclosed = covered = True
        env = {"shelter": 24, "warmth": 8, "comfort": 5}
    else:
        enclosed = bool(sim.building.room_at(pos).get("sheltered"))
        if hasattr(sim.building, "drying_cover"):
            covered, _ = sim.building.drying_cover(pos, minute)
            env = sim.building.environmental_bonuses(pos, minute=minute)
        else:
            covered = enclosed
            env = sim.building.environmental_bonuses(pos)
    shelter = int(env.get("shelter", 0)) // 6
    protection = (8 if enclosed else 0) + shelter + int(env.get("warmth", 0)) // 4
    resilience = min(6, sim.player_attribute("endurance") // 2 + sim.player_skill("survival") // 3)
    cold_resist = 3 if effects.get("cold_resist", 0) > minute else 0
    vitals = sim.entities.get(sim.player_id, Vitals)
    wetness = getattr(vitals, "wetness", 0)
    wind = 0 if covered else weather.get("wind_speed", 0)
    # Soaking conducts heat through otherwise insulating garments. In warm
    # weather evaporation cools the wearer less as humidity approaches 100%.
    insulation -= insulation * wetness // 200
    chill = wetness * (6 + wind // 12) // 100
    if not covered:
        from .snowpack import underfoot
        chill += max(0, underfoot(sim, pos, minute) // 3 - insulation)
    cold = 5 - ambient + chill - insulation - protection - resilience - cold_resist
    humidity = weather.get("humidity", 50)
    heat = ambient - 32 - resilience - wetness * (100 - humidity) // 2500
    if not covered and ambient > 32:
        heat += max(0, humidity - 65) // 12
    drift = 0
    if cold > 0:
        drift = -max(1, cold // 8)
    elif heat > 0:
        drift = max(1, heat // 7)
    return ThermalConditions(ambient, drift, enclosed or shelter > 0,
                             int(env.get("comfort", 0)), chill, covered, env.get("warmth", 0) > 0)


def _heal_hour(state, vitals, recovery: bool) -> int:
    from worldseed.systems.trauma import heal_hour
    harm = heal_hour(state, vitals, state.player_wounds, recovery)
    scars = {w["part"]: w["scar"] for w in state.player_wounds if w.get("scar") and "part" in w}
    for part, hp in state.player_body_parts.items():
        state.player_body_parts[part] = min(100 - scars.get(part, 0), hp + 1)
    return harm


def _wetness_tick(sim, vitals, minute, weather, indoors):
    rain = weather.get("rain", 0)
    if not (rain or vitals.wetness):
        return
    if indoors:
        covered, warmth = True, 8
    else:
        covered, warmth = sim.building.drying_cover(sim.player_pos, minute)
    if rain and not covered:
        # Frozen precipitation wets clothing more slowly than liquid rain.
        gain = rain * 2 + 1 - weather.get("snow", 0)
        from .talents import power
        gain=max(1,gain*(100-3*power(sim.state,"survival","rain"))//100)
        vitals.wetness = min(100, vitals.wetness + gain)
    else:
        sun = max(0, weather.get("temp_c", 10)) // 10 if not covered else 0
        breeze = weather.get("wind_speed", 0) // 35 if not covered else 0
        dry = 1 + 2 * int(covered) + warmth // 2 + sun + breeze
        from .body_perks import drying
        dry=drying(sim.state,dry,sun,breeze,covered,warmth)
        vitals.wetness = max(0, vitals.wetness - dry)


def _hourly_exposure(sim, vitals: Vitals, minute: int, effects: dict, weather: dict) -> None:
    harm = _heal_hour(sim.state, vitals, effects.get("recovery", 0) > minute)
    thermal = thermal_conditions(sim, minute=minute, effects=effects, weather=weather)
    vitals.body_temp = thermal.after_hours(vitals.body_temp, 1)
    if getattr(sim.state, "player_metabolism", None):
        metabolism.spend_hour(sim.state.player_metabolism, vitals, minute, thermal.drift)
    for active, damage, source, kind in (
        (harm > 0, harm, "Wound complications", "trauma"),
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


STANDING_RECOVERY = 8
WALKING_RECOVERY = 5


def at_pace(sim, advance, rate, minutes):
    """Apply a peaceful pace to just this clock advance, including split waits."""
    previous = getattr(sim, "_recovery_rate", 1)
    sim._recovery_rate = rate
    try:
        return advance(minutes)
    finally:
        sim._recovery_rate = previous


def advance_vitals(sim, vitals: Vitals, start: int, end: int, effects: dict) -> None:
    """Charge crossed clock boundaries, independent of work progress frames."""
    from worldseed.systems.swimming import exposure
    indoors = getattr(sim, "interiors", None) and sim.interiors.player_presence() is not None
    immersion = "dry" if indoors else exposure(sim, sim.player_pos).mode
    swimming = immersion == "swimming"
    if start < end and vitals.hp > 0 and immersion in ("swimming", "wading"):
        vitals.wetness = max(vitals.wetness, 100 if swimming else 35)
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
            interval = 5 if getattr(sim.state,'tactical_foe','') else 1
            earned = at // interval - start // interval
            if interval == 1 and immersion == "dry":
                earned *= getattr(sim, "_recovery_rate", 1)
            bonus = max(0, min(at, stamina_until) // 20 - start // 20)
            if interval == 1 and at//10 > start//10 and vitals.stamina<100:
                from .moodlets import active, bonus as adjustment
                from .pack_load import current
                carried = current(sim)
                # A discrete extra or missed breath at a ten-minute boundary.
                for boundary in range((start//10+1)*10,at+1,10):
                    vigor = adjustment(active(sim.state,vitals,boundary,load=carried),"vigor")
                    bonus += (vigor>=5)-(vigor<=-5)
            vitals.stamina = min(100, vitals.stamina + earned + bonus)
        # Moisture and digestion use the ten-minute cadence. HP, wounds
        # and temperature retain their original hourly boundaries.
        for tick in range((start // 10 + 1) * 10, at + 1, 10):
            pos = sim.player_pos
            weather = sim.environment.weather.at(tick, pos.x, pos.y)
            if getattr(sim.state, "player_metabolism", None):
                if swimming:
                    metabolism.exert(sim.state, 35)
                metabolism.digest(sim.state.player_metabolism)
            if not swimming:
                _wetness_tick(sim, vitals, tick, weather, indoors)
                if immersion == "wading":
                    vitals.wetness = max(35, vitals.wetness)
        if at % 60 == 0:
            # On the hour, healing precedes that minute's clotting, as it
            # does in a one-minute realtime update.
            if sim.state.player_wounds:
                sim._tick_player_wounds(vitals, until=at - 1)
            _hourly_exposure(sim, vitals, at, effects, weather)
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
        bed = plan and any((is_bed_piece(f.piece_id) or f.piece_id == "core:hospital_bed_piece")
                           and interiors.furniture_use_status(f.uid) == "available"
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
    if any(w.get("infection", 0) >= 40 for w in sim.state.player_wounds):
        blockers.append("clean infected wounds")
    if 100 - vitals.hunger < REST_RESERVE_MINIMUM:
        blockers.append("eat")
    if 100 - vitals.thirst < REST_RESERVE_MINIMUM:
        blockers.append("drink")
    if metabolism.healing_percent(sim.state) < 80:
        blockers.append("replenish protein and produce")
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
