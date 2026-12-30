"""Scoped Blood decisions for marriages, births and estate distribution."""
from array import array
from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from worldseed.systems.family_rules import BIRTH, COURTSHIP, ESTATE, LEASE, LEASE_WORDS, PAIR_WORDS, SUPPORT, SUPPORT_WORDS

_STAGES = ("founders", "courtship", "birth", "estate", "support", "lease")


@contextmanager
def kinship_batches(sim, client, verify=False):
    stats = dict.fromkeys((*_STAGES, "batches", "verified", "errors", "fallback", "dll_ns", "pairs"), 0)
    family = getattr(sim, "family", None)
    if not callable(getattr(family, "_decide", None)):
        yield stats
        return
    reference = family._decide
    disabled = False

    def decide(stage, rows, copper=0):
        nonlocal disabled
        width = {ESTATE: 1, SUPPORT: SUPPORT_WORDS, LEASE: LEASE_WORDS}.get(stage, PAIR_WORDS)
        words = len(rows) // width
        if (disabled or not words or len(rows) > 240000 or len(rows) % width
                or not 0 <= copper < 2**31 or stage not in range(len(_STAGES))):
            stats["fallback"] += 1
            return reference(stage, rows, copper)
        try:
            result, ns = client.simulation("ws_kinship_v1", array("i", (stage, copper)),
                                           array("i", rows), words)
            result = tuple(result)
            if len(result) != words or any(type(v) is not int for v in result):
                raise ValueError("invalid kinship reply")
            if stage == ESTATE:
                if min(result) < 0 or sum(result) != copper or max(result) - min(result) > 1:
                    raise ValueError("invalid estate shares")
            elif stage == SUPPORT:
                if any(v < 0 or v > min(12, rows[i * width] // 4) for i, v in enumerate(result)):
                    raise ValueError("invalid kinship pledge")
            elif stage == LEASE:
                for i, rent in enumerate(result):
                    base, condition, wealth, stress = rows[i*width:i*width+width]
                    if not 0 <= rent <= min(base, max(0, wealth-12)//4) or (condition <= 20 and rent):
                        raise ValueError("invalid commercial rent")
            elif min(result) < -int(stage == COURTSHIP) or max(result) > (1 if stage == BIRTH else 55):
                raise ValueError("out of range kinship scores")
        except (OSError, EOFError, RuntimeError, ValueError, TypeError, OverflowError):
            disabled = True
            stats["errors"] += 1
            stats["fallback"] += 1
            if verify:
                raise
            return reference(stage, rows, copper)
        if verify:
            if result != reference(stage, rows, copper):
                raise AssertionError("Blood kinship differs from Python")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["dll_ns"] += ns
        stats[_STAGES[stage]] += 1
        if stage != ESTATE:
            stats["pairs"] += words
        return result

    with ExitStack() as scope:
        scope.enter_context(patch.object(family, "_decide", decide))
        civics = getattr(sim, "civics", None)
        if callable(getattr(civics, "_lease_decision", None)):
            scope.enter_context(patch.object(civics, "_lease_decision", decide))
        disease = getattr(sim, "disease", None)
        if callable(getattr(disease, "_estate_decide", None)):
            scope.enter_context(patch.object(disease, "_estate_decide", decide))
        yield stats
