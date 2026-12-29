"""Exact ink hitboxes in an open primer. Reflow uses the same font as the page."""
from worldseed.sim.commands import ReadBookCommand
from worldseed.systems import language, language_books, reading
from .session import RouteState
from .widgets import select_menu, view_text


class Lesson:
    def __init__(self, sim, book, shelf_uid, row):
        self.sim = sim
        self.book = book
        self.code = book.culture_id
        self.shelf_uid = shelf_uid
        self.row = row
        _, self.words = language_books.exercise(sim.state, book, row)
        self.notice = ""
        self.visible = set()

    @property
    def title(self):
        state = self.sim.state
        return f"{language.name(state,self.code)} · {language.level(state,self.code)}% · {language_books.difficulty(self.row)}"

    def known(self, key):
        state = self.sim.state
        return (key in state.player_vocabulary.get(self.code, ()) or language.level(state,self.code)>=100)

    def study(self, key):
        if key not in self.words.values():
            return
        if self.known(key):
            self.notice = language.word(self.sim.state,self.code,key) + " = " + key
            return
        cmd = ReadBookCommand(self.sim.player_id,self.shelf_uid,self.book.uid,key)
        result = self.sim.execute(cmd)
        self.notice = result.reading_notice or (self.sim.log[-1].message if self.sim.log else "")

    def prompt(self):
        if self.notice:
            return self.notice
        if all(self.known(k) for k in self.words.values()):
            return "Click a word to recall its meaning"
        odds = language.chance(self.sim,self.code,self.row["challenge"])
        return f"Study a marked word · {odds}% chance"

    def mark(self, term, font, line, start, y):
        # Match a whole token in the final wrapped line, never a substring.
        for match in language.TOKEN.finditer(line):
            ink = match.group()
            key = self.words.get(ink)
            if not key:
                continue
            x = start + font.size(line[:match.start()])[0]
            rect = term.pg.Rect(x,y,font.size(ink)[0],font.get_height())
            known = self.known(key)
            color = (27,84,74) if known else (139,53,35)
            shade = (193,216,181) if known else (247,200,129)
            if rect.collidepoint(term._last_mouse):
                shade = (255,219,110)
            term.pg.draw.rect(term.screen,shade,rect,border_radius=3)
            term.screen.blit(font.render(ink,True,color),rect)
            term.pg.draw.line(term.screen,color,(rect.x,rect.bottom),(rect.right-1,rect.bottom))
            term._ui_target(rect,"BOOK:word:"+key)
            self.visible.add(key)

    def study_menu(self, term, nav, body):
        route = nav.push(RouteState("practise","Practise words"))
        try:
            while True:
                rows = [("open", "Read " + self.book.title)] + [(key, token + (" · " + key if self.known(key) else ""))
                        for token,key in self.words.items()]
                choice = select_menu(term,route.title,rows,state=route,subtitle=self.prompt())
                if choice is None:
                    return
                if choice=="open":
                    page = nav.push(RouteState("lesson-text",self.book.title))
                    try:
                        view_text(term,body,title=self.book.title,state=page)
                    finally:
                        nav.pop()
                else:
                    self.study(choice)
        finally:
            nav.pop()


def lesson_for(sim, book, shelf_uid):
    row = reading.anthology().get(book.knowledge)
    if row and row.get("language") and book.culture_id in sim.state.cultures:
        return Lesson(sim, book, shelf_uid, row)
