"""Local answers use the speaker, prepared surroundings and current public reports."""
from . import careers, land_titles, personal_trade
from .npc_schedule import schedule_at

QUESTIONS = {
    "surroundings": "What do you notice here?",
    "shift": "How does your day usually go?",
    "supply": "What do you need for your work?",
    "help": "What would help you right now?",
    "guild": "Who handles trade here?",
    "field_rules": "How do the fields work here?",
}


def _nearby(sim, npc):
    point = sim.player_pos
    if sim.interiors.player_presence():
        plan = sim.interiors.current_plan()
        presence = sim.interiors.player_presence()
        room = sim.interiors.room_at(presence.x, presence.y)
        if plan:
            return f"This is the {room.name.lower() if room else 'main space'} in {plan.name}. " + (
                "You can ask about goods here." if plan.function == "market" else "We can talk out of the weather.")
    if point.z < 0:
        return "Down here I’d keep a light close and remember every turn back to the surface."
    field = land_titles.field_note(sim, point)
    if field:
        return field
    cell = sim.settlement_physicalization.cell_at(point)
    if cell and cell.road_ids:
        return "We’re standing on a road. You can follow it, but I can’t promise every crossing is open."
    weather = sim.environment.weather.at(sim.clock.minute, point.x, point.y)
    if weather.get("storm_intensity", 0) >= 25:
        return "Hear that storm? I’d finish up here and find shelter before setting off."
    if weather.get("rain", 0):
        return "It’s raining. Good for thirsty roots, hard on the low crossings."
    town = sim.state.settlements.get(npc.settlement_id)
    if town and point.z == 0 and abs(town.x - point.x) + abs(town.y - point.y) < 100:
        if town.quarantine_level:
            return "There’s a quarantine here. Check with a healer before travelling."
        if town.food_stress >= 45:
            return "People here are having trouble finding enough to eat. Bring food if you can spare it."
        if town.homeless:
            return "Some households are still looking for a roof. Ask before you count on a bed here."
    if not 6 <= sim.clock.minute // 60 % 24 < 19:
        return "It’s dark. At this hour I’d stay close to a light."
    return "I can see well enough from here. Ask me about the roads if you’re heading out."


def answer(sim, npc, topic):
    if topic == "surroundings":
        return _nearby(sim, npc)
    if topic == "shift":
        block = schedule_at(npc, sim.seed, sim.clock.minute)
        hour, minute = divmod(block.end_minute, 60)
        return f"I usually set this time aside for {block.label.lower()} until {hour%24:02d}:{minute:02d}." + (
            f" I’ve worked {npc.work_hours_today} hours today." if npc.work_hours_today else "")
    if topic == "help":
        if npc.hp < 80 or npc.pain >= 20:
            return "I need to find a healer."
        if npc.thirst >= 45:
            return "If you have clean water to spare, I could use a drink."
        if npc.hunger >= 45:
            return "Something to eat, if you can spare it."
        if npc.rest >= 55:
            return "I could use some sleep. Let’s catch up when I’ve rested."
        return "Nothing urgent, thanks. You could ask about work."
    if topic == "supply":
        task = sim.registry.settlement_processes.get(npc.assigned_process_id)
        if task:
            items = [f"{n} {sim.registry.items[i].name.lower()}" for i, n in sorted(task.inputs.items())
                     if i in sim.registry.items and n > 0]
            if items:
                return "For one batch I need " + " and ".join(items) + "."
        skill = careers.trade_key(npc.occupation)
        if skill:
            grade = careers.grade(npc.skills.get(skill, 0))
            return f"I haven’t got a list of materials for you. My {skill.replace('_',' ')} is at {grade.lower()} level."
        return "I don’t have an order for materials right now."
    town = sim.state.settlements.get(npc.settlement_id)
    point = sim.player_pos
    if (not town or town.uid not in sim.state.discovered_settlements or point.z != 0
            or abs(point.x-town.x) + abs(point.y-town.y) > 120):
        return "Ask me where we are first. I can only speak for my own town."
    if not personal_trade.willing(sim, npc) or npc.uid.startswith("bandit:"):
        return "You’d need to ask someone else about that."
    if topic == "field_rules":
        return ("Pick what you planted or own. Taking someone else's crops is theft. A field hand may harvest "
                "on the farm that hired them. Ask a farmer under Trade for a marked harvest job. "
                "It covers just one ripe plant.")
    from .guilds import LEAGUES, guild_title
    title = guild_title(npc)
    trade = LEAGUES["trade"][0]
    intro = f"I belong to the {title}. " if title and title != trade else ""
    if town.food_stress >= 60:
        return intro + f"Famine has hit {town.name}. The {trade} needs grain. Check the work board for orders."
    if npc.occupation == "merchant":
        return f"I trade with the {trade}. Ask what I have for sale. The next stall may have different goods."
    return intro + f"Look for the {trade} at the market. Ask a merchant for prices or check the work board for orders."
