"""A shared, frameless binding and typesetter for journals and manuscripts."""
from .field_style import face, diamond

PAPER = (246,231,195)
INK = (60,43,33)
FAINT = (120,89,59)
RULE = (181,148,100)
RED = (151,59,44)
TEAL = (36,83,76)
def _binding(term, size):
    """Cache a single open spread. Reflow after a window resize."""
    if getattr(term,'_book_surface',None) is not None and term._book_surface.get_size()==size:
        return term._book_surface
    pg = term.pg
    sheet = term._book_surface = pg.Surface(size,pg.SRCALPHA)
    cover = sheet.get_rect()
    pg.draw.rect(sheet,(80,42,30),cover,border_radius=13)
    pg.draw.rect(sheet,(156,96,51),cover,3,border_radius=13)
    for x in range(14,cover.w-16,8):
        for y in (6,cover.h-7):
            pg.draw.line(sheet,(216,163,92),(x,y),(x+4,y))
    for delta in (0,2,4):
        pages = cover.inflate(-21,-23).move(0,5-delta)
        pg.draw.rect(sheet,(210,180,131),pages,border_radius=9)
        pg.draw.rect(sheet,(121,80,45),pages,1,border_radius=9)
    # The folds are darker toward the sewn spine and honey-coloured at the fore-edge.
    for side in (-1,1):
        cx = cover.centerx
        half = cover.width//2-12
        for t in range(half):
            # Slight rise towards the binding, then shade under the spine.
            shade = int(85*(1-t/half)**32+23*(t/half)**6+5*(1-t/half)**4)
            color = tuple(c-shade for c in PAPER)
            x = cx+side*t
            dy = round(5*(t/half)**2)
            pg.draw.line(sheet,color,(x,8+dy),(x,cover.h-19+dy))
        # Fixed flecks and short fibres in the paper. Cache the finished spread,
        # not a pile of alpha overlays that would have to blend on every redraw.
        for i in range(half*cover.h//90):
            x=cx+side*(17+(i*9283+i*i*17)%(half-32))
            y=24+(i*9539+i*i*3+i//23)%(cover.h-52)
            pg.draw.line(sheet,(236,217,177) if i%2 else (249,235,200),(x,y),(x+side*(i%4),y))
        for y in range(24,cover.h-24,31):
            pg.draw.line(sheet,(180,142,101),(cx+side*2,y),(cx+side*2,y+12),2)
        for y,sign in ((24,1),(cover.h-26,-1)):
            x=cx+side*(half-13)
            pg.draw.lines(sheet,RULE,False,[(x-side*44,y),(x,y),(x,y+sign*27)])
            diamond(pg,sheet,x-side*6,y+sign*6,3,RED)
            for dist in (15,24,32):
                px=x-side*dist
                pg.draw.polygon(sheet,(162,133,75),[(px,y),(px-4*side,y+sign*5),(px-8*side,y)])
            pg.draw.line(sheet,(166,119,57),(x-side*10,y+sign*4),(x-side*50,y+sign*4))
            diamond(pg,sheet,x-side*54,y+sign*4,2,TEAL)
    pg.draw.line(sheet,(109,71,41),(cover.centerx,10),(cover.centerx,cover.h-20),2)
    return sheet


def _label(term, text, point, size, color=INK, width=0, *, display=False, bold=False, center=False):
    font = face(term,size,bold=bold,display=display)
    value = term._fit_ui_text(text,font,width) if width else text
    image = font.render(value,True,color)
    dest = image.get_rect(center=point) if center else image.get_rect(midleft=point)
    term.screen.blit(image,dest)


def _button(term, rect, token, text, *, main=False):
    pg = term.pg
    hot = rect.collidepoint(term._last_mouse)
    fill = (57,106,91) if main and hot else TEAL if main else (213,184,136) if hot else (233,210,168)
    pg.draw.rect(term.screen,fill,rect,border_radius=6)
    pg.draw.rect(term.screen,TEAL if main else RULE,rect,1,border_radius=6)
    _label(term,text,rect.center,14 if rect.w>=97 else 12,PAPER if main else INK,
           max(1,rect.w-6),bold=True,center=True)
    term._ui_target(rect,token)


def _rule(term, page, y):
    mid = page.centerx
    for a,b in ((page.left,mid-12),(mid+12,page.right)):
        term.pg.draw.line(term.screen,RULE,(a,y),(b,y))
    for sign in (-1,1):
        diamond(term.pg,term.screen,mid+sign*11,y,3,TEAL)
    diamond(term.pg,term.screen,mid,y,5,RED)
    diamond(term.pg,term.screen,mid,y,2,PAPER)



def open_spread(term, *, tab_width=0, writing=False, back='ESC'):
    """Open a spread and return its cover and two writable areas, in pixels."""
    pg,screen=term.pg,term.screen
    x,y,w,h,*_=term._floating_feature_shell('lore_book','World','',show_heading=False,text_entry=writing)
    term._static_atlas_view=False
    term._current_presentation='lore_book'
    spread=pg.Rect(x,y,w-tab_width,h)
    screen.blit(_binding(term,spread.size),spread)
    inset=31 if spread.w<775 or h<565 else 45
    left=pg.Rect(x+inset,y+inset+4,spread.w//2-2*inset,h-2*inset-9)
    right=left.move(spread.w//2,0)
    seal=pg.Rect(spread.right-58,spread.y+16,36,36)
    close_seal(term,seal,back)
    return spread,left,right


def close_seal(term,seal,back='ESC'):
    pg,screen=term.pg,term.screen
    hot=seal.collidepoint(term._last_mouse)
    sx,sy=seal.center
    pg.draw.circle(screen,(138,93,49),(sx,sy+2),16)
    pg.draw.circle(screen,(187,78,48) if hot else RED,seal.center,16)
    pg.draw.circle(screen,(230,161,95),seal.center,13,1)
    for step in (-5,5):
        pg.draw.line(screen,PAPER,(sx-5,sy-step),(sx+5,sy+step),2)
    term._ui_target(seal,back)


def floating_pages(term,panel,domain,title):
    x,y,w,h,*_=term._floating_feature_shell(panel,domain,title,show_heading=False)
    pg=term.pg
    term._pointer_targets.clear()
    term.screen.blit(_binding(term,(w,h)),(x,y))
    term._ui_target(pg.Rect(x+8,y+4,w-58,26),f'UI_WINDOW_DRAG:{panel}')
    close_seal(term,pg.Rect(x+w-41,y+6,34,34))
    grip=pg.Rect(x+w-24,y+h-23,16,16)
    for i in (4,8,12):
        pg.draw.line(term.screen,RULE,(grip.right-i,grip.bottom),(grip.right,grip.bottom-i),2)
    term._ui_target(grip,f'UI_WINDOW_RESIZE:{panel}')
    return x,y,w,h


def typeset(term, text, width, height, size, *, leaf_breaks=False):
    """Split at word boundaries and keep section headings with their text."""
    font=face(term,size)
    heading=face(term,size-1,display=True,bold=True)
    pitch=font.get_linesize()+3
    gap=max(4,pitch//3)
    leaves=[[]]
    dy=0
    for raw in text.splitlines():
        if leaf_breaks and raw=='[[leaf]]':
            if leaves[-1]:
                leaves.append([])
            dy=0
            continue
        paragraph=' '.join(raw.split())
        if not paragraph:
            dy+=gap
            continue
        is_head=paragraph.isupper() and len(paragraph)<72
        lines=term._wrap_pixel_text(paragraph,heading if is_head else font,width)
        need=min(height,(len(lines)+1 if is_head else min(2,len(lines)))*pitch)
        if dy and dy+need>height and leaves[-1]:
            leaves.append([])
            dy=0
        for line in lines:
            if dy+pitch>height and leaves[-1]:
                leaves.append([])
                dy=0
            leaves[-1].append((dy,line,is_head))
            dy+=pitch
        dy+=gap
    return leaves


def paragraphs(term, leaf, x, y, size, *, lesson=None):
    for dy,line,heading in leaf:
        font=face(term,size-1,display=True,bold=True) if heading else face(term,size)
        term.screen.blit(font.render(line,True,RED if heading else INK),(x,y+dy))
        if lesson:
            lesson.mark(term,font,line,x,y+dy)


def draw_reader(term,title,text,page=0,*,subtitle='',back='ESC',leaf_breaks=False,plate=None,lesson=None,
                progress=None):
    """Draw one two-page opening. The caller flips and handles the returned page limit."""
    spread,left,right=open_spread(term,back=back)
    compact=left.w<360 or left.h<460
    size=16 if compact else 19
    head=18 if compact else 23
    top=54 if compact else 69
    if plate and not plate.scene:
        title=title.removesuffix(" · A practical guide")
    while head>14 and face(term,head,display=True).size(title)[0]>left.w:
        head-=1
    title_font=face(term,head,display=True)
    # Do not lose long running titles or attributions to a column ellipsis.
    if title_font.size(title)[0]>left.w:
        text=title+'\n'+text
    running=subtitle or title
    if lesson:
        running = lesson.title
        lesson.visible.clear()
    elif subtitle and face(term,max(13,head-3),bold=True).size(subtitle)[0]>right.w-36:
        running,_,notice=subtitle.partition('   /   ')
        if notice and face(term,max(13,head-3),bold=True).size(running)[0]<=right.w-36:
            text=notice+'\n'+text
        else:
            text=subtitle+'\n'+text
    height=left.h-top-45-(24 if lesson or progress else 0)
    key=(text,left.size,size,leaf_breaks,plate,height)
    if getattr(term,'_reading_layout_key',None)!=key:
        term._reading_insets={}
        if plate and leaf_breaks:
            leaves=[]
            for i,body in enumerate(text.split('[[leaf]]')):
                # Shrink an illustration before it would push a short chapter
                # onto a second page. Keep overflow fully pageable.
                lines=typeset(term,body.strip(),left.w,height,size)
                used=lines[0][-1][0]+face(term,size).get_linesize()+6 if lines[0] else 0
                reserve=min(int(height*.35),height-used,155)
                if (not plate.scene and i<2) or (i==0 and plate.primer) or (plate.scene and len(leaves)==1):
                    # Keep the illustration in compact windows. Long passages
                    # can continue on another leaf without covering the plate.
                    if reserve<72 and height>145:
                        reserve=min(106,height//3)
                        lines=typeset(term,body.strip(),left.w,height-reserve,size)
                    if reserve>42:
                        term._reading_insets[len(leaves)]=(i,reserve)
                leaves.extend(lines)
            if plate.scene and not plate.primer:
                leaves.append([])
            term._reading_leaves=leaves
        else:
            term._reading_leaves=typeset(term,text,left.w,height,size,leaf_breaks=leaf_breaks)
        # Preserve the reading pace across spreads with unequal text density.
        from itertools import accumulate
        leaves=term._reading_leaves
        term._reading_words=list(accumulate(
            sum(len(line.split()) for leaf in leaves[i:i+2] for _,line,_ in leaf)
            for i in range(0,len(leaves),2)))
        term._reading_layout_key=key
    leaves=term._reading_leaves
    maximum=(len(leaves)-1)//2
    if progress:
        from bisect import bisect_right
        elapsed,total=progress
        words=term._reading_words
        page=bisect_right(words, words[-1]*elapsed//total)
    page=max(0,min(page,maximum))
    term._reading_spread=page
    for side,box in enumerate((left,right)):
        number=page*2+side
        if not side:
            _label(term,title,(box.centerx,box.y+19),head,TEAL,box.w,display=True,center=True)
        else:
            _label(term,running,(box.centerx,box.y+19),max(13,head-3),RED,box.w-36,bold=True,center=True)
        _rule(term,box,box.top+top-14)
        if number<len(leaves):
            inset=0
            if plate and leaf_breaks:
                from worldseed.ui.book_plates import print_scene, print_specimen
                area=term.pg.Rect(box.x,box.y+top,box.w,height)
                if not leaves[number] and plate.scene:
                    print_scene(term,area,plate)
                elif number in term._reading_insets:
                    i,inset=term._reading_insets[number]
                    area.h=inset-6
                    if plate.scene and number==1:
                        from .field_plates import field_plate, subject
                        field_plate(term,area,subject(title+' '+plate.caption))
                    elif plate.scene:
                        print_scene(term,area,plate)
                    else:
                        print_specimen(term,area,plate.materials if i else (plate.subject,))
            paragraphs(term,leaves[number],box.left,box.y+top+inset,size,lesson=None if progress else lesson)
            _label(term,f'{number+1}   /   {len(leaves)}',(box.centerx,box.bottom-16),14,FAINT,center=True)
        else:
            landscape(term,box.inflate(-20,-2*top))
    if progress:
        bar=term.pg.Rect(right.x+7,right.bottom-64,right.w-14,7)
        term.pg.draw.rect(term.screen,RULE,bar,border_radius=3)
        bar.width=round(bar.w*elapsed/total)
        term.pg.draw.rect(term.screen,TEAL,bar,border_radius=3)
        label=f'Reading   {100*elapsed//total}%   ·   {total-elapsed} min left'
        _label(term,label,(right.centerx,right.bottom-42),13 if compact else 15,TEAL,right.w,
               bold=True,center=True)
        return maximum
    if lesson:
        _label(term,lesson.book.author,(left.centerx,left.bottom-46),14,FAINT,left.w,center=True)
        _label(term,lesson.prompt(),(right.centerx,right.bottom-46),13 if compact else 15,
               TEAL,right.w,bold=True,center=True)
    if back == 'BOOK:return':
        _button(term,term.pg.Rect(left.centerx-44,left.bottom-31,88,31),'BOOK:return','Back')
    if page:
        _button(term,term.pg.Rect(left.x,left.bottom-31,86,31),'BOOK:earlier','‹  Earlier')
    if page<maximum:
        _button(term,term.pg.Rect(right.right-86,right.bottom-31,86,31),'BOOK:later','Later  ›')
    return maximum

def landscape(term, area):
    """A small woodcut in the otherwise unused space below a short index."""
    if area.h<88 or area.w<126:
        return
    pg=term.pg
    paper=term.screen
    unit=min(area.w/340,area.h/165)
    sepia=(164,126,76)
    dark=(105,82,56)
    pale=(197,162,103)
    def point(x,y):
        return area.centerx+round(x*unit),area.centery+round((y-76)*unit)
    def path(color,*xy,width=1):
        pg.draw.lines(paper,color,False,[point(*p) for p in xy],width)
    cx,cy=point(38,44)
    for radius in (26,31):
        pg.draw.circle(paper,pale,(cx,cy),round(radius*unit),1)
    for x in (-85,-69,-53,93,110,137):
        y=29+(x*7)%24
        path(sepia,(x-5,y),(x,y+3),(x+5,y))
    peaks=[(-144,102),(-102,64),(-89,73),(-78,61),(-67,65),(-26,17),
           (-8,33),(-2,33),(28,73),(44,62),(58,69),(76,53),(145,102)]
    pg.draw.polygon(paper,(241,222,182),[point(*p) for p in peaks])
    path(dark,*peaks)
    for x,y,span in ((-26,17,69),(-102,64,32),(76,53,30),(44,62,14)):
        for i in range(0,span,4):
            path(pale,(x+i*.81,y+i),(x+i*.71-6,y+i+7),(x+i*.72-4,y+i+8),
                 (x+i*.7-6-i*.15,y+i+11))
    path(dark,(-57,54),(-41,41),(-42,50),(-30,40),(-24,47),(-16,36),(-11,42))
    for i in range(9):
        x=-123+i*10
        y=90+4*i
        path(pale,(x,y),(x+31,y),(x+50,y+2))
        path(pale,(-x,y+1),(-x-19,y+1),(-x-31,y))
    for x,y,h in ((-68,105,31),(-93,111,49),(-115,114,70),(-138,119,44),(-104,117,51),
                   (104,109,45),(116,116,63),(129,115,44),(146,122,35),(83,102,28)):
        path(dark,(x,y-h),(x,y))
        for i in range(5,int(h*.9),3):
            for sign in (-1,1):
                path(dark if i%2 else sepia,(x,y-h+i-3),(x+sign*(i//4+1),y-h+i+4))
    for x,y,w in ((18,92,23),(-13,97,36),(49,98,21)):
        u=w//2
        path(dark,(x-u,y),(x-u,y-14),(x+u,y-14),(x+u,y),(x-u,y))
        path(dark,(x-u-4,y-14),(x,y-26),(x+u+4,y-14),(x-u-4,y-14))
        path(dark,(x+u-5,y-19),(x+u-5,y-28),(x+u-1,y-28),(x+u-1,y-17))
        for i in range(1,10,2):
            path(sepia,(x-i,y-25+i),(x+i,y-25+i))
        path(dark,(x-4,y),(x-4,y-9),(x+3,y-9),(x+3,y))
    for sign in (-1,1):
        path(dark,(sign*155,122),(sign*95,116),(sign*73,105),(sign*45,101),(0,101))
    _rule(term,pg.Rect(*point(-55,142),int(110*unit),1),point(0,142)[1])
