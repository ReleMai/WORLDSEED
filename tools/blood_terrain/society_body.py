"""Live survival, resident digestion and combat calculations."""
from __future__ import annotations

from copy import copy
from itertools import islice
from operator import itemgetter
from types import SimpleNamespace
from unittest.mock import patch

from tools.blood_terrain.worker import RESIDENT_WINDOW, RESIDENT_WORDS
from worldseed.systems import combat_perks, metabolism, npc_metabolism, trauma
from worldseed.systems.talents import power


_BODY = ("stomach_ml", "energy", "protein", "carbs", "fat", "vitamins", "minerals", "electrolytes",
         "lean_g", "fat_g", "effort", "last_burn", "last_absorbed", "digest_calories", "digest_protein",
         "digest_carbs", "digest_fat", "digest_vitamins", "digest_minerals", "digest_electrolytes")
_MOTION = dict(flee=1, herd_flee=1, wounded_flee=1, flank=1, disengage=1, charge=2,
               staggered=3, pursue=4, regroup=4, defend=5, alert=6, display=6)
_TISSUE = ("skin", "muscle", "bone", "organ")
_KIND = {"pierce": 1, "cut": 2, "bite": 3}
_body_values = itemgetter(*_BODY)


def _pack(body, actor, health=None):
    values = _body_values(body)
    if actor is not None:
        return (*values, actor.thirst, health.stamina if health else body["stamina"], actor.rest)
    if health is not None:
        return (*values, health.thirst, health.stamina, 0)
    return (*values, 0, 0, 0)


def _supported(rows):
    return (min(rows) >= 0 and rows[0] <= 1800 and 35000 <= rows[8] <= 80000
            and 2000 <= rows[9] <= 60000 and rows[10] <= 3000)


def _valid(action, rows, v):
    if (not metabolism.valid(dict(zip(_BODY, v))) or min(v[20:]) < 0
            or v[20] > max(rows[20], 100) or v[21] > rows[21] or v[22] > 100):
        return False
    if action == 1:
        return v[13:20] == rows[13:20] and v[0] == rows[0] and v[12] == rows[12]
    return (v[0] == max(0, rows[0] - (90 if action == 0 else 540))
            and v[12] + v[13] == rows[13]
            and all(v[i] <= rows[i] for i in range(14, 20)))


