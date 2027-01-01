"""Civilian and watch duty phases. The live Blood adapter replaces phase()."""


def phase(minute, duty, offset=0):
    if duty == 0:
        return ((minute + 1080) // 720) % 2
    if duty == 1:
        return (minute // 20 + offset) % 3
    if duty == 2:
        return (minute // 12 + offset) % 3
    if duty == 3:
        return (minute // 30 + offset) % 4
    raise ValueError('Unknown duty')


def carries_torch(npc, minute):
    return (getattr(npc,"occupation","") in {"guard", "warden", "scout"} and getattr(npc,"alive",True)
            and (minute % 1440 < 360 or minute % 1440 >= 1140)
            and not getattr(npc,"uid","").startswith("bandit:"))
