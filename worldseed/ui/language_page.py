"""Exact ink hitboxes in an open primer. Reflow uses the same font as the page."""
from worldseed.sim.commands import ReadBookCommand
from worldseed.systems import language, language_books, reading
from .session import RouteState
from .widgets import select_menu, view_text


class Lesson:
    def __init__(self, sim, book, shelf_uid, row, body):
        self.sim = sim
        self.book = book
        self.code = language_books.code_for(book,row,sim.state)
        self.shelf_uid = shelf_uid
        self.row = row
        self.primer = row and row.get("language")
        self.locked = language_books.locked(sim.state,book,row)
        self.words = language_books.glosses(sim.state,book,row,body)
        self.notice = ""
        self.visible = set()

    @property
    def title(self):
        state = self.sim.state
        grade = language_books.difficulty(self.row) if self.primer else "Text"
        if self.locked:
            grade = f"Needs {language_books.requirement(self.book,self.row,state)}%"
        return f"{language.name(state,self.code)} · {language.level(state,self.code)}% · {grade}"

    def known(self, key):
        state = self.sim.state
        return language.knows(state,self.code,key)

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
        if self.locked:
            return "Learn from primers, signs or conversation"
        if self.notice:
            return self.notice
        if all(self.known(k) for k in self.words.values()):
            return "Click a word to recall its meaning"
        if language.level(self.sim.state,self.code)>=100:
            return "Click a word to add it to your notes"
        odds = language.chance(self.sim,self.code,(self.row or {}).get("challenge",35))
        return f"Study a marked word · {odds}% chance"

    def mark(self, term, font, line, start, y):
        if not self.words:
            return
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
            hot = rect.collidepoint(term._last_mouse)
            if hot:
                shade = (255,219,110)
            if self.primer or hot:
                term.pg.draw.rect(term.screen,shade,rect,border_radius=3)
                term.screen.blit(font.render(ink,True,color),rect)
                term.pg.draw.line(term.screen,color,(rect.x,rect.bottom),(rect.right-1,rect.bottom))
            else:
                # Mark words in normal prose with a discreet dotted underline.
                for px in range(rect.left+1,rect.right-1,4):
                    term.pg.draw.line(term.screen,color,(px,rect.bottom-2),(px+1,rect.bottom-2))
            term._ui_target(rect,"BOOK:word:"+key)
            self.visible.add(key)

    def study_menu(self, term, nav, body):
        title = reading.title(self.sim.state,self.book)
        if self.locked:
            view_text(term,body,title=title,state=nav.current)
            return
        route = nav.push(RouteState("vocabulary","Vocabulary"))
        try:
            while True:
                rows = [("open", "Read " + title)] + [(key, token + (" · " + key if self.known(key) else ""))
                        for token,key in self.words.items()]
                choice = select_menu(term,route.title,rows,state=route,subtitle=self.prompt())
                if choice is None:
                    return
                if choice=="open":
                    page = nav.push(RouteState("lesson-text",title))
                    try:
                        view_text(term,body,title=title,state=page)
                    finally:
                        nav.pop()
                else:
                    self.study(choice)
        finally:
            nav.pop()


def lesson_for(sim, book, shelf_uid, body=None):
    row = reading.anthology().get(book.knowledge)
    if language_books.code_for(book,row,sim.state) != language.TRADE:
        return Lesson(sim, book, shelf_uid, row, body if body is not None else reading.passage(sim,book))
