"""Fieldwork on a 64-pixel grid, with posts rooted along actual wall runs."""
from .civic_art import INK, GILT, block, shade, oak

CORD = (203,161,102)
HIDE = (122,72,43)


def stake(pg,s,x,base,height,seed):
    d=pg.draw
    tip=base-height
    color=shade(HIDE,(x*3+seed*19)%34-15)
    d.polygon(s,INK,[(x-6,base),(x-6,tip+12),(x,tip),(x+6,tip+12),(x+6,base)])
    d.rect(s,color,(x-5,tip+11,10,height-11))
    d.polygon(s,CORD,[(x-5,tip+12),(x,tip+2),(x+4,tip+12)])
    d.polygon(s,shade(color,32),[(x+1,tip+3),(x+4,tip+12),(x,tip+12)])
    d.line(s,shade(color,42),(x-4,tip+12),(x-4,base-3))
    for off in (-2,1,3):
        y=tip+15+(x+off*5+seed)%9
        d.line(s,shade(color,-27),(x+off,y),(x+off-1,base-4))


def wall(pg,s,shape,variant):
    d=pg.draw
    h=s.get_height()
    if 'n' in shape:
        # Receding course sits behind the transverse row at a north corner.
        for i in range(4):
            stake(pg,s,32+(i%2)*2,h-60+i*8,h-19,variant+i)
    if 'w' in shape or 'e' in shape:
        a,b= (0 if 'w' in shape else 26), (64 if 'e' in shape else 38)
        for x in range(a+3,b,11):
            stake(pg,s,x,h-1,h-3-(x+7*variant)%9,variant)
        for y in (24,h-18):
            block(pg,s,(a-1,y,b-a+2,8),(88,52,35),0)
            for x in range(a+4,b,11):
                d.circle(s,INK,(x,y+4),2)
                d.circle(s,(181,165,139),(x,y+3),1)
    if 's' in shape or shape=='ns':
        for i in range(4):
            stake(pg,s,32+(i%2)*2,h-31+i*10,h-34,variant+i)
        for x in (23,41):
            block(pg,s,(x-3,3,6,h),(86,51,30))
            for y in range(11,h,18):
                d.line(s,CORD,(x-2,y),(x+2,y+2))
                d.line(s,CORD,(x-2,y+2),(x+2,y))
    elif 'n' in shape:
        stake(pg,s,33,h-1,h+1,variant)
        for y in (20,h-20):
            for i in range(3):
                d.line(s,CORD,(27,y+i*2),(39,y+i*2+3))


def gate(pg,s):
    d=pg.draw
    h=s.get_height()
    for x in (6,57):
        stake(pg,s,x,h,h-2,0)
        for y in (23,42,h-20):
            block(pg,s,(x-6,y,13,7),(73,67,59))
            d.circle(s,CORD,(x,y+2),1)
    for y in (17,28):
        block(pg,s,(0,y,64,10),HIDE)
    for x in (4,57):
        for y in range(15,34,5):
            d.line(s,CORD,(x-2,y),(x+5,y+2),2)
    d.polygon(s,INK,[(19,19),(46,19),(43,43),(32,49),(21,43)])
    d.polygon(s,(114,50,32),[(21,21),(44,21),(41,41),(32,47),(23,41)])
    for i in (-1,1):
        d.line(s,CORD,(32+8*i,26),(32-6*i,40),2)


