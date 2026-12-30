"""Batch only independent parts of the local hunt. Never speculate animal moves."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from copy import copy
from unittest.mock import patch

from worldseed.core.rng import hash_u64


_ROLES = ("", "anchor", "flank_left", "flank_right")
_STEPS = {
    "flee": 1, "wounded_flee": 1, "disengage": 2, "herd_flee": 3, "regroup": 4,
    "flank": 5, "charge": 6, "seeking_water": 7, "seeking_food": 7,
    "return_home": 7, "retreat_home": 8,
}


@contextmanager
def wildlife_batches(native, hunting):
    prepare = hunting._prepare_animals
    score = hunting._step_scores
    home = hunting._home_site
    # A recurring relative geometry can reuse its numeric scores. Neither
    # terrain probes nor the turn-specific RNG ties are ever cached here.
    steps = OrderedDict()

    def animals(local, turn, minute):
        groups = {}
        for c in local:
            groups.setdefault((c.species_id, c.cohort_key or "local"), []).append(c)
        rows, members = [], []
        for group, ((sid, _), residents) in enumerate(groups.items()):
            sp = hunting.registry.species.get(sid)
            if sp is None:
                continue
            mode = cohesion = 0
            if sp.combat_style == "pack_predator" and sp.pack_coordination > 0:
                mode = 1
                residents.sort(key=lambda c: (hash_u64(hunting.seed, "pack-role", sid, c.uid), c.uid))
            elif sp.combat_style in ("prey", "herd_prey") and sp.herd_cohesion > 0:
                mode, cohesion = 2, sp.herd_cohesion
            for c in residents:
                previous = int(c.last_need_minute)
                elapsed = max(0, minute - previous) if previous >= 0 else 0
                roll = (hash_u64(hunting.seed, "animal-scat", c.uid, minute // 60) % 100
                        if elapsed and previous // 60 < minute // 60 else 100)
                rows.extend((group, mode, cohesion, c.panic, c.alertness if c.last_threat_turn >= turn - 1 else 0,
                             c.hunger, c.thirst, min(elapsed, 180), roll, sp.mass_kg))
                members.append(c)
        if not members:
            return {}
        if min(rows) < 0 or max(rows) > 1_000_000 or max(rows[2::10]) > 1000:
            native.fallback()
            return prepare(local, turn, minute)
        values = native.run("wildlife", (11,), rows, len(members) * 5)
        if values is None:
            return prepare(local, turn, minute)
        changes = []
        for i, c in enumerate(members):
            role, panic, hunger, thirst, sign = values[5*i:5*i+5]
            changes.append((_ROLES[role] if role else c.pack_role, panic, hunger, thirst, sign))
        if native.verify:
            shadow = [copy(c) for c in members]
            prepare(shadow, turn, minute)
            expected = [(c.pack_role, c.panic, *hunting._need_change(c, hunting.registry.species[c.species_id], minute))
                        for c in shadow]
            native.check("wildlife needs and tactics", changes, expected)
        needs = {}
        for c, (role, panic, hunger, thirst, sign) in zip(members, changes):
            c.pack_role, c.panic = role, panic
            needs[c.uid] = hunger, thirst, sign
        return needs

    def movement(c, sp, player, candidates):
        mode = _STEPS.get(c.behavior, 0)
        gx, gy = hunting._group_centroid(c) if mode in (2, 3, 4) else (c.x, c.y)
        target = hunting._activity_target(c) if mode in (7, 8) else None
        tx, ty = (target.x - c.x, target.y - c.y) if target else (0, 0)
        fx, fy = (int(getattr(hunting.state, "player_facing_dx", 0)),
                  int(getattr(hunting.state, "player_facing_dy", 1))) if mode == 5 else (0, 0)
        params = (12, mode, player.x - c.x, player.y - c.y, gx - c.x, gy - c.y,
                  sp.herd_cohesion if mode == 3 else 0, fx, fy,
                  int(mode == 5 and c.pack_role == "flank_left"), tx, ty, int(target is not None))
        rows = tuple(value for pos, cover, _, _ in candidates for value in (pos.x - c.x, pos.y - c.y, cover))
        key = params, rows
        if key in steps:
            steps.move_to_end(key)
            return steps[key]
        if (max(map(abs, params)) > 1_000_000 or not 0 <= params[6] <= 1000
                or any(abs(value) > 1 for value in rows[::3] + rows[1::3])
                or not 1 <= len(candidates) <= 4 or min(rows[2::3]) < 0 or max(rows[2::3]) > 10000):
            native.fallback()
            return score(c, sp, player, candidates)
        values = native.run("movement", params, rows, len(candidates))
        if values is None:
            return score(c, sp, player, candidates)
        if native.verify:
            native.check("wildlife movement", list(values), score(c, sp, player, candidates))
        steps[key] = tuple(values)
        if len(steps) > 512:
            steps.popitem(last=False)
        return steps[key]

    def homes(kind, candidates):
        mode = 1 if kind in ("den", "burrow", "sett", "form") else 2 if kind == "nest" else 0
        rows = [v for cover, distance, forest, tie, _ in candidates for v in (cover, distance, int(forest), tie)]
        if min(rows) < 0 or max(rows[::4]) > 10000 or max(rows[1::4]) > 10000:
            native.fallback()
            return home(kind, candidates)
        values = native.run("homes", (13, mode), rows, 1)
        if values is None:
            return home(kind, candidates)
        site = candidates[values[0]][4]
        if native.verify:
            native.check("wildlife home", site, home(kind, candidates))
        return site

    with (patch.object(hunting, "_prepare_animals", animals),
          patch.object(hunting, "_step_scores", movement),
          patch.object(hunting, "_home_site", homes)):
        yield
