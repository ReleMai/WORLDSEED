"""The title's cut corners and brass inlay at any interface scale."""

INK, GOLD, IVORY = (6, 25, 29), (243, 198, 113), (253, 243, 215)
MUTED, LINE, JADE = (177, 203, 195), (65, 91, 88), (26, 66, 66)


def button_frame(pg, screen, rect, *, active=True, ornaments=False, fill=None, outline=None):
    """Draw the button and return a safe inset for its text."""
    fill = fill or (JADE if active else INK)
    edge = outline or (GOLD if active else LINE)
    cut = min(round(rect.h * .46), rect.w // 6)
    left, right = rect.left + cut, rect.right - cut
    y = rect.centery
    shape = [rect.midleft, (left, rect.top), (right, rect.top),
             rect.midright, (right, rect.bottom), (left, rect.bottom)]
    pg.draw.polygon(screen, fill, shape)
    pg.draw.polygon(screen, edge, shape, 1)
    if ornaments:
        r = max(1, cut // 4)
        for x in (left + r, right - r):
            pg.draw.polygon(screen, edge, [(x-r,y), (x,y-r), (x+r,y), (x,y+r)])
        return cut + 3 * r
    return cut + 2
