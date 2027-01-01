from __future__ import annotations
from dataclasses import dataclass


def event_line(message: str) -> str:
    """Fit a multiline log entry to one HUD row. Preserve its source text."""
    text = str(message).replace("\\n", "\n").replace("\t", " ")
    return " ".join(part.strip() for part in text.splitlines() if part.strip())


@dataclass(frozen=True, slots=True)
class Layout:
    width: int
    height: int
    mode: str
    map_width: int
    map_height: int
    sidebar_width: int
    footer_rows: int


def compute_layout(width: int, height: int, density: str = 'dense') -> Layout:
    """Return a terminal-safe layout that never exceeds the actual viewport."""
    width = max(1, int(width))
    height = max(1, int(height))
    if width < 60 or height < 18:
        return Layout(width, height, 'tiny', max(1, width - 4), max(1, height - 6), 0, 3)

    if width >= 124 and height >= 28 and density == 'dense':
        sidebar = min(38, max(32, width // 3))
        map_width = width - sidebar - 5
        mode = 'wide'
        footer = 4
    elif width >= 88:
        sidebar = 0
        map_width = width - 4
        mode = 'standard'
        footer = 5
    else:
        sidebar = 0
        map_width = width - 4
        mode = 'compact'
        footer = 4

    map_width = max(21, map_width)
    if map_width % 2 == 0:
        map_width -= 1
    map_height = max(7, height - footer - 2)
    if map_height % 2 == 0:
        map_height -= 1
    return Layout(width, height, mode, map_width, map_height, sidebar, footer)


def screen_width(columns: int, preferred: int = 112) -> int:
    """Width for modal/full-screen records without forcing terminal wrapping."""
    if columns < 44:
        return max(20, columns)
    return max(42, min(preferred, columns - 2))


def centered_tile_grid(width: int, height: int, tile_px: int) -> tuple[int, int, int, int]:
    """Odd tile counts keep the player's cell exactly at the viewport center.

    Returns columns, rows and pixel insets; partial edge tiles are excluded.
    """
    if tile_px <= 0 or width < tile_px or height < tile_px:
        raise ValueError('viewport must contain at least one positive-sized tile')
    cols, rows = width // tile_px, height // tile_px
    cols -= 1 - cols % 2
    rows -= 1 - rows % 2
    return cols, rows, (width - cols * tile_px) // 2, (height - rows * tile_px) // 2


def regional_grid(width: int, height: int) -> tuple[int, int, int, int, int]:
    """Bounded strategic overview: columns, rows, cell size, x/y inset."""
    width, height = max(1, width), max(1, height)
    cols, rows = (13 if width >= 1300 else 9), (9 if height >= 850 else 7)
    cols, rows = min(cols, width), min(rows, height)
    cols -= 1 - cols % 2
    rows -= 1 - rows % 2
    cell = max(1, min(width // cols, height // rows))
    return cols, rows, cell, (width - cols * cell) // 2, (height - rows * cell) // 2

def title_viewport(width: int, height: int) -> tuple[float, int, int]:
    """Scale authored title controls and their hit boxes to the same viewport."""
    scale = min(width / 1060, height / 680)
    return scale, round((width - 1000 * scale) / 2), round((height - 622 * scale) / 2)


def field_viewport(width, height):
    """Both cameras run behind the floating controls. Hiding gear never moves the camera."""
    return 0, 0, width, height


def field_docks(width, height):
    """Left and right status panels, log, main buttons and stances in logical pixels."""
    gap = min(16, max(5, width // 100))
    head = min(94, max(52, height // 11))
    base = min(106, max(58, height // 10))
    menu = min(1000, max(410, width // 2), width * 59 // 100)
    left = max(width // 4, (width-menu)//2)
    left = min(left, width - menu - width*16//100)
    right = min(235, width-left-menu-2*gap, max(104, width*14//100))
    log = min(610, left-2*gap)
    log_h = min(182, base*7//4, height//5)
    return ((gap,gap,min(width*65//100,1170),head),
            (width-gap-min(width*31//100,532),gap,min(width*31//100,532),head),
            (gap,height-gap-log_h,log,log_h),
            (left,height-gap-base,menu,base),
            (width-gap-right,height-gap-base,right,base))


def log_layout(dock, fraction):
    """Slide the whole panel off the left edge, leaving a grab handle."""
    x, y, w, h = dock
    handle = min(25, max(18, w // 9))
    width = w - handle + 2
    left = round((width + 2) * (fraction - 1)) + x
    return (left, y, width, h), (left + width - 2, y + h//2 - 21, handle, 42)


def pickup_area(width, height):
    """Tuck the receipt above the event log, clear of the player and quick slots."""
    status, _, log, _, _ = field_docks(width, height)
    x = log[0]
    top = status[1] + status[3] + 6
    bottom = log[1] - 10
    return x, top, min(410, width // 2 - x - 24), bottom - top


def gear_layout(width, height, vertical, fraction):
    """Return eight shortcuts and two hand slots, their clip limit, and the permanent pull tab."""
    _, _, _, dock, _ = field_docks(width, height)
    x,y,w,_ = dock
    step = min(74, max(26, min(height//14, width//15 if vertical else (w-34)//10)))
    side = step - max(4, step//10)
    pad = max(6, width//80)
    tab = max(23, side//2)
    if vertical:
        left = width-round((side+pad)*fraction)
        top = (height-9*step-side)//2
        button = (left-tab-4,height//2-tab,tab,2*tab)
        return [(left,top+i*step,side,side) for i in range(10)], height, button
    left = x+(w-9*step-side)//2
    top = y-round((side+10)*fraction)
    button = (left-tab-5, min(y-tab-4,top+(side-tab)//2), tab,tab)
    return [(left+i*step,top,side,side) for i in range(10)], y-2, button
