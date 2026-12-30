"""Legal decisions, social effects, legends and historical roll-ups."""
from copy import copy
from unittest.mock import patch

from worldseed.systems import social_actions
from worldseed.systems.dialogue import DialogueSystem
from worldseed.systems.history import DAYS_PER_YEAR


def bind_public(scope, sim, request):
    if getattr(sim, "law", None):
        _law(scope, sim.law, request)
    if getattr(sim, "history", None):
        _history(scope, sim.history, request)
    _social(scope, sim, request)


def _law(scope, law, request):
    original = law._watch
    charge = law._charge

    def watch():
        towns = law.state.settlements
        if not towns:
            return ()
        indices = {}
        rows = []
        for i, town in enumerate(towns.values()):
            indices[town.uid] = i
            rows.extend((town.food_stress, town.law.get("theft", 30), town.law.get("assault", 30)))
        rows.extend(indices[n.settlement_id] for n in law.state.npcs.values()
                    if n.alive and n.occupation == "guard" and n.settlement_id in indices)
        count = len(towns)

        def valid(v):
            return (min(v[::4]) >= 0 and sum(v[::4]) == len(rows) - count*3 and min(v[1::4]) >= 0
                    and max(v[2::4]) <= 95 and max(v[3::4]) <= 95)

        reply = request(15, (count,), rows, 4*count, valid, lambda: (x for town in original() for x in town),
                        supported=count == len(indices) <= 20000)
        return original() if reply is None else (reply[i:i+4] for i in range(0, len(reply), 4))

    def fine(theft, law, value):
        row = (int(theft), law, value)
        reply = request(16, (), row, 2, lambda v: v[0] >= 1 and 5 <= v[1] <= 45,
                        lambda: charge(theft, law, value), supported=law <= 1000 and value >= 0)
        return charge(theft, law, value) if reply is None else reply

    scope.enter_context(patch.object(law, "_watch", watch))
    scope.enter_context(patch.object(law, "_charge", fine))


def _social(scope, sim, request):
    session = sim
    original = DialogueSystem._relationship
    local_standing = DialogueSystem.settlement_standing
    pressure = social_actions.pressure

    def relationship(system, rel, option, spent):
        def reference():
            return original(system, rel, option, spent)

        if system.state is not sim.state:
            return reference()
        row = (int(rel.get("trust", 0)), int(rel.get("affection", 0)), int(rel.get("familiarity", 0)),
               option.trust_delta, option.affection_delta, option.familiarity_delta)
        reply = request(17, (int(spent),), row, 6, lambda v: (
            -100 <= v[0] <= 100 and -100 <= v[1] <= 100 and 0 <= v[2] <= 100
            and v[3] in (0, 1) and v[4] in (0, 1) and not (spent and v[4])), reference)
        return reference() if reply is None else reply

    def standing(state, settlement_id):
        if state is not sim.state:
            return local_standing(state, settlement_id)
        rows = []
        for uid in getattr(state, "introduced_npcs", ())[-128:]:
            actor = state.npcs.get(uid)
            if actor is None or not actor.alive or actor.settlement_id != settlement_id:
                continue
            rel = actor.relationships.get("player", {})
            rows.extend((int(rel.get("familiarity", 0)), int(rel.get("trust", 0)), int(rel.get("affection", 0))))
        if not rows:
            return 0
        reply = request(18, (), rows, 1, lambda v: -100 <= v[0] <= 100,
                        lambda: (local_standing(state, settlement_id),),
                        supported=min(rows) >= -100 and max(rows) <= 100)
        return local_standing(state, settlement_id) if reply is None else reply[0]

    def intimidate(sim, npc, rel):
        if sim is not session:
            return pressure(sim, npc, rel)
        state = sim.state
        armed = bool(state.player_readied_weapon)
        tests = (not 6 <= sim.clock.minute // 60 % 24 < 18, npc.occupation == "guard", npc.hp < 100,
                 npc.wealth >= 20, rel.get("fear", 0) > 0, state.player_crime_heat.get(npc.settlement_id, 0) > 0,
                 npc.occupation == "merchant", armed, npc.wealth >= 50)
        flags = sum(1 << i for i, active in enumerate(tests) if active)
        tags = ("armed" if armed else "bare", "party" if state.player_party else "alone", "night", "guard",
                "hurt", "wealth", "fear", "bluff", "coin", "shop", "night_coin", "armed_coin", "rich",
                "dread", "panic", "discipline")
        ranks = [social_actions.power(state, "intimidation", tag) for tag in tags]
        if npc.equipment.get("hand"):
            ranks[14] = 0
        reply = request(19, (flags,), ranks, 3, lambda v: v[0] >= 0 and v[1] >= 8 and v[2] >= 35,
                        lambda: pressure(sim, npc, rel))
        return pressure(sim, npc, rel) if reply is None else reply

    scope.enter_context(patch.object(DialogueSystem, "_relationship", relationship))
    scope.enter_context(patch.object(DialogueSystem, "settlement_standing", staticmethod(standing)))
    scope.enter_context(patch.object(social_actions, "pressure", intimidate))