def cage(pg,s,h):
    d=pg.draw
    d.rect(s,INK,(6,10,52,h-12))
    d.rect(s,(46,33,26),(9,17,46,h-23))
    for x in range(13,59,7):
        block(pg,s,(x,9,4,h-14),(92,89,82))
    for x in (2,52):
        oak(pg,s,x,5,10,h-5)
    for y in (5,h//2,h-10):
        block(pg,s,(0,y,64,8),HIDE)
        for x in (6,57):
            d.circle(s,INK,(x,y+4),2)
            d.circle(s,(170,151,115),(x,y+3),1)
    d.circle(s,INK,(32,h//2-1),6,3)
    d.circle(s,CORD,(32,h//2-1),5,2)
    block(pg,s,(27,h//2-1,11,11),(157,109,49))
    d.circle(s,INK,(32,h//2+4),2)
    for x in range(3,60,10):
        block(pg,s,(x,0,9,6),(97,61,40))


def board(pg,s,h):
    d=pg.draw
    for x in (6,48):
        oak(pg,s,x,16,10,h-16)
    d.rect(s,INK,(2,11,60,h-26))
    for y in range(13,h-17,9):
        block(pg,s,(4,y,56,8),shade(HIDE,y%17-9))
    for x,y in ((6,20),(35,31),(18,16)):
        block(pg,s,(x,y,24,31),(218,186,132))
        d.circle(s,(99,63,40),(x+12,y+11),5)
        d.ellipse(s,(99,63,40),(x+5,y+15,15,6))
        for j in (23,25):
            d.line(s,(108,65,41),(x+4,y+j),(x+18,y+j))
        d.circle(s,(137,43,31),(x+11,y+2),2)
    block(pg,s,(0,6,64,9),INK)
    for i in range(0,64,11):
        block(pg,s,(i,3,10,9),(101,74,61))


def fire(pg,s,h):
    d=pg.draw
    for i in range(10):
        y=h-19-(i%2)*5
        d.ellipse(s,INK,(2+5*i,y,14,13))
        d.ellipse(s,(108,97,77),(3+5*i,y,12,10))
    for sign in (-1,1):
        a,b=(32-19*sign,h-12),(32+14*sign,h-30)
        d.line(s,INK,a,b,11)
        d.line(s,HIDE,a,b,7)
    for x in (16,41,23,32):
        y=h-15
        tip=6+(x*9)%17
        for i,c in enumerate(((129,51,28),(204,74,25),(247,150,36),(253,208,78))):
            w=12-i*2
            t=tip+i*8
            d.polygon(s,c,[(x,y),(x-w,y-12),(x-3,t+10),(x-6,t),(x+6,t+11),(x+w,y-16)])
    for x in (21,27,41):
        d.line(s,GILT,(x,x%9+1),(x-1,x%9+4))


def midden(pg,s,variant):
    """Discarded wheel, splinters, torn cloth and a broken crock."""
    d=pg.draw
    h=s.get_height()
    d.ellipse(s,(36,25,23,108),(7,h-17,52,14))
    for i in range(17):
        x=6+(i*13+i*i*5+variant*11)%49
        y=10+(i*5+i*i*2+variant*7)%(h-13)
        c=(HIDE,(133,124,102),(165,91,56),CORD)[(i+variant)%4]
        d.ellipse(s,INK,(x-2,y-3,9,6))
        d.ellipse(s,c,(x-1,y-2,7,4))
        d.line(s,shade(c,35),(x,y-2),(x+3,y-2))
    for a,b in (((9,17),(39,9)),((22,11),(55,25))):
        d.line(s,INK,a,b,6)
        d.line(s,(166,119,69),a,b,4)
        d.line(s,(102,67,41),a,b)
    if variant%2==0:
        d.circle(s,INK,(20,12),11,4,draw_top_left=True,draw_top_right=True,draw_bottom_left=True)
        d.circle(s,HIDE,(20,12),10,2,draw_top_left=True,draw_top_right=True,draw_bottom_left=True)
        for end in ((13,6),(26,6),(13,19)):
            d.line(s,CORD,(20,12),end,2)
        d.circle(s,INK,(20,12),3)
    d.polygon(s,(91,89,57),[(24,19),(38,10),(47,18),(36,22),(32,20),(27,23)])
    d.line(s,(141,126,76),(25,18),(37,12),2)
    d.ellipse(s,INK,(40,8,13,13))
    d.ellipse(s,(174,86,48),(41,9,11,11))
    d.ellipse(s,INK,(43,8,8,5))
    d.line(s,CORD,(44,8),(49,8))
    d.line(s,INK,(47,13),(43,18))


def draw(pg,s,piece,variant):
    h=s.get_height()
    if piece.startswith('core:camp_wall_'):
        wall(pg,s,piece.rsplit('_',1)[1],variant)
    elif piece=='core:camp_gate':
        gate(pg,s)
    elif piece=='core:camp_cage':
        cage(pg,s,h)
    elif piece=='core:bounty_board':
        board(pg,s,h)
    elif piece=='core:camp_bonfire':
        fire(pg,s,h)
    elif piece=='core:camp_sleep_tent':
        d=pg.draw
        d.polygon(s,INK,[(0,h-4),(25,5),(47,9),(63,h-2)])
        d.polygon(s,(159,124,77),[(5,h-7),(25,8),(45,11),(60,h-5)])
        d.polygon(s,(95,83,49),[(25,8),(46,11),(61,h-5),(49,h-4)])
        d.polygon(s,INK,[(16,h-5),(25,28),(35,h-6)])
        for x in (7,43,58):
            d.line(s,CORD,(25,8),(x,h-5))
            block(pg,s,(x-2,h-9,4,9),HIDE)
        d.line(s,INK,(22,5),(46,9),4)
    elif piece=='core:camp_trash':
        midden(pg,s,variant)
    return s
