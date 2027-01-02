"""Run from the project root with python -m tools.art_review. See docs/reference/ART_REVIEW.md."""
from pathlib import Path
from PIL import Image,ImageFont,ImageDraw
import io,base64,ast,json,re,math,argparse,hashlib
from worldseed.systems.interior_furnishing import furnishing_catalog
parser=argparse.ArgumentParser(description="Build an offline art vote from a folder of captures and live fixture frames")
parser.add_argument("screens",type=Path,help="Directory of PNG captures. Missing captures are skipped")
parser.add_argument("out",type=Path)
parser.add_argument("--choices",type=Path,help="Previous exported decisions")
args=parser.parse_args()
out=args.out
out.mkdir(exist_ok=True,parents=True)
selected=set()
def key(s):
    return re.sub("[^a-z0-9]","",s.lower().removesuffix("_piece"))
if args.choices:
    for line in args.choices.read_text(encoding="utf-8-sig").splitlines():
        parts=re.split(r"\s{2,}",line.strip())
        if len(parts)>=3:
            selected.add((parts[0][0],key(parts[2])))
a=Path('worldseed/assets')
def cap(n):return n.removeprefix('core:').removesuffix('_piece').replace('_',' ').replace('-',' ').title()
def label(d,x,y,t,size=16,fg='#f6dfad',bold=False):
    f=ImageFont.truetype('C:/Windows/Fonts/'+('segoeuib' if bold else 'segoeui')+'.ttf',size)
    d.text((x,y),t,font=f,fill=fg,anchor='lm')
menu=[]
for g,labels in {
'Start':'home|options|help|world|survivor|training|attributes|skills|talents|review|generation',
'Field':'pause|inventory|equipment|health|combat|rest|attribute book|skill book|journal|atlas|world console|history|factions',
'Craft':'build|crafting|workshops|discovery|salvaging|farming|hunting|butchery|cook|preserve',
'Town':'conversation|town|personal|trade|lodging|rent|room|town lots|properties|owned'
}.items():
    for f in labels.split('|'):
        name=dict(home='Title',world='World setup',survivor='Appearance',town='Local questions',trade='Trade topics',owned='Deed holder',properties='Purchase',room='Room activity',hunting='Sneak',rent='Confirm stay').get(f,cap(f))
        menu.append(('M%02d'%(len(menu)+1),g,name,args.screens/(f+'.png')))
menu=[r for r in menu if r[3].is_file()]
extra=set()
for f in [Path('worldseed/app.py'),*Path('worldseed/ui').glob('*.py')]:
    for n in ast.walk(ast.parse(f.read_text(encoding='utf-8-sig'))):
        if isinstance(n,ast.Call):
            args=[k.value for k in n.keywords if k.arg=='presentation']
            if getattr(n.func,'id',None)=='RouteState' and n.args: args.append(n.args[0])
            for m in args:
                if isinstance(m,ast.Constant) and isinstance(m.value,str) and re.fullmatch('[-a-z0-9_]{3,42}',m.value):
                    extra.add(cap(m.value))
extra-=set(row[2] for row in menu)
routes=[('R%03d'%i,'Additional routes',n,None) for i,n in enumerate(sorted(extra),1)]
furn=[];seen=set()
def append(g,n,path):
    if path.is_file() and path not in seen:
        seen.add(path)
        furn.append(('F%03d'%(1+len(furn)),g,cap(n),path))
j=json.loads((a/'visuals.json').read_text())
for k,g in [('interiors','Furnishings'),('interior_stairs','Stairs'),('settlement_pieces','Yard'),('structures','Structures'),('containers','Storage')]:
    for name,f in sorted(j[k].items()):
        append(g,name,Path('worldseed')/f)
for f in sorted((a/'lamps').glob('*.png')):append('Lamps',f.stem,f)
for k in ['interiors','settlement','structures','containers','freight','monuments','field']:
    for f in sorted((a/'sprites'/k).rglob('*.png')):
        if not any(z in f.stem for z in ['floor','wall_tile','wallpaper','plank_texture']):
            append(cap(k)+' variants',f.stem,f)