def _history(scope, system, request):
    original = system.legends
    archive = system._archive_events

    def legends():
        events = system.state.history
        if not events:
            return []
        rows = [event.salience for event in events]

        def valid(v):
            if v[0] != min(50, sum(score >= 60 for score in rows)):
                return False
            indices = v[1:1+v[0]]
            return (len(set(indices)) == len(indices) and all(0 <= i < len(rows) and rows[i] >= 60 for i in indices)
                    and all((-rows[i], i) < (-rows[j], j) for i, j in zip(indices, indices[1:])))

        def selected(v):
            return [events[i] for i in v[1:1+v[0]]]

        reply = request(20, (), rows, 51, valid, original, project=selected)
        return original() if reply is None else selected(reply)

    def compact(events):
        if not events:
            return
        live = system.state.history_archive
        keys, groups, records = {}, [], []
        # Rank time by chronology so even centuries-old saves fit the i32 ABI.
        times = {e.minute for e in events}
        for e in events:
            year = e.minute // (1440 * DAYS_PER_YEAR) + 1
            key = f"Y{year}:{e.event_type}"
            if key not in keys:
                keys[key] = len(keys)
                base = live.get(key, {"year": year, "event_type": e.event_type, "sample": ""})
                first = int(base.get("first_minute", e.minute))
                last = int(base.get("last_minute", e.minute))
                times.update((first, last))
                groups.append((base, first, last))
            records.append(keys[key])
        minutes = sorted(times)
        ranks = {t: i for i, t in enumerate(minutes)}
        rows = [v for base, first, last in groups for v in (
            ranks[first], ranks[last], int(base.get("max_salience", 0)), int(bool(base.get("sample"))))]
        rows.extend(v for group, e in zip(records, events)
                    for v in (group, ranks[e.minute], e.salience, int(bool(e.summary))))

        def reference():
            shadow = copy(system)
            shadow.state = copy(system.state)
            shadow.state.history_archive = {key: live[key].copy() for key in keys if key in live}
            archive.__func__(shadow, events)
            return shadow.state.history_archive

        def valid(v):
            if sum(v[::5]) != len(events):
                return False
            for k in range(0, len(v), 5):
                count, first, last, peak, sample = v[k:k+5]
                if not (count > 0 and 0 <= first <= last < len(minutes) and peak >= rows[4*(k//5)+2]
                        and (sample == -1 or 0 <= sample < len(events) and records[sample] == k//5)):
                    return False
            return True

        def updated(v):
            result = {}
            for key, g in keys.items():
                base = groups[g][0]
                count, first, last, peak, sample = v[5*g:5*g+5]
                row = dict(base, count=int(base.get("count", 0)) + count, first_minute=minutes[first],
                           last_minute=minutes[last], max_salience=peak)
                if sample >= 0:
                    row["sample"] = events[sample].summary[:180]
                result[key] = row
            return result

        reply = request(21, (len(groups),), rows, 5*len(groups), valid, reference,
                        supported=len(groups) <= 6000, project=updated)
        if reply is None:
            return archive(events)
        for key, row in updated(reply).items():
            live.setdefault(key, {}).update(row)

    scope.enter_context(patch.object(system, "legends", legends))
    scope.enter_context(patch.object(system, "_archive_events", compact))
