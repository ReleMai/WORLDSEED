"""Pure integer decisions shared by the household lifecycle and Blood adapter."""

FOUNDERS, COURTSHIP, BIRTH, ESTATE = range(4)
PAIR_WORDS = 12


def evaluate(stage, rows, copper=0):
    """Positive scores outrank competing proposals, -1 means courtship only."""
    if stage == ESTATE:
        share, remainder = divmod(copper, len(rows))
        return tuple(share + int(index < remainder) for index in rows)
    return tuple(_pair_score(stage, *rows[i:i + PAIR_WORDS])
                 for i in range(0, len(rows), PAIR_WORDS))


def _pair_score(stage, age_a, age_b, related, trust, affection, fear, interests,
                hardship, health, children, interval, roll):
    gap = abs(age_a - age_b)
    if (related or min(age_a, age_b) < 18 or max(age_a, age_b) > 75 or gap > 17
            or fear >= 40 or min(trust, affection) < -10):
        return 0
    bond = (max(0, trust) + max(0, affection)) // 15
    if stage == BIRTH:
        # Both parents count. A widow's children still need supporting.
        if (max(age_a, age_b) > 55 or min(age_a, age_b) > 45 or children >= 4
                or interval < 4 or hardship >= 65 or health < 60):
            return 0
        chance = max(1, 5 + bond // 3 - hardship // 10 - children * 2 - max(0, max(age_a, age_b) - 40))
        return int(roll < chance)
    if stage == FOUNDERS:
        chance = 39 + interests * 4 - gap
    else:
        chance = max(1, 5 + bond + interests * 2 - gap // 4 - hardship // 16)
        if chance <= roll < chance + 16:
            return -1
    return max(0, chance - roll)
