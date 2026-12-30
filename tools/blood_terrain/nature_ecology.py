"""Advance realized populations without creating or reconciling animals twice."""
from __future__ import annotations

from contextlib import contextmanager
from copy import copy
from unittest.mock import patch


_DIETS = {"herbivore": 1, "omnivore": 2, "carnivore": 3}


@contextmanager
def ecology_batches(native, ecology):
    reference = ecology._advance_cohorts

    def advance():
        cohorts = ecology.state.cohorts
        if not cohorts:
            return
        if len(cohorts) > 240000 // 7 or len({id(c) for c in cohorts.values()}) != len(cohorts):
            native.fallback()
            return reference()
        groups = {}
        for c in cohorts.values():
            groups.setdefault((c.region_x, c.region_y, c.z), []).append(c)
        members, rows = [], []
        for group, cells in enumerate(groups.values()):
            for c in cells:
                sp = ecology.registry.species[c.species_id]
                members.append(c)
                rows.extend((group, _DIETS.get(sp.diet, 0), c.count, sp.carrying_capacity,
                             sp.reproduction, sp.mortality, c.mean_health))
        if min(rows) < 0 or max(rows) > 1_000_000:
            native.fallback()
            return reference()
        values = native.run("cohorts", (7,), rows, 2 * len(members))
        if values is None:
            return reference()
        if native.verify:
            shadow = copy(ecology)
            shadow.state = copy(ecology.state)
            copies = {id(c): copy(c) for c in members}
            shadow.state.cohorts = {key: copies[id(c)] for key, c in cohorts.items()}
            reference.__func__(shadow)
            expected = [(copies[id(c)].count, copies[id(c)].mean_health) for c in members]
            native.check("cohorts", list(zip(values[::2], values[1::2])), expected)
        for i, c in enumerate(members):
            c.count, c.mean_health = values[2*i], values[2*i+1]

    with patch.object(ecology, "_advance_cohorts", advance):
        yield
