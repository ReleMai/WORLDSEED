"""Bounded testimony from a resident's home, occupation, skills and known facts.

Rendering these answers never samples the world or discovers anything. The
conversation owner records disclosures only after the player asks a question.
"""
from __future__ import annotations

from worldseed.systems import place_knowledge as places
from worldseed.systems.market_work import LOAD_PER_HOUR


class NPCKnowledgeSystem:
    def __init__(self, state, registry, economy=None):
        self.state = state
        self.registry = registry
        self.economy = economy

    def answer(self, npc, topic: str) -> tuple[str, dict]:
        rel = npc.relationships.get("player", {})
        trust = int(rel.get("trust", 0))
        if not places.willing(self.state, npc):
            return "I am not comfortable sharing that with you yet. Let us get to know one another first.", {}
        town = self.state.settlements.get(npc.settlement_id)
        known = set(npc.knowledge)
        disclosed = {}

        def names(catalog, ids):
            return ", ".join(catalog[i].name for i in sorted(set(ids)) if i in catalog)

        if topic == "animals":
            # Residents know their own livestock. Wild species require a known
            # fact rather than querying hidden populations from a chat screen.
            ids = set(getattr(town, "livestock_species_ids", ()) or ())
            ids.update(k[8:] for k in known if k.startswith("species:"))
            ids = sorted(i for i in ids if i in self.registry.species)
            if ids:
                disclosed["discovered_species"] = ids
                return "Animals I can identify here: " + names(self.registry.species, ids) + ". Ask a hunter about wild signs; I cannot promise sightings I have not made.", disclosed
            return "I know our local work and households, but I have no reliable animal sightings to pass on. Ask a hunter or herder for specific signs.", {}
        if topic == "plants":
            ids = set(getattr(town, "crop_ids", ()) or ())
            ids.update(k[5:] for k in known if k.startswith("crop:"))
            label = names(self.registry.crops, ids)
            if label:
                detail = " A farmer can explain soil, seasons, and cultivation." if npc.occupation != "farmer" else " Planting takes real seed, suitable soil, and attention through the growing season."
                return "Crops grown around home: " + label + "." + detail, {}
            return "I have not learned specific plants well enough to identify them safely. A farmer, healer, or gatherer may know more.", {}
        if topic == "resources":
            resources = list(getattr(town, "resource_specializations", ()) or ())
            if resources:
                return "Our local livelihoods are " + " and ".join(str(r).replace("_", " ") for r in resources) + ". We depend on trade for goods those workplaces do not supply.", {}
            return "I can explain my work as a " + npc.occupation.replace("_", " ") + ", but I do not know a confirmed resource deposit to direct you to.", {}
        if topic in ("towns", "routes"):
            reports = places.testimony(self.state, npc, self.state.clock_minute)
            if reports:
                disclosed["place_reports"] = reports
                lines = []
                for uid, row in reports.items():
                    prefix = "I've heard of " if row["kind"] == "rumor" else ""
                    line = f"{prefix}{self.state.settlements[uid].name}, {row['bearing']}."
                    lines.append(line + (f" {row['note']}." if row["note"] else ""))
                return " ".join(lines), disclosed
            return "I do not know another town well enough to give you reliable directions.", {}
        if topic == "market_news":
            if not town or not self.economy:
                return "I have no fresh market news.", {}
            if npc.occupation not in ("merchant", "farmer", "cook") and trust < 8:
                return "Ask someone who handles food or sells at the market.", {}
            from worldseed.systems.household_economy import FOODS
            prices = [(self.economy.trade_price(town.uid, iid, True), self.registry.items[iid].name)
                      for iid in FOODS if town.stocks.get(iid, 0) > 0 and iid in self.registry.items]
            quote = ", ".join(f"{name} {amount}c" for amount, name in sorted(prices)[:3])
            shifts = town.market_load // LOAD_PER_HOUR if town.wealth > 0 else 0
            labor = (f"There's market sorting for about {shifts} resident hours." if shifts
                     else "No paid sorting work is waiting.")
            return f"At {town.name}, {quote or 'there are no staples for sale'}. {labor}", {}
        if topic == "skills":
            proc = self.registry.settlement_processes.get(npc.assigned_process_id)
            recipe = self.registry.recipes.get(proc.recipe_id) if proc else None
            if (recipe and recipe.station and trust >= 12 and proc.occupation == npc.occupation
                    and recipe.id not in self.state.player_discovered_recipes):
                clue = next((iid for iid in sorted(proc.inputs)
                             if iid in recipe.inputs and iid in self.registry.items), None)
                if clue and recipe.station in self.registry.structures:
                    item = self.registry.items[clue].name
                    station = self.registry.structures[recipe.station].name
                    disclosed["hint"] = dict(recipe_id=recipe.id, station_id=recipe.station, item_id=clue)
                    return f"In my work I take {item} to a {station}. Try it there. Check your Discovery clues.", disclosed
            skills = sorted(((int(v), str(k)) for k, v in npc.skills.items() if int(v) > 0), reverse=True)
            if skills:
                level, skill = skills[0]
                return f"My strongest practiced skill is {skill.replace('_', ' ')} ({level}). " + {
                    "farming": "Learn the soil before choosing seed; keep a clear path into every growing row.",
                    "woodcutting": "Leave yourself a clear working position and carry the timber to storage.",
                    "mining": "Follow accessible veins, keep a return route, and bring the proper tools.",
                    "hauling": "Goods stay in your pack until delivered; plan the return trip before loading it.",
                }.get(skill, "Start with suitable tools and real materials. Practice carefully; advice alone will not replace experience."), {}
            return "I can pass on what daily life as a " + npc.occupation.replace("_", " ") + " has taught me, but I cannot claim formal skill training. Respect working spaces and ask the people doing the job.", {}
        return "Ask me about animals, plants, resources, towns, or skills.", {}

    def disclose(self, facts: dict) -> str:
        updates = []
        if "place_reports" in facts and places.record_reports(self.state, facts["place_reports"]):
            updates.append("Map updated")
        if "hint" in facts and not any(row.get("recipe_id") == facts["hint"]["recipe_id"]
                                        for row in self.state.player_crafting_hints):
            self.state.player_crafting_hints.append(dict(facts["hint"]))
            del self.state.player_crafting_hints[:-200]
            updates.append("New workshop clue")
        for field in ("discovered_species", "discovered_settlements"):
            if field in facts:
                if set(facts[field]) - set(getattr(self.state, field)):
                    updates.append("New observations")
                setattr(self.state, field, sorted(set(getattr(self.state, field)) | set(facts[field])))
        return " · ".join(updates)
