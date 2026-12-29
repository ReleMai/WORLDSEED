"""Export catalog thumbnails from the live modular facades and articulated rig."""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from worldseed.presentation.character_models import npc_look, model_surface
from worldseed.presentation.modular_facade import paint
from worldseed.presentation.portal_art import door_layout
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.frontier_sites import SITES
from worldseed.systems.outlaws import ROOT


def frontage(site):
    return BuildingShell('preview:'+site,'preview',site,'core:house',
                         tuple((x,y) for y in range(5) for x in range(5)),
                         (2,4),'door',0,'rectangle',(0,0,4,4))


def raider(index):
    role,weapon = (('raider','hook_blade') if index<5 else ('outrider','red_hatchet') if index<11
                   else ('lookout','brigand_bow') if index==11 else ('gaoler','gaoler_mace') if index==12
                   else ('fence','thorn_pike') if index<15 else ('chieftain','ruby_sword'))
    return SimpleNamespace(uid='bandit:preview:'+str(index),occupation=role,portrait_version=2,
                           sex='female' if index in (1,6,9,14,16,19) else 'male',
                           equipment={'hand':'core:'+weapon,
                                      'body':'core:rook_mail' if index>=15 else 'core:patched_jerkin'})


def catalog_frontage(pg, shell):
    """Pin preview rasterization for byte-exact exports on SSE and ARM hosts."""
    backend = pg.transform.get_smoothscale_backend()
    try:
        pg.transform.set_smoothscale_backend("GENERIC")
        return paint(pg, shell, 240, 240)
    finally:
        pg.transform.set_smoothscale_backend(backend)


def export():
    import pygame as pg
    path = ROOT/'building_shell_anchors.json'
    catalog = path.read_text(encoding='utf-8')
    for site in SITES:
        shell = frontage(site)
        image = catalog_frontage(pg,shell)
        pg.image.save(image,str(ROOT/'frontier'/(site+'.png')))
        box = [round(v*1000) for v in door_layout(shell,shell.entrance)]
        # Replace only these previews. Hand-tuned legacy records stay untouched.
        catalog,n = re.subn(r'("'+site+r'": \{"door_rect": )\[.*?\]',r'\g<1>'+json.dumps(box),catalog)
        if n!=1:
            raise ValueError('Expected one door anchor for '+site)
    path.write_text(catalog,encoding='utf-8',newline='\n')
    sim = SimpleNamespace(seed=b'outlaw-preview')
    for index in range(20):
        npc = raider(index)
        sprite = model_surface(pg,npc_look(sim,npc,npc.uid))
        pg.image.save(sprite,str(ROOT/'outlaws'/f'bandit_{index:02}.png'))


if __name__=='__main__':
    export()
