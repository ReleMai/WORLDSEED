"""Workbench controls for pending orders and explicitly resumed work."""
from __future__ import annotations

from worldseed.sim.commands import WorkQueueCommand
from worldseed.systems.work_queue import low_reserves, name, units
from worldseed.ui.session import NavigationStack, RouteState


def reserve_warning(low):
    from worldseed.systems.food import CRITICAL_RESERVE_MAX
    if not low:
        return ""
    level = "Danger" if min(low.values()) <= CRITICAL_RESERVE_MAX else "Low reserves"
    return level + " · " + " · ".join(f"{label} {amount}%" for label, amount in low.items())


def controls(term, panel, data, rows, selected, *, salvage=False):
    key = data.get("selected_key")
    if key is None and 0 <= selected < len(rows):
        key = getattr(rows[selected], "key", "")
    recipe = (data.get("recipes") or {}).get(key) or {}
    count = recipe.get("batches", 1)
    usable = recipe.get("ready", False) and not recipe.get("project") and not recipe.get("wheel")
    if salvage:
        preview = (data.get("previews") or {}).get(key) or {}
        usable = preview.get("quick_can_start", False)
    pending = data.get("queue_units", 0)
    paused = pending and getattr(term, "_queue_paused", False)
    buttons = (("add", f"+ Queue ×{count}", usable, 104),
               ("list", f"Jobs {pending}", bool(pending), 74),
               ("run", "Resume" if paused else "Run", pending and not data.get("active_session"), 77))
    # Reserve a toolbar inside the order panel, leaving the title bar free.
    left = panel.x + 9
    width = panel.width - 30
    y = panel.y
    panel.y += 37
    panel.height -= 37
    for action, label, enabled, size in buttons:
        rect = term.pg.Rect(left, y+7, width*size//255, 27)
        term._button(rect, label, "UI_ACTION:queue:" + action,
                     prominent=action == "run" and enabled, enabled=enabled)
        if rect.collidepoint(term._last_mouse):
            tip = {"add": "Queue one salvage" if salvage else "Queue selected batches, one at a time",
                   "list": "Review or remove orders",
                   "run": "Run in order · Esc pauses after this unit"}[action]
            term._crafting_tab_tooltip = (tip, term.pg.Rect(left, rect.bottom + 5,
                                                          term.small_font.size(tip)[0]+20, 25))
        left = rect.right + 6


def _review(sim, term, route):
    from worldseed.app import _stack_menu
    nav = NavigationStack(route)
    nav.push(RouteState("queued-work", "WORK QUEUE"))
    message = ""
    while sim.state.player_work_queue:
        rows = [("back", "Back to workbench")]
        for i, job in enumerate(sim.state.player_work_queue):
            verb = "Salvage" if job["kind"] == "salvage" else "Craft"
            preference = " · " + job["preference"] if job["preference"] != "auto" else ""
            rows.append((str(i), f"Remove {i+1} · {verb} {name(sim, job)} ×{job['count']}{preference}"))
        key = _stack_menu(term, nav, rows, subtitle=message or "Top job first. Supplies checked before each unit.")
        if not key or not key.isdecimal():
            break
        message = sim.execute(WorkQueueCommand(sim.player_id, "remove", index=int(key))).queue_notice
    return message


def handle(sim, term, route, choice, source, recipe=None, preference="auto", *, salvage=False):
    mode = choice.rsplit(":", 1)[-1]
    if mode == "list":
        return _review(sim, term, route)
    if mode == "add":
        if not salvage and not recipe:
            return "Select a learned recipe."
        if not sim.state.player_work_queue:
            term._queue_paused = False
            term._queue_warning = None
        count = (recipe or {}).get("batches", 1)
        command = WorkQueueCommand(sim.player_id, "add", "salvage" if salvage else "craft",
                                   source, count, preference)
        return sim.execute(command).queue_notice
    if mode != "run" or not sim.state.player_work_queue:
        return "Queue a job first."
    return _run(sim, term)


def _run(sim, term):
    """Each unit goes through the normal clock, inputs, tools, skill and danger checks."""
    from worldseed.systems.food import CRITICAL_RESERVE_MAX
    queue = sim.state.player_work_queue
    total = units(queue)
    term._pause_after_job = False
    acknowledged = getattr(term, "_queue_warning", None) or set()
    term._queue_warning = None
    try:
        for index in range(1, total+1):
            low = low_reserves(sim)
            risks = {(stat, amount <= CRITICAL_RESERVE_MAX) for stat, amount in low.items()}
            if risks - acknowledged:
                term._queue_warning = risks
                return reserve_warning(low) + " · Refill or choose Resume."
            term._running_job = (index, total, name(sim, queue[0]))
            result = sim.execute(WorkQueueCommand(sim.player_id, "step"))
            if result.queue_notice:
                warning = reserve_warning(low_reserves(sim))
                return result.queue_notice + (" " + warning if warning else "")
            if term._pause_after_job:
                return f"Paused · {units(queue)} units left. Choose Resume when ready."
        return "Queue complete."
    finally:
        term._queue_paused = bool(queue)
        term._running_job = None
        term._pause_after_job = False