missing=set(furnishing_catalog()['pieces'])-set(j['interiors'])-set(j['settlement_pieces'])
from worldseed.presentation.fixture_art import fixture_source
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.visuals import VisualRegistry
import pygame as pg
pg.display.init()
pg.display.set_mode((1,1),pg.HIDDEN)
visuals=VisualRegistry.load_default()
materials=GpuMaterialSource(pg,visuals=visuals)
v=out/'rendered'
v.mkdir(exist_ok=True)
for iid in sorted(set(furnishing_catalog()['pieces']) | set(j['interiors'])):
    plate=fixture_source(materials,visuals,iid)
    if plate:
        path=v/(iid[5:]+'.png')
        Image.frombytes('RGBA',plate[-2:],plate[2]).save(path)
        append('In game',iid,path)
    elif iid in missing:print('unresolved',iid)
# Prefer the actual game view. Preserve the original IDs in the decision record.
priority={"In game":0,"Furnishings":1}
live={}
for row in sorted(furn,key=lambda r:priority.get(r[1],2)):
    live.setdefault(key(row[2]),row)
furn=sorted(live.values())
print(len(menu),len(routes),len(furn),len(missing),str(missing)[:200])
def rgb(p):
    im=Image.open(p).convert('RGBA')
    base=Image.new('RGB',im.size,'#253d37')
    base.paste(im,mask=im.getchannel('A'))
    return base
