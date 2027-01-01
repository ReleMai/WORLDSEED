"""Paid, unfinished orders carried by the player.

A project occupies the pack but has no sellable/usable product until it finishes.
The same mapping backs Inventory.projects and the player's save record. One job
per recipe makes choosing that recipe again unambiguously a resume request.
"""
from __future__ import annotations

from worldseed.core.events import PackReceipt
from worldseed.entities.components import Inventory, Vitals
from .crafting_variants import PREFERENCES, options, PRIORITIES, TIERS
from .gear_appearance import forget
from .gear_traits import CRAFT_NOTICE

LIMIT = 24


def key(command):
    if hasattr(command, "design_id"):
        return "design:" + command.design_id
    return command.recipe_id


def owner(project_id):
    return "work:" + project_id


def valid(rows):
    if not isinstance(rows, dict) or len(rows) > LIMIT:
        return False
    for name, job in rows.items():
        if (not isinstance(name, str) or len(name) > 180 or ":" not in name
                or not name.isprintable() or not isinstance(job, dict)
                or type(job.get("queued",False)) is not bool
                or set(job)-{"queued"} != {"inputs", "choices", "total", "spent", "batches",
                                "preference", "skill", "bonus"}):
            return False
        if (any(type(job[k]) is not int for k in ("total","spent","skill","bonus","batches"))
                or not 1 <= job["total"] <= 100_000 or not 0 <= job["spent"] <= job["total"]
                or not 0 <= job["skill"] <= 100 or not 0 <= job["bonus"] <= 100
                or not 1 <= job["batches"] <= 10 or job["preference"] not in PREFERENCES
                or name.startswith("design:") and job["preference"] != "auto"):
            return False
        costs, choices = job["inputs"], job["choices"]
        if (not isinstance(costs, dict) or not 1 <= len(costs) <= 128
                or any(not isinstance(k,str) or ":" not in k or len(k)>160 or type(v) is not int
                       or not 1 <= v <= 100_000 for k,v in costs.items())
                or not isinstance(choices,dict) or len(choices)>32
                or name.startswith("design:") != bool(choices)
                or any(not isinstance(k,str) or len(k)>100 or not isinstance(v,str)
                       or v not in costs for k,v in choices.items())):
            return False
    return True


def product(registry, name):
    if name.startswith("design:"):
        design = registry.designs.get(name[7:])
        return design.output_item if design else None
    recipe = registry.recipes.get(name)
    return next(iter(recipe.outputs),None) if recipe else None


def unfinished_title(registry, name, job):
    from . import arrows
    from .gear_traits import tier_name
    item = registry.items.get(arrows.product(product(registry, name), job.get("preference")))
    title = item.name if item else name
    if item and job.get("preference") in TIERS:
        title = tier_name(item, "core:" + job["preference"])
    return "Unfinished " + title


def label(registry, name, job):
    return f"{unfinished_title(registry, name, job)} · {job['spent']}/{job['total']} min"


def reserve(crafting, name, inv, costs, duration, minute, *, preference="auto", batches=1,
            choices=None, skill=0, bonus=0):
    """Reserve the exact units and their provenance, without pre-rolling outputs."""
    projects = crafting.state.player_unfinished_crafts
    if name in projects or len(projects) >= LIMIT:
        return False, "Finish a carried project first.", 0
    job = dict(total=duration, spent=0, batches=batches, preference=preference,
               inputs=dict(costs), choices=dict(choices or {}), skill=skill, bonus=bonus)
    if not valid({name:job}) or not inv.consume(costs):
        return False, "The order or its materials changed.", 0
    from .crafting_quality import ingredient_quality
    material = ingredient_quality(crafting.state, crafting.registry, costs, preference=preference,
                                  metallurgy=crafting.metallurgy)
    reserved = owner(name)
    from .meal_quality import move
    move(crafting.state, costs, "player", reserved)
    for uid in material["artifact_uids"]:
        artifact = crafting.state.artifacts[uid]
        forget(crafting.state, artifact)
        artifact.owner = reserved
    if crafting.metallurgy:
        for iid, qty in costs.items():
            if iid in crafting.metallurgy.METAL_ITEMS:
                for batch in crafting.metallurgy.batches("player", iid)[-qty:]:
                    batch.owner = reserved
    if not inv.count(crafting.state.player_readied_weapon):
        crafting.state.player_readied_weapon = ""
    projects[name] = job
    inv.projects = projects
    return True, label(crafting.registry,name,job), duration


