"""Draw a timer within a retained window. Its only input is a request to pause."""
from __future__ import annotations

from worldseed.systems.work_queue import low_reserves
from worldseed.ui.work_queue import reserve_warning


def retained_bounds(term):
    if term._current_presentation == "world_context":
        return None
    screen = term.screen.get_rect()
    bounds = None
    if term._current_presentation in ("crafting_unified", "workshop_station",
                                       "salvaging_unified", "crafting_index"):
        panel = term._floating_panels.get("crafting")
        if panel:
            bounds = term.pg.Rect(*(panel[key] for key in ("x", "y", "w", "h")))
    if not bounds:
        if term._input_mode not in ("ui", "text"):
            return None
        # Some feature screens use the full viewport.
        bounds = getattr(term, "_live_bounds", None) or getattr(term, "_menu_nav_rect", None) or screen
    clipped = bounds.clip(screen)
    return clipped if clipped.w and clipped.h else None


def running_header(term, pixels, order):
    """Replace inactive controls with a compact overall-progress indicator."""
    pg, font = term.pg, term.small_font
    index, count, _ = order
    area = pg.Rect(pixels.get_width()-403, 7, 267, 27)
    if area.x < 0:
        return
    pg.draw.rect(pixels, (20, 40, 43), area)
    label = font.render(f"Queue   {index} / {count}", True, term._theme["text"])
    pixels.blit(label, label.get_rect(midleft=(area.left+3, area.centery)))
    track = pg.Rect(area.left+115, area.top+11, 148, 5)
    pg.draw.rect(pixels, (67, 85, 86), track, border_radius=3)
    track.width = round(track.width * (index-1) / count)
    if track.width:
        pg.draw.rect(pixels, term._theme["accent"], track, border_radius=3)


def timer_bounds(term, panel):
    box = term.pg.Rect(0, 0, max(1, panel.w - 30), 34)
    box.midbottom = panel.centerx, panel.bottom - 6
    box.clamp_ip(term.screen.get_rect())
    return box.clip(term.screen.get_rect())


def draw(term, box, title, elapsed, total, fraction, interruptible=False):
    pg, theme, font = term.pg, term._theme, term.small_font
    order = getattr(term, "_running_job", None)
    sim = getattr(term, "_timer_sim", None)
    warning = low_reserves(sim) if sim else ()
    accent = (255, 169, 108) if warning else theme["accent"]
    panel = pg.Surface(box.size)
    panel.fill((20, 31, 33))
    pg.draw.rect(panel, accent, panel.get_rect(), width=1, border_radius=5)
    pause = None
    right = box.w - 14
    if order:
        title = f"{title} · {order[2]}"
    if order or interruptible:
        pending = order and term._pause_after_job
        pause = pg.Rect(right - 116, 2, 116, 22)
        pg.draw.rect(panel, (66, 56, 40), pause, border_radius=4)
        pg.draw.rect(panel, accent, pause, 1, border_radius=4)
        label = font.render("Pausing…" if pending else "Pause · Esc", True, accent)
        panel.blit(label, label.get_rect(center=pause.center))
        right = pause.left - 14
    stamp = f"{elapsed}/{total} min"
    if sim:
        minute = sim.clock.minute % 1440
        from worldseed.core.clock import civil_time
        stamp += "   "+civil_time(minute)
    if warning and box.w > 470:
        stamp = reserve_warning(warning) + "    " + stamp
    summary = font.render(stamp, True, accent)
    panel.blit(summary, summary.get_rect(midright=(right, 13)))
    space = right - summary.get_width() - 30
    if space > 24:
        text = font.render(term._fit_ui_text(title, font, space), True, theme["text"])
        panel.blit(text, text.get_rect(midleft=(12, 13)))
    track = pg.Rect(12, 26, max(1, box.w - 24), 4)
    pg.draw.rect(panel, (55, 70, 73), track, border_radius=3)
    track.w = round(track.w * fraction)
    if track.w:
        pg.draw.rect(panel, accent, track, border_radius=3)
    term.screen.blit(panel, box.topleft)
    if pause:
        return pause.move(box.topleft)


def menu_request(pg,event,live,*,panel=None,timer=None):
    from .router import classify_key
    if event.type==pg.MOUSEBUTTONDOWN:
        if any(area and area.collidepoint(event.pos) for area in (panel,timer)):
            return None
        return live.field_key(event)
    if event.type==pg.KEYDOWN:
        key = getattr(event,"unicode","")
        if key and classify_key(key).kind in ("direct_menu","console","settings","actions","quick"):
            return key
