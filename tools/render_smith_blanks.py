"""Regenerate hot and cold rough forgings from the same dies used on the anvil."""
import json
from pathlib import Path
import sys

import pygame as pg

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from worldseed.config import DATA_DIR
from worldseed.ui import forge_art
from worldseed.systems.smith_patterns import is_pattern
from worldseed.content.registry import ContentRegistry


def main():
    registry=ContentRegistry.load(DATA_DIR)
    ids=sorted([r.id for r in registry.recipes.values() if is_pattern(r)] +
               [d.id for d in registry.designs.values() if d.station=="core:forge"])
    target=forge_art.ART/"smithing"
    target.mkdir(exist_ok=True)
    sheet=pg.Surface((672,88*((len(ids)+5)//6)),pg.SRCALPHA)
    for i,rid in enumerate(ids):
        for hot in range(2):
            block=pg.Surface((224,88),pg.SRCALPHA)
            forge_art.model(pg,block,(5,1,214,86),rid,[86]*16,[94 if hot else 0]*16)
            sheet.blit(pg.transform.smoothscale(block,(112,44)),(i%6*112,(i//6*2+hot)*44))
    (target/"dies.json").write_text(json.dumps({rid:i for i,rid in enumerate(ids)},indent=2)+"\n")
    pg.image.save(sheet,target/"blanks.png")
    print(len(ids),"patterns",sheet.get_size())


if __name__=="__main__":
    main()
