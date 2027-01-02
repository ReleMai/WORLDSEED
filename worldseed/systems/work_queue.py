"""Pending work is intent, never a second inventory or an offline production ledger."""
from __future__ import annotations

from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import CraftCommand, QuickSalvageCommand
from .crafting_variants import PREFERENCES

MAX_ORDERS = 24
MAX_UNITS = 60


def units(queue):
    return sum(job["count"] for job in queue)


def valid_queue(queue):
    if not isinstance(queue, list) or len(queue) > MAX_ORDERS:
        return False
    for job in queue:
        if not isinstance(job, dict) or set(job) != {"kind", "id", "count", "preference"}:
            return False
        key = job["id"]
        if (not isinstance(key, str) or not 3 <= len(key) <= 160
                or not all(key.partition(":")[::2]) or not key.isprintable()
                or job["kind"] not in ("craft", "salvage")
                or type(job["count"]) is not int or not 1 <= job["count"] <= 10
                or job["preference"] not in PREFERENCES
                or job["kind"] == "salvage" and job["preference"] != "auto"):
            return False
    return units(queue) <= MAX_UNITS


def name(sim, job):
    catalog = sim.registry.recipes if job["kind"] == "craft" else sim.registry.items
    return getattr(catalog.get(job["id"]), "name", "Unavailable content")


def low_reserves(sim):
    from worldseed.systems.food import REST_RESERVE_MINIMUM
    vitals = sim.entities.get(sim.player_id, Vitals)
    return {label: max(0, 100 - spent) for label, spent in
            (("Food", vitals.hunger), ("Water", vitals.thirst)) if 100 - spent < REST_RESERVE_MINIMUM}


def _blocker(sim, job):
    from .pottery import POT_RECIPES, MANUAL
    if job["kind"] == "craft" and job["id"] in POT_RECIPES:
        return MANUAL
    inv = sim.entities.get(sim.player_id, Inventory)
    if sim.state.player_salvage_session:
        return "Finish your active salvage first."
    if job["kind"] == "craft" and job["id"] in sim.state.player_unfinished_crafts:
        from .craft_projects import resume_blocker
        return resume_blocker(sim.crafting,job["id"],sim.state.player_unfinished_crafts[job["id"]],
                              inv,sim._player_station_ids())
    if job["kind"] == "salvage":
        ok, reason = sim.salvaging.can_quick(job["id"], inv)
    else:
        ok, reason = sim.crafting.can_craft(job["id"], inv, sim._player_station_ids(),
                                           preference=job["preference"])
    return "" if ok else reason


def consume_first(queue):
    queue[0]["count"] -= 1
    if not queue[0]["count"]:
        queue.pop(0)


def handle_queue(sim, command, result):
    """Edit freely, or run exactly one standard action and return control to the caller.

    A nonempty notice always ends a run. Only unstarted units survive a save.
    """
    if type(command.actor) is not int or command.actor != sim.player_id:
        return "Only the player may manage this queue."
    queue = sim.state.player_work_queue
    if command.operation == "add":
        job = dict(kind=command.kind, id=command.source_id, count=command.count,
                   preference=command.preference)
        if not valid_queue([job]):
            return "Select a valid order."
        if not valid_queue(queue + [job]):
            return f"Queue limit reached · {MAX_ORDERS} orders or {MAX_UNITS} units."
        reason = _blocker(sim, job)
        if reason:
            return reason
        queue.append(job)
        return f"Queued {name(sim, job)} ×{job['count']}. Materials are used at start."
    if command.operation == "remove":
        if type(command.index) is not int or not 0 <= command.index < len(queue):
            return "Select an order to remove."
        job = queue.pop(command.index)
        if command.index==0 and job["kind"]=="craft":
            sim.state.player_unfinished_crafts.get(job["id"],{}).pop("queued",None)
        return f"Removed {name(sim, job)} ×{job['count']}."
    if command.operation != "step" or not queue:
        return "Select an order first."
    if sim.combat_active():
        return "Paused · Resolve the threat first."
    job = queue[0]
    reason = _blocker(sim, job)
    if reason:
        return "Paused · " + reason
    vitals = sim.entities.get(sim.player_id, Vitals)
    hp = vitals.hp
    serial = getattr(sim, "_damage_serial", 0)
    action = (CraftCommand(command.actor, job["id"], job["preference"])
              if job["kind"] == "craft" else QuickSalvageCommand(command.actor, job["id"]))
    tick = sim.execute(action)
    if not tick.work_completed:
        if tick.work_project in sim.state.player_unfinished_crafts:
            sim.state.player_unfinished_crafts[tick.work_project]["queued"]=True
        return "Paused · " + (sim.log[-1].message if sim.log else "Work interrupted.")
    result.work_completed = True
    if tick.chat_reply:
        result.chat_reply = tick.chat_reply
    result.events.extend(tick.events)
    if not tick.queue_consumed:
        if not queue:  # Death ended this character's orders.
            return "Work ended."
        consume_first(queue)
    if hp > vitals.hp or serial != getattr(sim, "_damage_serial", 0):
        return ("Paused" if queue else "Queue complete") + " · You took damage."
    if queue and sim.combat_active():
        return "Paused · A threat is nearby."
    return "" if queue else "Queue complete."