def bind_body(scope, sim, request):
    if getattr(sim, "combat", None):
        _combat(scope, sim.combat, request)
        _wounds(scope, sim.combat, request)
    state = sim.state
    digest = metabolism.digest
    spend = metabolism.spend_hour
    resident = npc_metabolism._hourly_balance
    pending = {}

    def project(actors, households, minute):
        # Project arithmetic only. Other residents' decisions can change a later
        # actor's inputs, so consumption rechecks the entire row at its own turn.
        unique = {}
        hour = minute // 60
        for npc in actors:
            if (not npc.alive or not npc.settlement_id or npc.migration_uid
                    or state.npcs.get(npc.uid) is not npc or not households.manages_meals(npc)):
                continue
            body = npc.metabolism.copy() if npc.metabolism else npc_metabolism.initial()
            if hour <= body["last_hour"]:
                continue
            npc_metabolism._prepare_hour(npc, body, hour)
            row = _pack(body, npc)
            if _supported(row):
                unique.setdefault(row, (npc, body))
        if not unique:
            return

        def reference():
            for npc, body in unique.values():
                shadow = copy(npc)
                health = resident(shadow, body, minute)
                yield from _pack(body, shadow, health)

        def valid(values):
            return all(_valid(2, row, values[i:i+RESIDENT_WORDS])
                       for i,row in zip(range(0,len(values),RESIDENT_WORDS), unique))

        rows = tuple(v for row in unique for v in row)
        header = (2, int(minute % 120 == 0), 0, len(unique))
        reply = request(0, header, rows, len(rows), valid, reference)
        for i, row in zip(range(0,len(rows),RESIDENT_WORDS), unique):
            pending[minute,row] = None if reply is None else reply[i:i+RESIDENT_WORDS]

    def candidates(actors, households, minute):
        actors = iter(actors)
        while chunk := tuple(islice(actors, RESIDENT_WINDOW)):
            project(chunk, households, minute)
            try:
                yield from chunk
            finally:
                pending.clear()

    def energy(action, body, minute=0, drift=0, *, vitals=None, npc=None):
        def reference():
            shadow = body.copy()
            actor = copy(npc)
            health = copy(vitals)
            if action == 0:
                digest(shadow)
            elif action == 1:
                spend(shadow, health, minute, drift)
            else:
                health = resident(actor, shadow, minute)
            return _pack(shadow, actor, health)

        rows = _pack(body, npc, vitals)
        if action == 2 and (minute,rows) in pending:
            return pending[minute,rows]
        header = (action, int(minute % 120 == 0), drift)
        return request(0, header, rows, RESIDENT_WORDS, lambda v: _valid(action, rows, v),
                       reference, supported=_supported(rows))

    def absorb(body):
        if body is not state.player_metabolism or not body["stomach_ml"]:
            return digest(body)
        reply = energy(0, body)
        if reply is None:
            return digest(body)
        body.update(zip(_BODY, reply))

    def hourly(body, vitals, minute, drift):
        if body is not state.player_metabolism:
            return spend(body, vitals, minute, drift)
        reply = energy(1, body, minute, drift, vitals=vitals)
        if reply is None:
            return spend(body, vitals, minute, drift)
        body.update(zip(_BODY, reply))
        vitals.thirst, vitals.stamina = reply[20:22]

    def balance(npc, body, minute):
        if state.npcs.get(npc.uid) is not npc:
            return resident(npc, body, minute)
        reply = energy(2, body, minute, npc=npc)
        if reply is None:
            return resident(npc, body, minute)
        body.update(zip(_BODY, reply))
        npc.thirst, stamina, npc.rest = reply[20:]
        return SimpleNamespace(thirst=npc.thirst, stamina=stamina)

    scope.enter_context(patch.object(metabolism, "digest", absorb))
    scope.enter_context(patch.object(metabolism, "spend_hour", hourly))
    scope.enter_context(patch.object(npc_metabolism, "_hourly_balance", balance))
    scope.enter_context(patch.object(npc_metabolism, "hourly_residents", candidates))