cache={}
def board(title,desc,rows,cols,w,h,file,more=()):
    top=94
    y1=top+math.ceil(len(rows)/cols)*(h+49)
    page=Image.new('RGB',(cols*w+28,y1+23+(60+math.ceil(len(more)/4)*23 if more else 0)),'#0e201e')
    d=ImageDraw.Draw(page)
    label(d,24,32,title,30,bold=True)
    label(d,25,69,desc,17,'#b2ccbb')
    for i,(uid,g,n,p) in enumerate(rows):
        x=18+i%cols*w;y=top+i//cols*(h+49)
        im=rgb(p)
        if uid[0]=='F' and im.width>im.height*3 and im.width%4==0 and 'skydive' in str(p):im=im.crop((0,0,im.width//4,im.height))
        scale=min((w-8)/im.width,h/im.height)
        d.rectangle((x,y,x+w-9,y+h+34),'#1c3430')
        m=im.resize(tuple(round(v*scale) for v in im.size),Image.Resampling.LANCZOS if scale<1 else Image.Resampling.NEAREST)
        page.paste(m,(x+(w-8-m.width)//2,y+(h-m.height)//2))
        label(d,x+5,y+h+15,uid,14,'#efb657',True)
        label(d,x+53,y+h+15,n,min(16,max(10,int(1.73*(w-68)/len(n)))),'#fcf3da',True)
        if uid[0] in 'MF':
            buf=io.BytesIO()
            im.thumbnail((1120,630) if uid[0]=='M' else (480,320))
            im.save(buf,'WEBP',quality=88)
            cache[uid]='data:image/webp;base64,'+base64.b64encode(buf.getvalue()).decode()
    if more:
        label(d,22,y1+18,'Additional routes   /   names only',20,bold=True)
        for i,(uid,g,n,p) in enumerate(more):
            label(d,23+(i%4)*w,y1+54+i//4*23,uid+'     '+n,14)
    page.save(out/file)
board('WORLDSEED    /    Menu review',f'{len(menu)} game captures     •     Use the numbers or open review.html to mark screens for a redraw.',menu,4,424,234,'menus.png',routes)
board('WORLDSEED    /    Furniture & fixtures',f'{len(furn)} art and in-game views     •     Interior furniture, workstations, yard pieces, lights, storage and structures. Variants are numbered separately.',furn,8,223,121,'furniture.png')
rows=menu+furn+routes
website="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>WORLDSEED • Art review</title>
<style>body{background:#10201e;color:#fff6de;font:16px system-ui;margin:0 3%}h1{font:30px Georgia}header{position:sticky;top:0;background:#10201ef5;padding:9px 0;z-index:2}main{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr))}article{background:#233934;border:2px solid transparent;border-radius:7px}label{display:block;cursor:pointer;padding:11px}article:has(:checked){border-color:#e9b94d}img{width:100%;height:180px;object-fit:contain;cursor:zoom-in;background:#1c322f}input,select,button{background:#305047;border:1px solid #7d9f8f;border-radius:6px;padding:9px;font:inherit;margin:2px;color:white;max-width:92%}input[type=checkbox]{width:20px;height:20px;accent-color:gold;vertical-align:middle}summary,button{cursor:pointer}button:hover{background:#5b6638}strong{color:#ffd994}dialog{background:#1c322f;color:white;padding:10px;max-width:90vw}dialog img{height:auto;max-height:80vh;width:auto;max-width:90vw;cursor:zoom-out}small{color:#bed0bf}#out{width:100%;height:140px}</style>
<h1>WORLDSEED &nbsp; / &nbsp; Art review</h1>Tap an image to zoom. Check the names you want redrawn, then save the list or copy the selection below.
<header><select id=group><option value="">All categories</option></select><input id=q placeholder="Find a screen or object"><button id=all>Select all shown</button><button id=clear>Clear shown</button><button id=save>Save list</button> <strong id=count></strong></header>
<details><summary>Selected names for Codex</summary><textarea id=out readonly></textarea></details>
<p><small>M — captured screens &nbsp; • &nbsp; F — art files &nbsp; • &nbsp; R — additional route names without captures</small></p><main></main>
<dialog><button>Close</button><br><img alt="Full preview"></dialog>
<script>
const $=s=>document.querySelector(s), grid=$('main'), dialog=$('dialog'), group=$('#group'), q=$('#q'), rows=DATA;
for (let g of new Set(rows.map(r=>r[1])))group.add(new Option(g,g));
let selected=new Set(SELECTION);try{selected=new Set(JSON.parse(localStorage.getItem('art-FORMHASH')||JSON.stringify([...selected])))}catch(e){}
function update(){let t=rows.filter(([id])=>selected.has(id)).map(([id,g,n,p])=>[id,g,n,p].join('  ')).join('\\n');$('#out').value=t;$('#count').textContent=selected.size+' selected';try{localStorage.setItem('art-FORMHASH',JSON.stringify([...selected]))}catch(e){}}
function draw(){grid.replaceChildren(); for(let [id,g,n,p,src] of rows){
 if(group.value&&group.value!=g||![id,g,n,p].join(' ').toLowerCase().includes(q.value.toLowerCase()))continue;
 let a=document.createElement('article');a.innerHTML='<label><input type=checkbox><strong></strong> <span></span><br><small></small></label>';let c=a.querySelector('input');c.value=id;c.checked=selected.has(id);c.onchange=()=>{if(c.checked)selected.add(id);else selected.delete(id);update()};
 a.querySelector('span').textContent=n;a.querySelector('small').textContent=g+(id[0]=='F'?'  /  '+p.split('/').slice(-2).join('/'):'');a.querySelector('strong').textContent=' '+id;
 if(src){let img=new Image();img.alt=n;img.loading='lazy';img.src=src;img.onclick=()=>{dialog.querySelector('img').src=src;dialog.showModal()};a.prepend(img)}
 grid.append(a)}update()}
dialog.onclick=()=>dialog.close();group.onchange=q.oninput=draw;for (let op of ['all','clear'])$('#'+op).onclick=()=>{for(let c of grid.querySelectorAll('input')){c.checked=op=='all';if(c.checked)selected.add(c.value);else selected.delete(c.value)}update()};
$('#save').onclick=()=>{let a=document.createElement('a');a.href=URL.createObjectURL(new Blob([$('#out').value],{type:'text/plain'}));a.download='worldseed-redesign.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000)};draw()
</script>"""
ids=[uid for uid,_,name,_ in rows if (uid[0],key(name)) in selected]
website=website.replace("SELECTION",json.dumps(ids)).replace("FORMHASH",hashlib.sha256(str([(r[0],r[2]) for r in rows]).encode()).hexdigest()[:14])
print("Selected",len(ids),"out of",len(rows))
(out/'review.html').write_text(website.replace('DATA',json.dumps([(id,g,n,('core:'+f.stem if f.parent==v else f.as_posix()) if id.startswith('F') else '',cache.get(id,'') ) for id,g,n,f in rows])),encoding='utf8')
(out/'index.tsv').write_text("ID\tCategory\tName\tSprite\n"+''.join(f"{id}\t{g}\t{n}\t{('core:'+f.stem if f.parent==v else f.as_posix()) if id.startswith('F') else ''}\n" for id,g,n,f in rows),encoding='utf8')
