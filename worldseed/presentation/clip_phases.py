"""Map the finite player atlas onto the existing eight- and twelve-phase clocks."""


def specifications(catalog):
    """One row per playable facing. Absent or preview-only art stays on the rig."""
    return {
        (sex, action, int(col)): (first, count, 12 if action.startswith('duel_') else 8)
        for sex in ('male', 'female')
        for action, directions in catalog[sex].items()
        for col, (first, count) in directions.items()
        if col not in catalog['preview_only'][sex].get(action, ())
    }


def python_cells(specs):
    """Keep the original nearest-frame rounding, including both endpoints."""
    cells = []
    for first, count, period in specs.values():
        # Nine-frame prop clips have an unarmed reference before the painted poses.
        if count == 9:
            first, count = first + 1, 8
        for phase in range(period):
            cells.append(first + round(phase * (count - 1) / (period - 1)))
    return cells


def phase_table(specs, cells, columns):
    """Decode a complete batch before exposing a new lookup to the renderer."""
    offset = 0
    table = {}
    for key, (first, count, period) in specs.items():
        span = cells[offset:offset + period]
        if (len(span) != period or span[0] != first + int(count == 9)
                or span[-1] != first + count - 1 or any(a > b for a, b in zip(span, span[1:]))):
            raise ValueError(f'Invalid atlas cell sequence for {key}')
        table[key] = tuple(divmod(i, columns) for i in span)
        offset += period
    if offset != len(cells):
        raise ValueError('Unexpected extra atlas cells')
    return table
