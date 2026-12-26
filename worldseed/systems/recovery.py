"""Local thermal exposure and rest benefits shared by simulation and inspection."""
from dataclasses import dataclass

from worldseed.entities.components import Vitals
from worldseed.systems.interior_furnishing import is_bed_piece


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


def thermal_conditions(sim) -> ThermalConditions:
    pos = sim.player_pos
    fields = sim.world.generator.sample_fields(pos)
    weather = sim.environment.weather.at(sim.clock.minute, pos.x, pos.y)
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
    cold_resist = 3 if sim.state.player_food_effects.get("cold_resist", 0) > sim.clock.minute else 0
    cold = 5 - ambient - insulation - protection - resilience - cold_resist
    heat = ambient - 32 - resilience
    drift = 0
    if cold > 0:
        drift = -max(1, cold // 8)
    elif heat > 0:
        drift = max(1, heat // 7)
    return ThermalConditions(ambient, drift, enclosed or shelter > 0, int(env.get("comfort", 0)))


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
    if vitals.hunger >= 75:
        blockers.append("eat")
    if vitals.thirst >= 75:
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
