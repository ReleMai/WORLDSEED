"""Brass-edged forest green controls at any logical scale."""

INK, GOLD, IVORY = (16, 30, 24), (243, 198, 113), (253, 243, 215)
MUTED, LINE, JADE = (197, 202, 166), (121, 100, 65), (61, 79, 48)


def button_frame(pg, screen, rect, *, active=True, ornaments=False, fill=None, outline=None):
    """Cut only the four corners. The inlay never shortens a row's hit box."""
    fill = fill or (JADE if active else (32, 50, 40))
    edge = outline or (GOLD if active else LINE)
    d = max(0, min(3, rect.w//6, rect.h//6))
    x, y, r, b = rect.left, rect.top, rect.right-1, rect.bottom-1
    shape = [(x+d,y),(r-d,y),(r,y+d),(r,b-d),(r-d,b),(x+d,b),(x,b-d),(x,y+d)]
    pg.draw.polygon(screen, fill, shape)
    pg.draw.polygon(screen, edge, shape, 1)
    if d:
        pg.draw.line(screen, tuple(min(255,n+22) for n in fill), (x+d,y+2), (r-d,y+2))
        pg.draw.line(screen, (13,22,17), (x+d,b-2), (r-d,b-2))
    if ornaments and rect.w >= 76:
        size = max(2,min(5,rect.h//10))
        for cx in (x+size+6,r-size-6):
            cy=rect.centery
            pg.draw.polygon(screen, edge, [(cx-size,cy),(cx,cy-size),(cx+size,cy),(cx,cy+size)])
        return size*2 + 10
    return d+4
