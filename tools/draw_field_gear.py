"""Build the original 64px field-kit catalog and its native source records."""
from __future__ import annotations
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
if __name__ == "__main__":sys.path.insert(0,str(ROOT))

from tools.import_generated_item_icons import PROVENANCE, SPRITES, ITEMS
from tools.field_gear import Plate, tailor, implements


def selected(row):
    return bool(row.get("equip_slot") or row.get("weapon_damage") or row.get("tool_power")
                or row.get("tool_qualities") or row["category"] in ("weapon","tool","armor","ammo")
                or row["id"]=="core:spoon_lure")


def draw(row):
    key=row["id"].split(":",1)[1]
    if key in ("crude_lockpick","tempered_lockpick","crude_hand_ties"):
        from tools.draw_road_kit import draw as draw_kit
        return draw_kit(key)
    art=Plate(key)
    slot=row.get("equip_slot")
    if slot in ("necklace","left_ring","earrings"):
        tailor.ornament(art,slot)
    elif slot:
        tailor.armor(art,slot)
    else:
        implements.portable(art)
    return art.finish()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build(write=False):
    catalog=json.loads(ITEMS.read_text('utf8'))
    rows={r['id']:r for r in catalog if selected(r)}
    manifest=json.loads(PROVENANCE.read_text('utf8'))
    for sheet in manifest["sheets"]:
        if sheet.get("generator") == "pixellab_native_atlas":
            for iid in sheet["item_ids"]:
                rows.pop(iid,None)
    # A native icon is its own source. Preserve the previous sheets as
    # independent sources for all unaffected items.
    sheets=[]
    for original in manifest['sheets']:
        ids=[iid for iid in original['item_ids'] if iid not in rows]
        if ids:
            sheets.append(dict(original,item_ids=ids))
    records={r['item_id']:r for r in manifest['items']}
    outputs={}
    unique=set()
    for iid,row in sorted(rows.items()):
        image=draw(row)
        raw=digest(image.tobytes())
        if raw in unique or not image.getbbox():
            raise ValueError("Duplicate or empty gear drawing "+iid)
        unique.add(raw)
        path=SPRITES/(row['asset']+".png")
        buffer=BytesIO()
        image.save(buffer,format='PNG')
        outputs[path]=buffer.getvalue()
        png=digest(outputs[path])
        sheet='field_kit_'+row['asset']
        sheets.append(dict(id=sheet,source=path.relative_to(ROOT).as_posix(),source_sha256=png,
                           source_size=[64,64],columns=1,rows=1,item_ids=[iid],
                           generator="deterministic_pillow_authoring"))
        records[iid]=dict(item_id=iid,asset=row['asset'],sprite_tag=row['sprite_tag'],
                          sheet_id=sheet,png_sha256=png,rgba_sha256=raw)
    if write:
        for path,png in outputs.items():
            path.write_bytes(png)
        manifest.update(sheets=sheets,items=list(records.values()))
        PROVENANCE.write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf8",newline="\n")
    print(f"{len(outputs)} native 64px equipment icons, all distinct.")


if __name__=='__main__':
    build(write='--write' in sys.argv)
