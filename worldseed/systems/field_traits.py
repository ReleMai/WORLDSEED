"""Shared field ability descriptors and rank queries."""
def branch(name, *rows):
    return name, tuple((title, effect, tag) for tag,title,effect in rows)


def faster(tag, title, work):
    return tag,title,f"Cut {work} time by 2% per rank."


def ranks(state,skill):
    from .talents import power
    return lambda tag: power(state,skill,tag)


def reduce_time(minutes, points):
    return max(1, minutes * (100-min(55,2*points)) // 100) if points and minutes else minutes
