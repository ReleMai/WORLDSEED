"""One slot per physical book, keeping the simulation's stock and load units."""
from worldseed.systems import language, language_books, reading

# Dyed linen, oxblood, indigo, spruce and ochre. A title keeps its binding
# when it changes hands. A bookmark belongs to the reader, not the copy.
_CLOTH = ((138, 65, 43), (57, 96, 115), (133, 45, 56), (51, 104, 82),
          (114, 77, 118), (156, 98, 34), (70, 76, 120), (94, 108, 62))


def bindings(state, owner, count):
    # Reading must not move the next volume into the selected slot.
    books = sorted(reading.copies(state, owner, count), key=lambda b: b.uid)
    yield from books
    # Incomplete or modded libraries may include untitled stock.
    for _ in range(count - len(books)):
        yield None


def add_slots(items, state, owner):
    """Expand the book row in-place at its catalogue position."""
    base = items.pop(reading.BOOK)
    for index, book in enumerate(bindings(state, owner, base['count'])):
        slot = dict(base, iid=reading.BOOK, count=1, mass_kg=base['unit_mass_kg'],
                    volume_l=base['unit_volume_l'], book_uid=book.uid if book else '')
        if book:
            read = reading.has_read(state, book)
            status = 'Fully Read' if read else 'Unread'
            title = reading.title(state,book)
            slot.update(name=title, description='By ' + book.author,
                        book_titles=f'{title} {book.author} {status}', read=read,
                        use_label='Reread' if read else 'Read',
                        detail_lines=[status + ' · You already know this lesson.' if read else
                                      'Unread · Open to study this volume.'])
            row = reading.anthology().get(book.knowledge)
            code = language_books.code_for(book,row,state)
            if code != language.TRADE:
                level = language.level(state,code)
                minimum = language_books.requirement(book,row,state)
                grade = ''
                if level < minimum:
                    note = f'Foreign script · Requires {minimum}% fluency.'
                    slot['use_label'] = 'Examine'
                elif row and row.get("language"):
                    terms = language_books.exercise(state,book,row)[1]
                    count = sum(language.knows(state,code,key) for key in terms.values())
                    grade = ' · ' + language_books.difficulty(row)
                    note = f'{count}/{len(terms)} words · ' + ('Click for translations.' if read else 'Read to learn the full lesson.')
                else:
                    note = 'Click underlined words to recall translations.' if read else 'Read to learn the underlined words.'
                slot['detail_lines'] = [f'{status} · {language.name(state,code)} {level}%{grade}',note]
        else:
            slot.update(name='Untitled volume', can_use=False, use_label='Untitled')
        # Unnamed legacy stock has no BookState key. Keep its first canonical
        # row so item inspection also works against a bare content registry.
        key = 'volume|' + book.uid if book else (reading.BOOK if not index else f'untitled|{index}')
        items[key] = slot


def hud_bindings(term, state, count):
    """A static HUD only checks the carried copies, never the whole library."""
    previous = getattr(term, '_carried_volumes', None)
    books = state.books
    if previous and previous[0] is books and previous[1] == count and previous[2] == len(books):
        rows = previous[3]
        if all(not b or (books.get(b.uid) is b and b.owner == 'player') for b in rows):
            return rows
    rows = tuple(bindings(state, 'player', count))
    term._carried_volumes = books, count, len(books), rows
    return rows


def draw_cover(term, bounds, title, read):
    """Small tooled covers and a red ribbon on finished books."""
    pg = term.pg
    key = sum((i+1)*ord(c) for i,c in enumerate(title))
    size = min(58, bounds.h-2, bounds.w-2)
    if size < 8:
        return
    color = _CLOTH[key % len(_CLOTH)]
    stamp = (key // len(_CLOTH)) % 3
    cache = term.__dict__.setdefault('_volume_art', {})
    identity = size, color, stamp, read
    if identity not in cache:
        if len(cache) >= 128:
            cache.clear()
        art = pg.Surface((48, 56), pg.SRCALPHA)
        dark, gold, light = (43, 23, 18), (223, 165, 82), (255, 219, 142)
        def rect(ink, box, width=0, radius=2):
            pg.draw.rect(art, ink, box, width, border_radius=radius)
        rect((0, 0, 0, 85), (6, 6, 39, 47), radius=5)
        rect(dark, (4, 3, 39, 48), radius=4)
        rect(color, (5, 4, 37, 46))
        rect((158, 111, 67), (10, 38, 30, 11))
        rect((238, 209, 152), (10, 43, 30, 4))
        rect(dark, (7, 2, 36, 42))
        rect(color, (8, 3, 34, 39))
        rect(gold, (13, 6, 26, 33), 1)
        rect(dark, (10, 3, 2, 40))
        rect(tuple(c+32 for c in color), (6, 5, 2, 37))
        for y in (8, 12, 32, 36):
            rect(gold, (5, y, 6, 2))
        for x in (15, 35):
            for y in (8, 36):
                pg.draw.circle(art, light, (x, y), 1)
        if stamp == 0:
            pg.draw.circle(art, gold, (26, 22), 7, 1)
            pg.draw.polygon(art, light, [(26, 11), (28, 22), (26, 33), (24, 22)])
            pg.draw.line(art, light, (16, 22), (35, 22))
        elif stamp == 1:
            for y in (14, 20, 26):
                pg.draw.polygon(art, gold, [(26, y+6), (19, y), (26, y+3), (33, y)])
            pg.draw.line(art, light, (26, 13), (26, 32))
        else:
            pg.draw.polygon(art, gold, [(26, 11), (34, 22), (26, 33), (18, 22)], 2)
            pg.draw.circle(art, light, (26, 22), 3)
        rect(dark, (36, 19, 7, 7))
        rect(gold, (37, 20, 6, 4))
        if read:
            pg.draw.polygon(art, (211, 62, 46), [(30, 44), (37, 44), (37, 55), (33, 51), (30, 55)])
            pg.draw.line(art, (255, 137, 85), (31, 45), (31, 52))
        cache[identity] = pg.transform.smoothscale(art, (round(size*48/56), size))
    image = cache[identity]
    term.screen.blit(image, image.get_rect(center=bounds.center))