def resume_blocker(crafting, name, job, inv, stations):
    """Recheck station, catalysts and tools. The materials are already paid for."""
    registry = crafting.registry
    if name.startswith("design:"):
        spec = registry.designs.get(name[7:])
        if not spec or set(job["choices"]) != set(spec.components):
            return "The original design is unavailable."
        costs = {}
        for slot, iid in job["choices"].items():
            meta = spec.components[slot].get(iid)
            if not meta:
                return "The component material is no longer available."
            costs[iid] = costs.get(iid,0) + meta["qty"]
        if job["inputs"] != costs:
            return "The design's material costs have changed."
    else:
        spec = registry.recipes.get(name)
        if not spec or any(iid not in registry.items for iid in job["inputs"]):
            return "The original pattern or its materials are unavailable."
        if job["preference"] not in PRIORITIES and job["preference"] not in options(spec,registry):
            return "This pattern no longer supports the selected material."
        spec = crafting.player_order(spec, inv)
        for tool, quality in spec.tool_qualities.items():
            if crafting._best_quality(inv, tool) < quality:
                return f"Requires {tool} quality {quality} to finish."
        if not inv.has(spec.catalysts):
            return "Bring the required catalysts to finish."
    if spec.station and spec.station not in stations:
        return f"Requires {registry.structures[spec.station].name} to finish."
    return ""


def work_clock(sim, name, advance):
    """Only actual minutes worked count. Walking away and sleeping grant nothing."""
    job = sim.state.player_unfinished_crafts[name]
    vitals = sim.entities.get(sim.player_id,Vitals)
    hp, serial = vitals.hp, getattr(sim,"_damage_serial",0)

    def step(minutes):
        remaining = min(minutes,job["total"]-job["spent"])
        while remaining > 0:
            if (vitals.hp < hp or vitals.hp <= 0 or getattr(sim,"_damage_serial",0) != serial
                    or sim.combat_active() or sim.state.player_unfinished_crafts.get(name) is not job):
                return False
            chunk = min(remaining,15)
            from . import metabolism
            metabolism.exert(sim.state,chunk)
            advance(chunk)
            job["spent"] += chunk
            remaining -= chunk
        return True
    return step


def settle(sim, name, result):
    job = sim.state.player_unfinished_crafts.get(name)
    if not job or sim.entities.get(sim.player_id,Vitals).hp <= 0:
        return
    if job["spent"] < job["total"]:
        sim._message(label(sim.registry,name,job) + ". Resume from crafting.")
        return
    inv = sim.entities.get(sim.player_id,Inventory)
    ok, message, _ = sim.crafting.finish_project(
        name, inv, sim.clock.minute, received=PackReceipt(result.events, sim.player_id, sim.player_pos))
    if ok:
        from . import skills, workshop_perks, fieldcraft
        result.work_completed = True
        if job.get("queued"):
            # A paused first order can also be finished from Pack or Recipes.
            queue = sim.state.player_work_queue
            if queue and queue[0]["kind"]=="craft" and queue[0]["id"]==name:
                from .work_queue import consume_first
                consume_first(queue)
                result.queue_consumed=True
        if job["choices"]:
            skills.practice(sim,"crafting",5)
        else:
            recipe = sim.registry.recipes[name]
            level = fieldcraft.practice(sim.state,recipe.skill,4*job["batches"])
            if level:
                message += " " + level
            skills.finish_recipe(sim,recipe,job["batches"])
            workshop_perks.after_order(sim,recipe)
    # Give each titled piece its own entry, even in a mixed batch or a resumed job.
    messages = message.splitlines()
    for line in messages:
        sim._message(line)
    if ok:
        result.chat_reply = '\n'.join(line for line in messages if line.startswith(CRAFT_NOTICE))


def abandon_on_death(state):
    """Retire unfinished work along with the deceased's non-transferable orders."""
    owners = {owner(name) for name in state.player_unfinished_crafts}
    if owners:
        for holder in owners:
            state.meal_grades.pop(holder, None)
        for batch in tuple(state.metal_batches.values()):
            if batch.owner in owners:
                state.metal_batches.pop(batch.uid)
        for artifact in state.artifacts.values():
            if artifact.owner in owners:
                forget(state, artifact)
                artifact.owner = "consumed"
        state.player_unfinished_crafts.clear()
