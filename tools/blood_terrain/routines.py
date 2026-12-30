"""Numeric choices for one ordered tick, discarded on any input change."""
from array import array
from copy import copy


_PRODUCTIVE = {name: i for i, name in enumerate(
    ("work", "eat", "heal", "learn", "steal", "guard", "territory_guard"), 1)}


def _clock_row(system, task, action, minute):
    code = _PRODUCTIVE.get(action, 0) if task.get("kind") == "perform" else 0
    duration = task.get("duration_minutes", system.ROUTINE_MINUTES.get(action, 15))
    start = task.get("started_minute", minute)
    end = task.get("complete_minute", -1)
    if (type(start) is not int or type(duration) is not int or type(end) is not int
            or not 0 <= start < 2**31 or not -2**31 <= duration < 2**31
            or not -1 <= end < 2**31):
        return None
    if end == -1 and ("complete_minute" in task or start + max(60, duration) >= 2**31):
        return None
    return code, duration, start, end


class TickDecisions:
    def __init__(self, system, client, stats, verify):
        self.system, self.client, self.stats, self.verify = system, client, stats, verify
        self.clock = system._routine_clock
        self.choose = system.select_utility_goal
        self.indexed = system._indexed_tick_npcs
        self.goals = {}
        self.clocks = {}
        stats.update(groups=0, grouped_goals=0, deadlines=0, invalidated=0)

    def prepare(self, actors, minute, utility_row, labels, validate):
        system = self.system
        if minute is None:
            minute = system.state.clock_minute
        if type(minute) is not int or not 0 <= minute < 2**31 or len(actors) > 4096:
            return
        goals, clocks = [], []
        for npc in actors:
            if not npc.alive or system._inside(npc):
                continue
            town = system.state.settlements.get(npc.settlement_id)
            if town is None:
                continue
            if not npc.tasks:
                row = utility_row(system, npc, town, minute)
                if row is not None:
                    goals.append((npc, town, row))
            elif system._timed_routine(npc.tasks[0]):
                task = npc.tasks[0]
                action = ("socialize" if task.get("kind") == "social" else
                          str(task.get("action", task.get("reason", "wait"))))
                row = _clock_row(system, task, action, minute)
                if row is not None:
                    clocks.append((task, action, row))

        if not goals and not clocks:
            return
        rows = array("i")
        for group in (goals, clocks):
            for _, _, row in group:
                rows.extend(row)
        header = array("i", [2, len(goals), len(clocks), minute])
        size = 2 * (len(goals) + len(clocks))
        result, ns = self.client.simulation("ws_decisions_v1", header, rows, size)
        if len(result) != size:
            raise ValueError("incomplete decision group")
        for i, (npc, town, row) in enumerate(goals):
            index, value = result[2*i:2*i+2]
            validate(row, index, value)
            if self.verify and self.choose(copy(npc), town, minute) != (labels[index], value):
                raise AssertionError(f"utility mismatch for {npc.uid} at {minute}")
            self.goals[id(npc)] = row, (index, value)
        for i, (task, action, row) in enumerate(clocks, len(goals)):
            end, ready = result[2*i:2*i+2]
            # A malformed worker must never waive a production duration.
            expected_end = row[3] if row[3] >= 0 else row[2] + max(60 if row[0] else 5, row[1])
            if end != expected_end or ready != int(minute >= end):
                raise ValueError("invalid task deadline")
            answer = row[2], end, bool(ready)
            if self.verify and self.clock(task, action, minute) != answer:
                raise AssertionError(f"routine mismatch for {action} at {minute}")
            self.clocks[id(task)] = minute, row, answer
        self.stats["groups"] += 1
        self.stats["batches"] += 1
        self.stats["verified"] += int(self.verify)
        self.stats["dll_ns"] += ns

    def deadline(self, task, action, minute):
        cached = self.clocks.pop(id(task), None)
        if cached is not None:
            if minute == cached[0] and _clock_row(self.system, task, action, minute) == cached[1]:
                self.stats["deadlines"] += 1
                return cached[2]
            self.stats["invalidated"] += 1
        return self.clock(task, action, minute)

    def clear(self):
        self.goals.clear()
        self.clocks.clear()
