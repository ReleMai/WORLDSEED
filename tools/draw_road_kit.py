"""Author the road kit directly on the same 64-pixel grid as inventory art."""
from pathlib import Path
from PIL import Image, ImageDraw

SPRITES = Path(__file__).resolve().parents[1]/'worldseed/assets/sprites/items'
DARK = '#201721'
BRASS = ('#622c19','#ac5821','#ec9e39','#ffe69c')
HEMP = ('#71391e','#ac7137','#dbab63','#ffe4a2')
TWINE = ('#88654a','#cfa779','#f9dca7','#fff0ca')


def draw(key):
    image = Image.new('RGBA',(64,64))
    pen = ImageDraw.Draw(image)

    def loop(box,inks,weight):
        x,y,w,h = box
        for d,color in enumerate((DARK,*inks[:3])):
            pen.ellipse((x+d,y+d,w-d,h-d),outline=color,width=weight-2*d)
        pen.arc((x+2,y+2,w-2,h-2),190,287,inks[3],2)
        for a in range(184,535,22 if weight>=8 else 15):
            pen.arc((x+1,y+1,w-1,h-1),a,a+3,inks[0],weight-2)

    if key == 'rope':
        for y in (16,11,6):
            loop((6,y,55,y+37),HEMP,10)
        for i,c in enumerate((DARK,*HEMP[:3])):
            pen.line((40,34,53,53),c,width=11-i*2)
        for x,y in ((40,39),(44,44),(48,49),(51,53)):
            pen.line((x-2,y+1,x+3,y-3),HEMP[1],1)
        for x in range(50,59,2):
            pen.line((53,51,x,58-(x-50)//3),HEMP[x%3],2)
    elif key == 'crude_hand_ties':
        loop((4,26,34,57),HEMP,8)
        loop((29,6,59,37),HEMP,8)
        for j,ink in enumerate((DARK,*HEMP)):
            pen.line((22,33,36,19),ink,width=10-j*2)
            pen.line((31,41,41,31),ink,width=10-j*2)
        for x in (24,28,32):
            pen.line((x,24,x+9,36),DARK,6)
            pen.line((x,24,x+9,36),HEMP[2],3)
            pen.line((x,24,x+6,31),HEMP[3],1)
    elif key == 'string':
        pen.line((38,45,50,51,56,49,58,43),DARK,5)
        pen.line((38,45,50,51,56,49,58,43),TWINE[2],2)
        for x,y in ((6,38),(32,9)):
            pen.polygon(((x+1,y+3),(x+4,y),(x+22,y+16),(x+18,y+21)),DARK)
            pen.line((x+4,y+3,x+18,y+17),'#a7582a',4)
            pen.line((x+5,y+3,x+16,y+12),'#e19542',2)
        for i in range(21):
            x,y=12+i,36-i
            pen.line((x,y,x+15,y+14),DARK,5)
            pen.line((x,y,x+15,y+14),TWINE[i%3],3)
            pen.line((x+5,y+5,x+9,y+8),TWINE[3])
        pen.line((14,40,29,14),DARK,4)
        pen.line((14,40,29,14),TWINE[2],2)
    else:
        fine=key=='tempered_lockpick'
        tip=(53,7,58,8,55,14,53,11,28,37) if fine else (50,12,57,10,53,17,49,17,29,38)
        pen.line((27,38,*tip),DARK,7,joint='curve')
        pen.line((27,38,*tip),'#70a2b6' if fine else '#928c80',4,joint='curve')
        pen.line((29,35,tip[0],tip[1]),'#d7f3f2',2)
        pen.line((tip[0],tip[1],tip[2],tip[3]),'#e9ffff',1)
        for j,ink in enumerate((DARK,*BRASS[:3])):
            pen.line((12,51,29,34),ink,13-2*j)
        if fine:
            loop((5,42,21,58),BRASS,7)
            for x in (20,25,30):
                pen.line((x-4,59-x,x+4,67-x),DARK,4)
                pen.line((x-4,59-x,x+4,67-x),BRASS[3],2)
            pen.ellipse((19,39,24,44),fill='#17bfa7',outline=DARK)
        else:
            for x in range(10,28,3):
                pen.line((x-3,59-x,x+4,66-x),DARK,3)
                pen.line((x-3,59-x,x+4,66-x),HEMP[2],2)
                pen.line((x-3,58-x,x+1,62-x),HEMP[3],1)
    return image


if __name__ == '__main__':
    for key in ('rope','string','crude_hand_ties','crude_lockpick','tempered_lockpick'):
        draw(key).save(SPRITES/(key+'.png'))
