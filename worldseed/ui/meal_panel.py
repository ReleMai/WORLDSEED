"""Draw the shared cooking and eating confirmation from detached serving data."""
from worldseed.ui.presentation_style import draw_standard_menu_frame


def draw_meal_details(term, action, data):
    pg, screen, theme = term.pg, term.screen, term._theme
    x, y, w, h = term._draw_chrome("WORLDSEED // FOOD")
    panel = pg.Rect(0, 0, min(w - 16, 756), min(h - 12, 434))
    panel.center = (x + w // 2, y + h // 2)
    term._menu_nav_rect = panel
    draw_standard_menu_frame(pg, screen, panel, theme)
    left, right = panel.left + 22, panel.right - 22
    colors = ("accent", "muted")

    def text(label, x, y, width, color="text", font=None, align_right=False):
        font = font or term.small_font
        image = font.render(term._fit_ui_text(str(label), font, width), True, theme[color])
        screen.blit(image, (x + width - image.get_width() if align_right else x, y))

    parts = data["portions"]
    icons = data["icons"][:4]
    heading = "COOKING PREVIEW" if data["cooking"] else "READY TO EAT"
    if data["spoiled"]:
        heading = "SPOILED"
    if data.get("full"):
        heading = "TOO FULL"
    blocked = data["spoiled"] or data.get("full")
    text(heading, left, panel.y + 16, 240, "danger" if blocked else "accent")
    text(data["name"], left, panel.y + 37, right - left - 43 * len(icons), font=term.title_font)
    for i, iid in enumerate(icons):
        term._panel_item_icon(iid, (right - (len(icons) - i) * 43, panel.y + 18, 40, 40))
    text(data["expiry"], left, panel.y + 66, right - left,
         "danger" if data["spoiled"] else "text")

    gap = 12
    card_w = (right - left - gap * (len(parts) - 1)) // len(parts)
    for i, part in enumerate(parts):
        card = pg.Rect(left + i * (card_w + gap), panel.top + 95, card_w, panel.h - 173)
        term._panel_surface(card)
        x, width = card.left + 15, card.w - 30
        label = f"PORTION {i + 1}" if data["cooking"] else ("NEXT PORTION" if not i else "AFTER THAT")
        text(label, x, card.top + 13, width // 2, colors[min(i, 1)])
        text(f"{part['calories']} kcal", x + width // 2, card.top + 10,
             width - width // 2, "text", term.title_font, True)
        pg.draw.line(screen, theme["edge"], (x, card.y + 41), (x + width, card.y + 41))
        fields = (("Satiety", "satiety"), ("Hydration", "hydration"), ("Protein", "protein"),
                  ("Carbohydrates", "carbs"), ("Fat", "fat"), ("Fiber", "fiber"))
        step = (card.height - 56) // len(fields)
        for j, (name, key) in enumerate(fields):
            line_y = card.y + 49 + step * j
            text(name, x, line_y, width - 75, "muted")
            value = f"{part[key]:+d}" if j < 2 else f"{part[key]} g"
            text(value, x + width - 75, line_y, 75, "text", align_right=True)

    summary = f"{len(parts)} portion{'s' if len(parts) != 1 else ''} · {sum(p['calories'] for p in parts)} kcal total"
    if data["note"]:
        summary = (summary + " · " if data["cooking"] else "") + data["note"]
    text(summary, left, panel.bottom - 69, right - left, "muted")
    if not blocked:
        term._button((right - 184, panel.bottom - 46, 184, 32), action, "UI_SELECT:0", prominent=True)
    term._button((left, panel.bottom - 46, 108, 32), "Back", "ESC")
    pg.display.flip()
    term.clock.tick(120)