def _combat(scope, combat, request):
    melee_chance = combat.melee_hit_chance
    ranged_chance = combat.ranged_hit_chance
    advance = combat._advance_bleeding

    def chance(ranged, weapon, distance, attribute, skill, stamina, behavior, accuracy, zone, mods, reference):
        handling = weapon.accuracy if weapon is not None else 0
        if mods:
            handling += combat_perks.accuracy_bonus(mods, stamina)
        row = (distance, attribute, skill, stamina, handling, accuracy, _MOTION.get(behavior, 0), zone,
               combat.arm_injury_penalty(), mods["feint"] if mods else 0)
        lower = 5 if ranged else 18
        output = request(1, (int(ranged),), row, 1, lambda v: lower <= v[0] <= 97,
                         lambda: (reference(),), supported=not ranged or accuracy >= 0)
        return reference() if output is None else output[0]

    def melee(weapon, distance, agility, melee, stamina, target_behavior="calm", mode="standard", *, mods=None):
        profile = combat.melee_mode_profile(weapon, mode)
        return chance(False, weapon, distance, agility, melee, stamina, target_behavior, int(profile["accuracy"]),
                      0, mods, lambda: melee_chance(weapon, distance, agility, melee, stamina, target_behavior,
                                                    mode, mods=mods))

    def ranged(weapon, distance, perception, hunting, zone="center", aim_quality=0, stamina=100,
               target_behavior="calm", *, mods=None):
        if weapon is None:
            return ranged_chance(weapon, distance, perception, hunting, zone, aim_quality, stamina,
                                 target_behavior, mods=mods)
        index = combat.AIM_ZONES.index(zone) if zone in combat.AIM_ZONES else 0
        return chance(True, weapon, distance, perception, hunting, stamina, target_behavior, aim_quality, index,
                      mods, lambda: ranged_chance(weapon, distance, perception, hunting, zone, aim_quality,
                                                  stamina, target_behavior, mods=mods))

    def bleeding(wounds, vitals, minutes):
        if minutes <= 0:
            return
        header = minutes, vitals.blood, vitals.hp, vitals.pain
        rows = [v for w in wounds for v in (int(w["bleeding"]), int(w.get("severity", 0)))]

        def reference():
            copied = [w.copy() for w in wounds]
            health = copy(vitals)
            advance(copied, health, minutes)
            return (health.blood, health.hp, health.pain, *(w["bleeding"] for w in copied))

        def valid(v):
            return (0 <= v[0] <= vitals.blood and 0 <= v[1] <= vitals.hp and vitals.pain <= v[2] <= 100
                    and all(remaining == (start if severity >= 70 else max(0, start - minutes))
                            for remaining, start, severity in zip(v[3:], rows[::2], rows[1::2])))

        result = request(2, header, rows, 3 + len(wounds), valid, reference, supported=(
            len(wounds) <= 256 and min(header) >= 0 and vitals.pain <= 100 and max(rows[::2]) <= 1000
            and len({id(w) for w in wounds}) == len(wounds)))
        if result is None:
            return advance(wounds, vitals, minutes)
        vitals.blood, vitals.hp, vitals.pain = result[:3]
        for wound, value in zip(wounds, result[3:]):
            if int(wound.get("severity", 0)) < 70:
                wound["bleeding"] = value

    scope.enter_context(patch.object(combat, "melee_hit_chance", melee))
    scope.enter_context(patch.object(combat, "ranged_hit_chance", ranged))
    scope.enter_context(patch.object(combat, "_advance_bleeding", bleeding))


def _wounds(scope, combat, request):
    incoming = combat._player_impact
    outgoing = combat._creature_impact

    def injury(v):
        return v[0], v[1], _TISSUE[v[2]], *v[3:]

    def player(raw, armor, part, damage_type, bleeding_bonus, fracture_chance, controlled):
        def reference():
            return incoming(raw, armor, part, damage_type, bleeding_bonus, fracture_chance, controlled)

        def valid(v):
            return (min(v) >= 0 and v[0] > 0 and v[0] + v[1] == raw and v[2] < 4 and v[5] <= 100
                    and (not controlled or v[3] == 0) and v[4] <= max(0, fracture_chance))

        row = (raw, armor, _KIND.get(damage_type, 0), int(part in trauma.ORGANS), int(bleeding_bonus),
               fracture_chance, int(bool(controlled)), power(combat.state, "evasion", "roll"),
               power(combat.state, "evasion", "breakfall"))
        reply = request(10, (), row, 6, valid, reference, supported=raw >= 1 and armor >= 0, project=injury)
        return reference() if reply is None else injury(reply)

    def creature(hp, damage, part, dtype, mode, penetration_bonus, bleeding_bonus, controlled):
        def reference():
            return outgoing(hp, damage, part, dtype, mode, penetration_bonus, bleeding_bonus, controlled)

        def valid(v):
            return (0 <= v[2] < 4 and 0 <= v[4] <= 100 and
                    (v[0] == damage if not controlled else
                     0 <= v[0] <= max(0, hp-1) and v[3] == 0 and v[2] != 3))

        organ = combat._anatomy_zone(part) in ("head", "neck", "torso")
        row = (hp, damage, _KIND.get(dtype, 0), int(organ), int(mode == "thrust"),
               penetration_bonus, bleeding_bonus, int(bool(controlled)))
        reply = request(11, (), row, 5, valid, reference, supported=damage >= 0, project=injury)
        return reference() if reply is None else injury(reply)

    scope.enter_context(patch.object(combat, "_player_impact", player))
    scope.enter_context(patch.object(combat, "_creature_impact", creature))
