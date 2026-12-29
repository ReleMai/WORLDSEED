"""Read-only level badge and experience track shared by both field renderers."""
from worldseed.systems.progression import summary
from .field_style import CREAM, GOLD, diamond

TRACK = (7, 24, 25)
EDGE = (201, 156, 84)
GILT = ((246, 212, 130), (239, 199, 117), (231, 187, 104), (220, 171, 89),
        (209, 156, 72), (198, 141, 56), (188, 126, 41))


def draw_identity(owner, state, x, y, width, font):
    """Fit long names without pushing the level off the sidebar."""
    level = owner.small_font.render(f'Lv {summary(state).level}', True, GOLD)
    name = getattr(state, 'player_name', 'Wanderer')
    available = width - level.get_width() - 22
    center = y + font.get_height() // 2
    if available >= 28:
        text = font.render(owner._fit_ui_text(name, font, available), True, CREAM)
        owner.screen.blit(text, (x, y))
        x += text.get_width() + 11
        diamond(owner.pg, owner.screen, x, center, 4, GOLD)
        x += 11
    owner.screen.blit(level, level.get_rect(midleft=(x, center)))


def draw_experience(owner, rect, state):
    """Reserve a row within the footer and return the remaining Chronicle area."""
    pg, screen, font = owner.pg, owner.screen, owner.small_font
    progress = summary(state)
    row = min(max(0, rect.height - 60), max(26, font.get_height() + 8))
    if row < len(GILT) + 6:
        return rect
    y = rect.bottom - row // 2 - 2
    left, right = rect.left + 15, rect.right - 15
    label = f'Lv {progress.level}'
    counter = f'{progress.xp} / {progress.needed} XP'
    if row >= font.get_height() + 4 and right - left >= font.size(label + counter)[0] + 64:
        level = font.render(label, True, GOLD)
        xp = font.render(counter, True, CREAM)
        screen.blit(level, level.get_rect(midleft=(left, y)))
        screen.blit(xp, xp.get_rect(midright=(right, y)))
        left += level.get_width() + 12
        right -= xp.get_width() + 12
    track = pg.Rect(left, y - len(GILT) // 2, max(1, right - left), len(GILT))
    pg.draw.rect(screen, EDGE, track.inflate(2, 2))
    pg.draw.rect(screen, TRACK, track)
    filled = track.width * progress.xp // progress.needed
    if filled:
        for i, color in enumerate(GILT):
            pg.draw.line(screen, color, (left, track.top + i), (left + filled - 1, track.top + i))
    return pg.Rect(rect.x, rect.y, rect.width, rect.height - row)
