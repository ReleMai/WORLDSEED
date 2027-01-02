"""Rebuild the heraldry and personal standing atlases from original game art."""
from pathlib import Path
import pygame as pg

ROOT=Path(__file__).resolve().parents[1]/"worldseed/assets"
MARKS=("iron_sword mint_book wheat stone_axe copper_coin smoked_fish sledgehammer iron_pick "
       "clay_pot woven_cloth red_wine short_bow medical_herb leather_glove iron_heater_shield "
       "feather key rustic_bread").split()
FIELDS=("9e3337","267575","446436","314471","6e3361","85402e",
        "8f5226","28364f","22634d","512d38","683489","275372")


def shield(i,icon):
    s=pg.Surface((40,44),pg.SRCALPHA)
    shape=[(2,3),(11,4),(20,0),(29,4),(37,3),(37,24),(33,32),(20,42),(7,32),(2,24)]
    if i%3==1:
        shape=[(1,6),(20,1),(38,6),(36,30),(29,38),(20,41),(10,38),(3,30)]
    if i%3==2:
        shape=[(3,1),(36,1),(36,30),(20,43),(3,30)]
    field=pg.Color("#"+FIELDS[i])
    gold="#ffcf70" if i%4!=2 else "#d6ede6"
    pg.draw.polygon(s,field,shape)
    for y in range(44):
        for x in range(40):
            if s.get_at((x,y)).a:
                lit=(x<20,x+y<40,y<20,(x//7+y//7)%2,abs(20-x)<6,abs(20-x)+y<30)[i//2]
                s.set_at((x,y),field.lerp(pg.Color("#040c1c"),.33*(not lit)+.14*y/44))
    for width,ink in ((5,"#211624"),(3,"#945225"),(1,gold)):
        pg.draw.lines(s,ink,True,shape,width)
    for x in (7,32):
        pg.draw.circle(s,gold,(x,8),1)
    for k in range(1+i//4):
        pg.draw.circle(s,gold,(20-(i//4)*4+8*k,32),1)
    icon=icon.subsurface(icon.get_bounding_rect(24))
    scale=23/max(icon.get_size())
    icon=pg.transform.smoothscale(icon,tuple(max(1,int(v*scale)) for v in icon.get_size()))
    pos=icon.get_rect(center=(20,19))
    outline=pg.mask.from_surface(icon,46).to_surface(setcolor="#241728",unsetcolor=(0,0,0,0))
    for dx,dy in ((0,1),(1,0),(-1,0),(0,-1),(0,2)):
        s.blit(outline,pos.move(dx,dy))
    s.blit(icon,pos)
    return s


def ties():
    sheet=pg.Surface((9*20,20),pg.SRCALPHA)
    for i in range(9):
        s=sheet.subsurface((i*20,0,20,20))
        dark="#43262b"
        gold="#ffc44c"
        if i==0:
            pg.draw.polygon(s,"#ffd494",[(1,8),(7,4),(18,9),(12,16),(7,15)])
            pg.draw.polygon(s,"#b57147",[(4,11),(10,5),(17,6),(16,13),(11,9),(7,12)])
            for x,c in ((0,"#17615a"),(16,"#993640")):
                pg.draw.rect(s,c,(x,5,4,10))
            for x in (6,9,12):
                pg.draw.line(s,dark,(x,12),(x+2,15))
        elif i==1:
            pg.draw.polygon(s,"#bb3b39",[(3,1),(17,1),(12,12),(8,12)])
            pg.draw.circle(s,gold,(10,12),6)
            pg.draw.circle(s,"#a3541f",(10,12),4,1)
            pg.draw.line(s,"#fff4bc",(8,11),(11,9),2)
        elif i==2:
            for x in (6,13):
                pg.draw.circle(s,"#d6284d",(x,7),5)
            pg.draw.polygon(s,"#d6284d",[(1,8),(18,8),(10,18)])
            pg.draw.line(s,"#ffdec3",(4,6),(6,4),2)
        elif i==3:
            pg.draw.circle(s,"#fff1cb",(10,8),7)
            pg.draw.rect(s,"#edd8a7",(6,12,9,5))
            for x in (7,13):
                pg.draw.circle(s,dark,(x,9),2)
            for x in (8,11):
                pg.draw.line(s,dark,(x,15),(x,17))
        else:
            color=("#8585ae","#b9543e","#c38f54","#49846b","#ae762a")[i-4]
            pg.draw.circle(s,color,(10,10),8)
            pg.draw.circle(s,gold,(10,10),7,1)
            for x in range(5,16,4):
                pg.draw.rect(s,"#fff2c4",(x,10-i+5,2,3+i-5))
            pg.draw.arc(s,dark,(6,10,9,5),*( (0,3.14) if i<6 else (3.14,6.28)),2)
            if i==8:
                pg.draw.polygon(s,gold,[(3,0),(7,3),(10,0),(13,3),(17,0),(15,6),(5,6)])
        mask=pg.mask.from_surface(s)
        for pt in mask.outline():
            s.set_at(pt,dark)
    return sheet


if __name__=="__main__":
    sheet=pg.Surface((480,44*len(MARKS)),pg.SRCALPHA)
    for row,mark in enumerate(MARKS):
        icon=pg.image.load(ROOT/"sprites/items"/(mark+".png"))
        for i in range(12):
            sheet.blit(shield(i,icon),(i*40,row*44))
    pg.image.save(sheet,ROOT/"gatehouse/badges.png")
    pg.image.save(ties(),ROOT/"gatehouse/ties.png")
