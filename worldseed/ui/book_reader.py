"""Retained, physical-copy selection and reading in the shared journal binding."""
from worldseed.sim.commands import ReadBookCommand
from worldseed.systems import language_books, reading
from worldseed.systems.reading import available, copies, has_read, label, passage
from worldseed.ui.session import RouteState, NavigationStack
from worldseed.ui.widgets import select_menu, view_text
from .page_sound import turn


class ReadingProgress:
    """Read a fixed copy while only the engine's timer advances the world."""
    def __init__(self, sim, book, shelf_uid):
        from .book_plates import for_book
        from .language_page import lesson_for
        self.title = reading.title(sim.state, book)
        self.body = passage(sim, book)
        self.author = book.author
        self.plate = for_book(sim, book)
        self.lesson = lesson_for(sim, book, shelf_uid, self.body)
        self.previous = None

    def draw(self, term, elapsed, total):
        from .book_spread import draw_reader
        draw_reader(term, self.title, self.body, subtitle=self.author, leaf_breaks=True,
                    plate=self.plate, lesson=self.lesson, progress=(elapsed, total))
        if self.previous != term._reading_spread:
            turn(term)
            self.previous = term._reading_spread


def identify_stack(state, meta, owner):
    rows = copies(state, owner, meta["count"])
    if not rows:
        return
    labels = [f"{label(state,b)}  ·  {b.author}" for b in rows]
    unread = sum(not has_read(state,b) for b in rows)
    if len(rows) == 1:
        meta.update(name=label(state,rows[0]), description="By " + rows[0].author)
    else:
        meta.update(name=f"Books · {unread} unread", description="\n".join(labels))
    meta["detail_lines"] = (["Bulk actions take read copies first."] if len(rows)>1 else
                            ["A second reading gives no extra reward."] if not unread else [])
    meta["use_label"] = "Read" if unread else "Reread"
    meta["book_titles"] = " ".join(labels)


def choose_copy(term, nav, state, rows, action):
    if not rows:
        return ""
    if len(rows) == 1 and action != "Salvage":
        return rows[0].uid
    route = nav.push(RouteState("choose-copy", action + " a volume"))
    try:
        options = [(b.uid, label(state, b) + "  ·  " + b.author) for b in rows]
        note = "The volume will be destroyed." if action == "Salvage" else "Choose a title."
        return select_menu(term, route.title, options, state=route, subtitle=note)
    finally:
        nav.pop()


def _pages(term, nav, sim, book, notice, shelf_uid=""):
    from .language_page import lesson_for
    title = reading.title(sim.state,book)
    route = nav.push(RouteState("read-copy", title))
    try:
        body = passage(sim, book)
        lesson = lesson_for(sim,book,shelf_uid,body)
        if lesson and not lesson.primer and not lesson.locked:
            lesson.notice = notice
        subtitle = book.author + "   /   " + notice
        if not getattr(term, "mouse_ui", False) or not hasattr(term, "screen"):
            text = subtitle + "\n\n" + body.replace("[[leaf]]", "")
            if lesson:
                lesson.study_menu(term,nav,text)
            else:
                view_text(term,text,title=title,state=route)
            return
        from worldseed.ui.book_spread import draw_reader
        from worldseed.ui.book_plates import for_book
        plate = for_book(sim, book)
        previous = None
        while True:
            last = draw_reader(term, title, body, route.scroll, subtitle=subtitle,
                               leaf_breaks=True, plate=plate, lesson=lesson)
            route.scroll = min(last, route.scroll)
            if previous != route.scroll:
                turn(term)
                previous = route.scroll
            term.pg.display.flip()
            key = term.read_key()
            if key in ("ESC", "\x1b"):
                return
            if lesson and isinstance(key,str) and key.startswith("BOOK:word:"):
                meaning = key.removeprefix("BOOK:word:")
                if meaning in lesson.visible:
                    lesson.study(meaning)
                continue
            if key in ("BOOK:earlier", "LEFT", "PGUP"):
                route.scroll -= 1
            if key in ("BOOK:later", "RIGHT", "PGDN", " ", "\r", "\n"):
                route.scroll += 1
            route.scroll = max(0, min(last, route.scroll))
    finally:
        nav.pop()


def open_books(ctx, term, nav=None, shelf_uid="", *, book_uid=""):
    sim = ctx.sim
    nav = nav or NavigationStack(RouteState("books", "Books"))
    rows = available(sim, shelf_uid)
    if book_uid:
        rows = [book for book in rows if book.uid == book_uid]
        if not rows:
            return "That volume is no longer here."
    if not rows:
        return "No books are within reach." if shelf_uid else "You are not carrying a readable book."
    many = len(rows) > 1
    status = ""
    if many:
        nav.push(RouteState("bookshelf", "Select a book"))
    try:
        while rows:
            if many:
                options = [(b.uid, label(sim.state,b) + "  ·  " + b.author) for b in rows]
                selected = select_menu(term, nav.current.title, options, state=nav.current,
                                       subtitle=status or "Choose a title to read.")
                if selected is None:
                    break
                book = next((b for b in rows if b.uid == selected), None)
                if not book:
                    continue
            else:
                book = rows[0]
            row = reading.anthology().get(book.knowledge)
            if book.condition > 0 and language_books.locked(sim.state,book,row):
                # Looking at unfamiliar ink is observational. Do not run a failed
                # study command, charge time or reveal a translation via a plate.
                from worldseed.systems import language
                code = language_books.code_for(book,row,sim.state)
                status = f"{language.name(sim.state,code)} · Requires {language_books.requirement(book,row,sim.state)}% fluency"
                _pages(term, nav, sim, book, status, shelf_uid)
            else:
                result = sim.execute(ReadBookCommand(ctx.player_id, shelf_uid, book.uid))
                status = result.reading_notice or (sim.log[-1].message if sim.log else "")
                if result.reading_notice:
                    _pages(term, nav, sim, book, status, shelf_uid)
            if not many:
                break
            rows = available(sim, shelf_uid)
            nav.current.selected = next((i for i, b in enumerate(rows) if b.uid == book.uid), 0)
        return status
    finally:
        if many:
            nav.pop()
