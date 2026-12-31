#!/usr/bin/env python3
"""Build an interactive HTML gallery for extracted Amerzone VR backgrounds.

Usage:
    python make_gallery.py <extract_dir>

<extract_dir> is the folder written by extract_amerzone.py (vrs.json + chapter
PNGs), optionally with scenes.json from extract_scenes.py.  Writes thumbnails,
contact sheets and gallery.html inside it.

Requires Pillow for thumbnail/contact-sheet generation (pip install pillow).
"""
import json
import math
import os
import sys

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None


def build_gallery(extract_dir, out_path=None):
    if Image is None:
        raise RuntimeError("Pillow is required for make_gallery.py (pip install pillow)")
    extract_dir = os.path.abspath(extract_dir)
    with open(os.path.join(extract_dir, "vrs.json"), encoding="utf-8") as f:
        vrs = json.load(f)
    scenes_data = None
    scenes_path = os.path.join(extract_dir, "scenes.json")
    if os.path.isfile(scenes_path):
        with open(scenes_path, encoding="utf-8") as f:
            scenes_data = json.load(f)
    scene_by_id = {s["id"]: s for s in (scenes_data or {}).get("scenes", [])}
    scene_by_lower = {k.lower(): s for k, s in scene_by_id.items()}

    thumbs_dir = os.path.join(extract_dir, "thumbs")
    contacts_dir = os.path.join(extract_dir, "contacts")
    os.makedirs(thumbs_dir, exist_ok=True)
    os.makedirs(contacts_dir, exist_ok=True)
    try:
        font = ImageFont.truetype("arial.ttf", 12)
    except Exception:
        try:
            font = ImageFont.load_default()
        except Exception:
            font = None

    items = []
    for v in vrs.get("vrs", []):
        chapter = v.get("chapter") or "_root"
        file = v["file"]
        stem = os.path.splitext(file)[0]
        png_rel = v["output"].replace("\\", "/")
        src = os.path.join(extract_dir, *png_rel.split("/"))
        scene_id = (chapter + "/" + stem).lower() if chapter != "_root" else None
        scene = scene_by_lower.get(scene_id) if scene_id else None
        sid = scene["id"] if scene else ((chapter + "/" + stem.lower()) if chapter != "_root" else "_root/" + stem.lower())
        thumb_rel = "thumbs/%s/%s.jpg" % (chapter, stem)
        thumb_path = os.path.join(extract_dir, *thumb_rel.split("/"))
        os.makedirs(os.path.dirname(thumb_path), exist_ok=True)
        with Image.open(src) as im:
            im = im.convert("RGB")
            if v["kind"] == "pano" and im.size == (2048, 1536):
                preview = im.crop((512, 512, 1024, 1024)).resize((256, 256), Image.LANCZOS)
            else:
                preview = im.copy()
                preview.thumbnail((256, 192), Image.LANCZOS)
            canvas = Image.new("RGB", (256, 256), (0, 0, 0))
            canvas.paste(preview, ((256 - preview.width) // 2, (256 - preview.height) // 2))
            canvas.save(thumb_path, "JPEG", quality=84)
        zones = scene["zones"] if scene else []
        tests = scene["tests"] if scene else []
        links = scene["links"] if scene else []
        items.append({
            "id": sid, "chapter": chapter, "file": file, "stem": stem,
            "kind": v["kind"], "dims": [v["width"], v["height"]],
            "out_dims": v.get("output_size", [v["width"], v["height"]]),
            "quality": v.get("quality"), "anims": len(v.get("animations", [])),
            "animation_names": [a.get("name", "") for a in v.get("animations", [])],
            "png": png_rel, "thumb": thumb_rel,
            "warped": bool(scene and scene.get("warped")),
            "zones": zones, "tests": tests, "links": links,
        })
    items.sort(key=lambda x: (x["chapter"], x["file"].lower()))

    # contact sheets per chapter/kind (up to 40 per page)
    COLS, ROWS, CW, CH, IMG_H = 5, 8, 250, 205, 170
    by_group = {}
    for it in items:
        by_group.setdefault((it["chapter"], it["kind"]), []).append(it)
    contact_files = []
    for (chapter, kind), group in sorted(by_group.items()):
        for page, start in enumerate(range(0, len(group), COLS * ROWS), start=1):
            chunk = group[start:start + COLS * ROWS]
            rows = math.ceil(len(chunk) / COLS)
            sheet = Image.new("RGB", (COLS * CW, max(rows, 1) * CH), (16, 20, 24))
            draw = ImageDraw.Draw(sheet)
            for i, it in enumerate(chunk):
                cx = (i % COLS) * CW
                cy = (i // COLS) * CH
                with Image.open(os.path.join(extract_dir, *it["thumb"].split("/"))) as th:
                    th = th.convert("RGB")
                    th.thumbnail((CW - 12, IMG_H), Image.LANCZOS)
                    sheet.paste(th, (cx + (CW - th.width) // 2, cy + (IMG_H - th.height) // 2))
                label = it["file"]
                if len(label) > 28:
                    label = label[:26] + ".."
                draw.text((cx + 6, cy + IMG_H + 4), label, fill=(220, 225, 230), font=font)
                draw.text((cx + 6, cy + IMG_H + 19), kind + " " + "x".join(map(str, it["dims"])), fill=(130, 145, 160), font=font)
            name = "contact_%s_%s_%d.jpg" % (chapter, kind, page)
            sheet.save(os.path.join(contacts_dir, name), "JPEG", quality=88)
            contact_files.append(name)

    if out_path is None:
        out_path = os.path.join(extract_dir, "gallery.html")
    data = {"items": items, "contacts": contact_files, "has_scenes": scenes_data is not None}
    html = GALLERY_HTML.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html)
    return out_path


GALLERY_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Amerzone VR card gallery</title>
<style>
:root{color-scheme:dark} *{box-sizing:border-box}
body{margin:0;background:#101418;color:#e6edf3;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;font-size:14px}
header{position:sticky;top:0;z-index:5;background:#161b22ee;backdrop-filter:blur(6px);border-bottom:1px solid #30363d;padding:12px 20px}
h1{margin:0 0 2px;font-size:20px;font-weight:600}.sub{color:#8b949e;font-size:13px}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:10px}
input,select,button{background:#0d1117;border:1px solid #30363d;color:#e6edf3;border-radius:6px;padding:7px 10px;font-size:13px}
input[type=search]{width:260px} select,button{cursor:pointer} button:hover{border-color:#6cb6ff}
.count{margin-left:auto;color:#8b949e}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;padding:18px 20px 40px}
.tile{background:#161b22;border:1px solid #30363d;border-radius:8px;overflow:hidden;cursor:pointer;transition:border-color .12s,transform .12s}
.tile:hover{border-color:#6cb6ff;transform:translateY(-1px)}
.tile img{display:block;width:100%;aspect-ratio:1/1;object-fit:contain;background:#000}
.tile .meta{padding:7px 9px 8px}.tile .id{font-weight:600;font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.badges{display:flex;flex-wrap:wrap;gap:4px;margin-top:5px}
.badge{font-size:11px;color:#9fb0c0;background:#21262d;border:1px solid #30363d;border-radius:10px;padding:1px 7px;white-space:nowrap}
.badge.stack{color:#d2a8ff;border-color:#4c3575}.badge.hot{color:#ffd580;border-color:#5c4a1e}
.badge.link{color:#7ee787;border-color:#24623a}
.contacts{padding:0 20px;color:#9fb0c0;font-size:12px}.contacts a{color:#6cb6ff;margin-right:10px;display:inline-block}
.modal{position:fixed;inset:0;z-index:20;background:#05070ae8;display:none}
.modal.open{display:flex}.viewer{display:flex;flex-direction:column;width:100%;height:100%}
.vtop{display:flex;align-items:center;gap:10px;padding:10px 16px;border-bottom:1px solid #30363d;background:#161b22}
.vtitle{font-size:16px;font-weight:600}.vsub{color:#8b949e;font-size:12px}.vtop .spacer{flex:1}
.navbtn{font-size:15px;padding:5px 11px}.navbtn:disabled{opacity:.4;cursor:default}
.vbody{flex:1;display:grid;grid-template-columns:minmax(0,1fr) 360px;min-height:0}
@media(max-width:950px){.vbody{grid-template-columns:1fr}.vside{max-height:42vh}}
.stagewrap{display:flex;align-items:center;justify-content:center;padding:16px;min-height:0;overflow:hidden}
.stage{position:relative;line-height:0;max-width:100%;max-height:100%;box-shadow:0 8px 40px #000a}
.stage img{display:block;max-width:100%;max-height:calc(100vh - 130px);width:auto;height:auto;background:#000}
.stage.pano{width:min(100%,calc((100vh - 150px) * 1.6));max-width:100%}
.stage canvas{display:none;width:100%;height:auto;background:#000;cursor:grab;touch-action:none}
.stage.pano.gl canvas{display:block}
.stage.pano.gl img{display:none}
.hotlayer{position:absolute;inset:0;display:none;pointer-events:none}.hotlayer.on{display:block}
.hotlayer .hot{position:absolute;border:1.5px solid #ffd166;background:#ffd1661c;cursor:pointer;pointer-events:auto}
.panohint{position:absolute;left:10px;bottom:10px;background:#000b;color:#fff;font-size:12px;line-height:1.4;padding:4px 8px;border-radius:4px;pointer-events:none;display:none;z-index:2}
.stage.pano.gl .panohint{display:block}
.hotlayer .hot:hover,.hotlayer .hot.active{border-color:#ff7b72;background:#ff7b7230}
.hotlayer .hot.link{border-color:#7ee787;background:#7ee78718}
.hotlayer .hot.link:hover{border-color:#fff;background:#7ee78738}
.hotlayer .hot span{position:absolute;left:0;top:0;display:none;background:#000c;color:#fff;font-size:12px;line-height:1.3;padding:2px 5px;white-space:nowrap;pointer-events:none}
.hotlayer .hot:hover span,.hotlayer .hot.active span{display:block}
.vside{border-left:1px solid #30363d;background:#0d1117;padding:14px 16px;overflow:auto}
.vside h3{margin:14px 0 6px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#8b949e}.vside h3:first-child{margin-top:0}
.kv{color:#c9d1d9;font-size:13px;line-height:1.6}.kv code{background:#161b22;border:1px solid #30363d;border-radius:4px;padding:0 4px}
.zlist{list-style:none;margin:0;padding:0}.zlist li{display:flex;flex-wrap:wrap;gap:5px 8px;align-items:baseline;padding:5px 6px;border-radius:5px;cursor:pointer;font-size:12px}
.zlist li:hover,.zlist li.active{background:#21262d}
.zlist .zname{color:#ffd166;min-width:56px}.zlist .zrect{color:#8b949e;font-family:ui-monospace,monospace;font-size:11px}
.zlinks{flex-basis:100%;display:flex;flex-wrap:wrap;gap:4px;padding-left:2px}
.zlink{font-size:11px;padding:1px 7px;border-radius:9px;background:#1f6feb33;border:1px solid #388bfd;color:#9ecbff;cursor:pointer;white-space:nowrap}
.zlink:hover{border-color:#9ecbff;color:#fff}.zlink.disabled{background:#21262d;border-color:#30363d;color:#8b949e;cursor:default}
.note{color:#8b949e;font-size:12px;line-height:1.5;margin-top:8px}
</style></head>
<body>
<header>
  <h1 id="title">Amerzone VR card gallery</h1>
  <div class="sub" id="subtitle"></div>
  <div class="bar">
    <input id="search" type="search" placeholder="Search file, chapter or scene..." autocomplete="off">
    <select id="chapter"><option value="all">All chapters</option></select>
    <select id="kind"><option value="all">All types</option><option value="pano">Panoramic 360</option><option value="static">Static 640x480</option></select>
    <select id="filter"><option value="all">All cards</option><option value="zones">With clickable zones</option><option value="links">With scene links</option></select>
    <span class="count" id="count"></span>
  </div>
</header>
<div class="contacts" id="contacts"></div>
<main class="grid" id="grid"></main>
<div class="modal" id="modal"><div class="viewer">
  <div class="vtop">
    <button class="navbtn" id="back" title="Back to previous card">Back</button>
    <button class="navbtn" id="prev" title="Previous card (Left)">&#8592;</button>
    <button class="navbtn" id="next" title="Next card (Right)">&#8594;</button>
    <div><div class="vtitle" id="vtitle"></div><div class="vsub" id="vsub"></div></div>
    <div class="spacer"></div>
    <button id="toggleview" style="display:none" title="Switch between 360 panorama view and cubemap atlas">Cubemap atlas</button>
    <button id="togglehot" title="Toggle hotspot rectangles (H)">Hotspots: on</button>
    <button id="close" title="Close (Esc)">Close</button>
  </div>
  <div class="vbody">
    <div class="stagewrap" id="stagewrap"><div class="stage" id="stage">
      <img id="vimg" alt=""><canvas id="panocanvas" width="960" height="600"></canvas><div class="hotlayer on" id="hotlayer"></div>
      <div class="panohint" id="panohint">Drag to look around &middot; wheel to zoom &middot; double-click to reset</div>
    </div></div>
    <aside class="vside">
      <div class="kv" id="vinfo"></div>
      <h3>Clickable zones (TST)</h3>
      <ul class="zlist" id="zones"></ul>
      <h3>Enter / automatic links</h3>
      <ul class="zlist" id="initlinks"></ul>
      <div class="note" id="hotnote"></div>
    </aside>
  </div>
</div></div>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
const DATA=JSON.parse(document.getElementById('data').textContent);
const items=DATA.items, byId=new Map(items.map(x=>[x.id,x]));
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pad=n=>String(n).padStart(3,'0');
const rad2deg=r=>(r*180/Math.PI).toFixed(1)+'\u00b0';
let visible=[], current=null, hotOn=true, linkStack=[], thumbObs=null;
const chapters=[...new Set(items.map(x=>x.chapter))].sort();
$('chapter').innerHTML='<option value="all">All chapters ('+items.length+')</option>'+chapters.map(ch=>'<option value="'+esc(ch)+'">'+esc(ch)+' ('+items.filter(x=>x.chapter===ch).length+')</option>').join('');
const nPano=items.filter(x=>x.kind==='pano').length, nStatic=items.length-nPano;
const scs=DATA.has_scenes?items.filter(x=>x.warped).length:0;
const z_total=items.reduce((a,x)=>a+x.zones.length,0), l_total=items.reduce((a,x)=>a+x.links.filter(l=>l.scene).length,0);
$('subtitle').textContent=items.length+' VR backgrounds \u00b7 '+nPano+' panoramic + '+nStatic+' static \u00b7 '+z_total+' clickable zones \u00b7 '+l_total+' scene links'+(DATA.has_scenes?'':' (no scenes.json)');
$('contacts').innerHTML='Contact sheets: '+DATA.contacts.map(n=>'<a href="contacts/'+n+'" target="_blank">'+n.replace('contact_','').replace('.jpg','')+'</a>').join('');
function searchText(x){return (x.file+' '+x.chapter+' '+x.stem+' '+x.kind).toLowerCase();}
function passes(x){
  const q=$('search').value.trim().toLowerCase(); if(q && !q.split(/\s+/).every(t=>searchText(x).includes(t))) return false;
  if($('chapter').value!=='all' && x.chapter!==$('chapter').value) return false;
  if($('kind').value!=='all' && x.kind!==$('kind').value) return false;
  const f=$('filter').value;
  if(f==='zones' && !(x.zones.length||x.links.length)) return false;
  if(f==='links' && !x.links.some(l=>l.scene)) return false;
  return true;
}
function loadThumb(img){ if(img.dataset.loading)return; img.dataset.loading='1'; img.addEventListener('error',()=>{const t=Number(img.dataset.tries||0)+1; img.dataset.tries=t; if(t<=4) setTimeout(()=>{img.src=img.dataset.src+'?retry='+t;},120*t);}); img.src=img.dataset.src; }
function observeThumbs(root){ const imgs=root.querySelectorAll('img[data-src]'); if(!('IntersectionObserver' in window)){imgs.forEach(loadThumb);return;} if(!thumbObs) thumbObs=new IntersectionObserver(es=>{for(const e of es){if(e.isIntersecting){thumbObs.unobserve(e.target); loadThumb(e.target);}}},{rootMargin:'500px'}); imgs.forEach(i=>thumbObs.observe(i)); }
function renderGrid(){
  visible=items.filter(passes); $('count').textContent=visible.length+' / '+items.length+' shown';
  const grid=$('grid'); if(!visible.length){grid.innerHTML='<div class="empty" style="grid-column:1/-1;text-align:center;color:#8b949e;padding:40px">No cards match.</div>'; return;}
  const frag=document.createDocumentFragment();
  for(const x of visible){
    const t=document.createElement('div'); t.className='tile'; t.tabIndex=0; t.setAttribute('role','button');
    const b=[];
    if(x.anims) b.push('<span class="badge">'+x.anims+' anim</span>');
    if(x.zones.length) b.push('<span class="badge hot">'+x.zones.length+' zones</span>');
    const resolved=x.links.filter(l=>l.scene).length;
    if(resolved) b.push('<span class="badge link">'+resolved+' links</span>');
    else if(x.links.length) b.push('<span class="badge">'+x.links.length+' link'+(x.links.length>1?'s':'')+'</span>');
    t.innerHTML='<img data-src="'+esc(x.thumb)+'" alt="'+esc(x.file)+'">'+
      '<div class="meta"><div class="id">'+esc(x.file)+'</div>'+
      '<div class="badges"><span class="badge stack">'+esc(x.chapter)+'</span><span class="badge">'+x.kind+' '+(x.kind==='pano'?'360':'640')+'</span>'+b.join('')+'</div></div>';
    const open=()=>openCard(x.id); t.addEventListener('click',open); t.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();open();}});
    frag.appendChild(t);
  }
  grid.innerHTML=''; grid.appendChild(frag); observeThumbs(grid);
}
function setViewerImage(src){ const img=$('vimg'); img.dataset.src=src; img.dataset.tries='0'; img.onerror=()=>{const t=Number(img.dataset.tries||0)+1; img.dataset.tries=String(t); if(t<=4) setTimeout(()=>{img.src=img.dataset.src+'?view='+t;},120*t);}; img.src=src; }
// ---- 360-degree "fake 3D" panorama viewer (WebGL, sampling the cubemap atlas) ----
const PANO_VS='attribute vec2 aPos;void main(){gl_Position=vec4(aPos,0.0,1.0);}';
const PANO_FS=[
'precision highp float;',
'uniform sampler2D uTex;uniform vec2 uRes;uniform float uTan,uYaw,uPitch;',
'uniform vec4 uZones[16];uniform float uZoneKind[16];uniform int uZoneCount;uniform int uActive;uniform int uShowZones;',
'const float PI=3.14159265359;const float TAU=6.28318530718;',
'bool inAxis(float a,float lo,float hi,out float edge){',
'  if(hi-lo>PI){float t=lo+TAU;lo=hi;hi=t;}',
'  bool ok=false;float best=100.0;',
'  for(int k=-1;k<=1;k++){float v=a+float(k)*TAU;if(v>=lo&&v<=hi){ok=true;float d=min(v-lo,hi-v);if(d<best)best=d;}}',
'  edge=best;return ok;',
'}',
'void main(){',
'  vec2 p=gl_FragCoord.xy/uRes; float aspect=uRes.x/uRes.y;',
'  vec3 d=normalize(vec3((p.x*2.0-1.0)*aspect*uTan,(p.y*2.0-1.0)*uTan,1.0));',
'  float cp=cos(uPitch),sp=sin(uPitch); d=vec3(d.x,d.y*cp-d.z*sp,d.y*sp+d.z*cp);',
'  float cy=cos(uYaw),sy=sin(uYaw); d=vec3(d.x*cy+d.z*sy,d.y,-d.x*sy+d.z*cy);',
'  float ax=abs(d.x),ay=abs(d.y),az=abs(d.z); float u,v; vec2 cell;',
'  if(ay>=ax && ay>=az && d.y>0.0){',
'    cell=vec2(1.0,0.0); u=0.5*(d.x/d.y+1.0); v=0.5*(d.z/d.y+1.0);',
'  } else if(ay>=ax && ay>=az){',
'    float m=-d.y; cell=vec2(1.0,2.0); u=0.5*(d.x/m+1.0); v=0.5*(1.0-d.z/m);',
'  } else if(ax>=az && d.x>0.0){',
'    cell=vec2(2.0,1.0); u=0.5*(1.0-d.z/d.x); v=0.5*(1.0-d.y/d.x);',
'  } else if(ax>=az){',
'    float m=-d.x; cell=vec2(0.0,1.0); u=0.5*(d.z/m+1.0); v=0.5*(1.0-d.y/m);',
'  } else if(d.z>0.0){',
'    cell=vec2(1.0,1.0); u=0.5*(d.x/d.z+1.0); v=0.5*(1.0-d.y/d.z);',
'  } else {',
'    float m=-d.z; cell=vec2(3.0,1.0); u=0.5*(1.0-d.x/m); v=0.5*(1.0-d.y/m);',
'  }',
'  vec2 px=cell*512.0+vec2(u,v)*511.0;',
'  vec4 col=texture2D(uTex,vec2(px.x/2048.0,px.y/1536.0));',
'  if(uShowZones==1 && uZoneCount>0){',
'    float angX=atan(d.x,d.z); if(angX<0.0) angX+=TAU;',
'    float angY=acos(clamp(-d.y,-1.0,1.0));',
'    for(int i=0;i<16;i++){',
'      if(i>=uZoneCount) break;',
'      vec4 z=uZones[i]; float ex,ey;',
'      bool okx=inAxis(angX,z.x,z.z,ex); bool oky=inAxis(angY,z.y,z.w,ey);',
'      if(okx && oky){',
'        vec3 zc=(uZoneKind[i]>0.5)?vec3(0.494,0.906,0.529):vec3(1.0,0.82,0.4);',
'        if(ex<0.012 || ey<0.012) col.rgb=mix(col.rgb,zc,0.95);',
'        else col.rgb=mix(col.rgb,zc,(i==uActive)?0.38:0.12);',
'      }',
'    }',
'  }',
'  gl_FragColor=col;',
'}'].join('\n');
const pano={gl:null,prog:null,tex:null,buf:null,u:null,err:null,id:null,ready:false,yaw:0,pitch:0,fov:75*Math.PI/180,zones:[],zoneKind:[],active:-1};
function initPanoGL(){
  if(pano.gl) return true; if(pano.err) return false;
  const c=$('panocanvas'); let gl=null;
  try{ gl=c.getContext('webgl')||c.getContext('experimental-webgl'); }catch(e){}
  if(!gl){ pano.err='WebGL unavailable'; return false; }
  function sh(type,src){ const s=gl.createShader(type); gl.shaderSource(s,src); gl.compileShader(s); if(!gl.getShaderParameter(s,gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)||'shader error'); return s; }
  try{
    const prog=gl.createProgram(); gl.attachShader(prog,sh(gl.VERTEX_SHADER,PANO_VS)); gl.attachShader(prog,sh(gl.FRAGMENT_SHADER,PANO_FS)); gl.linkProgram(prog);
    if(!gl.getProgramParameter(prog,gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog)||'link error');
    gl.useProgram(prog);
    const buf=gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER,buf); gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
    const a=gl.getAttribLocation(prog,'aPos'); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a,2,gl.FLOAT,false,0,0);
    const tex=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,tex);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
    pano.gl=gl; pano.prog=prog; pano.tex=tex; pano.buf=buf;
    pano.u={tex:gl.getUniformLocation(prog,'uTex'),res:gl.getUniformLocation(prog,'uRes'),tan:gl.getUniformLocation(prog,'uTan'),yaw:gl.getUniformLocation(prog,'uYaw'),pitch:gl.getUniformLocation(prog,'uPitch'),zones:gl.getUniformLocation(prog,'uZones[0]'),kind:gl.getUniformLocation(prog,'uZoneKind[0]'),count:gl.getUniformLocation(prog,'uZoneCount'),active:gl.getUniformLocation(prog,'uActive'),show:gl.getUniformLocation(prog,'uShowZones')};
    return true;
  }catch(e){ pano.err=String(e); pano.gl=null; return false; }
}
function drawPano(){
  const gl=pano.gl; if(!gl||!pano.ready||!current||pano.id!==current) return;
  gl.viewport(0,0,gl.canvas.width,gl.canvas.height); gl.useProgram(pano.prog); gl.bindTexture(gl.TEXTURE_2D,pano.tex);
  gl.uniform1i(pano.u.tex,0); gl.uniform2f(pano.u.res,gl.canvas.width,gl.canvas.height); gl.uniform1f(pano.u.tan,Math.tan(pano.fov/2));
  gl.uniform1f(pano.u.yaw,pano.yaw); gl.uniform1f(pano.u.pitch,pano.pitch);
  const nz=Math.min(16,pano.zones.length);
  if(nz>0){ const za=new Float32Array(16*4), ka=new Float32Array(16); for(let i=0;i<nz;i++){ const z=pano.zones[i]; za[i*4]=z[0]; za[i*4+1]=z[1]; za[i*4+2]=z[2]; za[i*4+3]=z[3]; ka[i]=pano.zoneKind[i]?1:0; } gl.uniform4fv(pano.u.zones,za); gl.uniform1fv(pano.u.kind,ka); }
  gl.uniform1i(pano.u.count,nz); gl.uniform1i(pano.u.active,pano.active); gl.uniform1i(pano.u.show,hotOn?1:0);
  gl.drawArrays(gl.TRIANGLE_STRIP,0,4);
}
function loadPanoTexture(x){
  if(!initPanoGL()) return false;
  if(pano.id===x.id && pano.ready){ drawPano(); return true; }
  pano.id=x.id; pano.ready=false;
  const im=new Image();
  im.onload=()=>{ if(pano.id!==x.id) return; try{ const gl=pano.gl; gl.bindTexture(gl.TEXTURE_2D,pano.tex); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false); gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,im); pano.ready=true; drawPano(); }catch(e){ pano.err=String(e); pano.view='atlas'; const cur=byId.get(current); if(cur) applyPanoView(cur); } };
  im.onerror=()=>{ if(pano.id===x.id){ pano.err='image load failed'; pano.view='atlas'; const cur=byId.get(current); if(cur) applyPanoView(cur); } };
  im.src=x.png; return true;
}
function applyPanoView(x){
  const stage=$('stage'), img=$('vimg'), tv=$('toggleview');
  if(x.kind!=='pano'){ stage.classList.remove('pano','gl'); tv.style.display='none'; setViewerImage(x.png); return; }
  stage.classList.add('pano'); tv.style.display='';
  if(!initPanoGL()) pano.view='atlas'; else if(!pano.view) pano.view='gl'; else if(pano.view!=='atlas') pano.view='gl';
  if(pano.view==='gl' && pano.gl){
    stage.classList.add('gl'); tv.disabled=false; tv.textContent='Cubemap atlas';
    if(!(pano.id===x.id && pano.ready)) loadPanoTexture(x); else drawPano();
  } else {
    stage.classList.remove('gl'); tv.disabled=!!pano.err && !pano.gl; tv.textContent=pano.gl?'360\u00b0 view':'360\u00b0 unavailable';
    setViewerImage(x.png);
  }
}
const PTAU=Math.PI*2;
function panoAnglesAt(e){
  const c=$('panocanvas'), r=c.getBoundingClientRect();
  const px=(e.clientX-r.left)/r.width, py=1.0-(e.clientY-r.top)/r.height;
  const aspect=c.width/c.height, tanF=Math.tan(pano.fov/2);
  let x=(px*2-1)*aspect*tanF, y=(py*2-1)*tanF, z=1; const l=Math.sqrt(x*x+y*y+z*z); x/=l; y/=l; z/=l;
  const cp=Math.cos(pano.pitch), sp=Math.sin(pano.pitch);
  const x1=x, y1=y*cp-z*sp, z1=y*sp+z*cp;
  const cy=Math.cos(pano.yaw), sy=Math.sin(pano.yaw);
  const dx=x1*cy+z1*sy, dy=y1, dz=-x1*sy+z1*cy;
  let ax=Math.atan2(dx,dz); if(ax<0) ax+=PTAU;
  const ay=Math.acos(Math.max(-1,Math.min(1,-dy)));
  return [ax,ay];
}
function axisEdgeJS(a,lo,hi){ if(hi-lo>Math.PI){ const t=lo+PTAU; lo=hi; hi=t; } let ok=false, best=1e9; for(let k=-1;k<=1;k++){ const v=a+k*PTAU; if(v>=lo&&v<=hi){ ok=true; best=Math.min(best,v-lo,hi-v); } } return ok?best:-1; }
function panoZoneAt(e){
  if(!hotOn || !pano.zones.length) return -1;
  const ang=panoAnglesAt(e); let best=-1, bestArea=1e9;
  for(let i=0;i<pano.zones.length;i++){
    const z=pano.zones[i]; const ex=axisEdgeJS(ang[0],z[0],z[2]), ey=axisEdgeJS(ang[1],z[1],z[3]);
    if(ex>=0&&ey>=0){
      let x0=z[0],x1=z[2],y0=z[1],y1=z[3];
      if(x1-x0>Math.PI){ const t=x0+PTAU; x0=x1; x1=t; }
      if(y1-y0>Math.PI){ const t=y0+PTAU; y0=y1; y1=t; }
      const area=(x1-x0)*(y1-y0);
      if(area<bestArea){ bestArea=area; best=i; }
    }
  }
  return best;
}
function panoSetActive(i){ if(pano.active===i) return; pano.active=i; activateHot(i); drawPano(); }
function panoFirstLink(i){ const x=byId.get(current); if(!x) return null; const l=(x.links||[]).find(l=>l.test===i && l.scene && byId.has(l.scene)); return l?l.scene:null; }
function setHot(on){ hotOn=on; $('hotlayer').classList.toggle('on',on); $('togglehot').textContent='Hotspots: '+(on?'on':'off'); if(pano.gl&&current&&byId.get(current)&&byId.get(current).kind==='pano') drawPano(); }
function activateHot(i,scroll){ document.querySelectorAll('#hotlayer .hot, #zones li').forEach(el=>el.classList.toggle('active',Number(el.dataset.i)===i)); if(scroll){const el=document.querySelector('#zones li[data-i="'+i+'"]'); if(el) el.scrollIntoView({block:'nearest'});} }
function openCard(id,fromHash,mode){
  const x=byId.get(id); if(!x) return;
  if(mode==='link'){ if(current!=null && current!==id) linkStack.push(current); } else if(mode!=='back' && mode!=='hash'){ linkStack=[]; }
  current=id; if(!fromHash) history.replaceState(null,'','#card='+encodeURIComponent(id));
  $('modal').classList.add('open'); document.body.style.overflow='hidden';
  $('vimg').alt=x.file;
  $('vtitle').textContent=x.chapter+' \u2014 '+x.file;
  $('vsub').textContent=(x.kind==='pano'?'Panoramic 360\u00b0':'Static 640\u00d7480')+' \u00b7 '+x.zones.length+' zones \u00b7 '+x.links.length+' links'+(x.anims?' \u00b7 '+x.anims+' animation(s)':'');
  $('vinfo').innerHTML='Chapter: <code>'+esc(x.chapter)+'</code><br>File: <code>'+esc(x.file)+'</code><br>Kind: <code>'+esc(x.kind)+'</code> \u00b7 VR <code>'+x.dims[0]+'\u00d7'+x.dims[1]+'</code><br>PNG: <code>'+x.out_dims[0]+'\u00d7'+x.out_dims[1]+'</code> \u00b7 quality <code>'+esc(x.quality)+'</code>'+(x.animation_names.length?'<br>Animations: <code>'+esc(x.animation_names.join(', '))+'</code>':'');
  if(x.kind==='pano'){ pano.view='gl'; pano.yaw=0; pano.pitch=0; pano.fov=75*Math.PI/180; pano.active=-1; pano.zones=x.zones||[]; pano.zoneKind=(x.zones||[]).map((_,i)=>x.links.some(l=>l.test===i && l.scene && byId.has(l.scene))); }
  else { pano.zones=[]; pano.zoneKind=[]; pano.active=-1; }
  applyPanoView(x);
  // hotspot overlay (static pixel rects only; panoramic zones are angles)
  const hl=$('hotlayer'), zl=$('zones'), il=$('initlinks'); hl.innerHTML=''; zl.innerHTML=''; il.innerHTML='';
  const testsBy={}; for(const t of x.tests) testsBy[t.index]=t;
  const zonesForLinks={};
  for(const l of x.links){ (zonesForLinks[l.test]=zonesForLinks[l.test]||[]).push(l); }
  const resolvedFor=(t)=> (zonesForLinks[t]||[]).filter(l=>l.scene);
  function chipsFor(t, container){
    for(const l of (zonesForLinks[t]||[])){
      const chip=document.createElement('span'); const ok=l.scene && byId.has(l.scene);
      chip.className='zlink'+(ok?'':' disabled'); chip.textContent=ok?('\u2192 '+l.scene.split('/').slice(1).join('/')):('\u2192 '+l.target+' (missing)');
      chip.title='test '+t+', line '+l.line+(ok?' -> '+l.scene:'');
      if(ok) chip.addEventListener('click',ev=>{ev.stopPropagation(); openCard(l.scene,false,'link');});
      container.appendChild(chip);
    }
  }
  if(x.kind==='static' && x.zones.length){
    x.zones.forEach((r,i)=>{
      const l=Math.max(0,Math.min(640,r[0])), t=Math.max(0,Math.min(480,r[1])), rr=Math.max(0,Math.min(640,r[2])), bb=Math.max(0,Math.min(480,r[3]));
      if(rr<=l||bb<=t) return;
      const box=document.createElement('div'); box.className='hot'+(resolvedFor(i).length?' link':''); box.dataset.i=i;
      box.style.left=(l/640*100)+'%'; box.style.top=(t/480*100)+'%'; box.style.width=((rr-l)/640*100)+'%'; box.style.height=((bb-t)/480*100)+'%';
      const first=resolvedFor(i)[0];
      box.innerHTML='<span>'+esc('zone '+i+(first?' \u2192 '+first.scene.split('/').slice(1).join('/'):''))+'</span>';
      box.addEventListener('mouseenter',()=>activateHot(i)); box.addEventListener('click',ev=>{ev.stopPropagation(); activateHot(i,true); if(first && byId.has(first.scene)) openCard(first.scene,false,'link');});
      hl.appendChild(box);
    });
  }
  const maxIdx=Math.max(-1,...x.zones.map((_,i)=>i),...Object.keys(zonesForLinks).map(Number).filter(n=>n>=0));
  for(let i=0;i<=maxIdx;i++){
    const r=x.zones[i]; const li=document.createElement('li'); li.dataset.i=i;
    const rectTxt=r? (x.kind==='static'? r.map(v=>Math.round(v)).join(', ') : r.map(v=>rad2deg(v)).join(', ')) : '(no zone rect)';
    li.innerHTML='<span class="zname">Zone '+i+'</span><span class="zrect">'+rectTxt+'</span>';
    const wrap=document.createElement('div'); wrap.className='zlinks'; chipsFor(i,wrap); li.appendChild(wrap);
    li.addEventListener('mouseenter',()=>activateHot(i)); li.addEventListener('click',()=>activateHot(i,true));
    zl.appendChild(li);
  }
  if(!zl.children.length) zl.innerHTML='<li style="cursor:default;color:#8b949e">No clickable zones</li>';
  for(const k of Object.keys(zonesForLinks).map(Number).filter(n=>n<0)){ const li=document.createElement('li'); li.innerHTML='<span class="zname">Enter</span>'; const w=document.createElement('div'); w.className='zlinks'; chipsFor(k,w); li.appendChild(w); il.appendChild(li); }
  if(!il.children.length) il.innerHTML='<li style="cursor:default;color:#8b949e">None</li>';
  $('hotnote').textContent=x.kind==='static' ? 'Zones are TST rectangles in 640\u00d7480 pixel coordinates; green boxes have scene links (gotowarp from the chapter LST script). Click a zone/chip to jump.' : '360\u00b0 viewer: drag to look around, wheel to zoom, double-click to reset. Green highlighted zones have scene links \u2014 click them to jump; toggle "Hotspots" to hide zone overlays. TST angular zones are listed above in degrees.';
  setHot(hotOn); updateNav();
}
function updateNav(){ const i=visible.findIndex(x=>x.id===current); $('prev').disabled=!(visible.length&&i>0); $('next').disabled=!(visible.length&&i>=0&&i<visible.length-1); $('back').disabled=linkStack.length===0; }
function step(d){ if(current==null) return; let i=visible.findIndex(x=>x.id===current); if(i<0) return; i+=d; if(i<0||i>=visible.length) return; openCard(visible[i].id); }
function closeCard(){ $('modal').classList.remove('open'); document.body.style.overflow=''; current=null; linkStack=[]; history.replaceState(null,'',location.pathname+location.search); }
$('search').addEventListener('input',renderGrid); $('chapter').addEventListener('change',renderGrid); $('kind').addEventListener('change',renderGrid); $('filter').addEventListener('change',renderGrid);
$('close').addEventListener('click',closeCard); $('back').addEventListener('click',()=>{ if(linkStack.length) openCard(linkStack.pop(),false,'back'); });
$('prev').addEventListener('click',()=>step(-1)); $('next').addEventListener('click',()=>step(1)); $('togglehot').addEventListener('click',()=>setHot(!hotOn));
$('toggleview').addEventListener('click',()=>{ const x=byId.get(current); if(!x||x.kind!=='pano') return; pano.view=(pano.view==='gl')?'atlas':'gl'; applyPanoView(x); });
const pcanvas=$('panocanvas'); let pdrag=null;
pcanvas.addEventListener('pointerdown',e=>{ if(!pano.ready) return; pdrag={x:e.clientX,y:e.clientY,sx:e.clientX,sy:e.clientY,moved:false}; try{pcanvas.setPointerCapture(e.pointerId);}catch(_){} pcanvas.style.cursor='grabbing'; });
pcanvas.addEventListener('pointermove',e=>{
  if(pdrag){
    const dx=e.clientX-pdrag.x, dy=e.clientY-pdrag.y; pdrag.x=e.clientX; pdrag.y=e.clientY;
    if(Math.abs(e.clientX-pdrag.sx)+Math.abs(e.clientY-pdrag.sy)>4) pdrag.moved=true;
    pano.yaw-=dx*0.0045; pano.pitch=Math.max(-1.45,Math.min(1.45,pano.pitch-dy*0.0045));
    panoSetActive(panoZoneAt(e)); drawPano();
  } else {
    const hi=panoZoneAt(e); panoSetActive(hi); pcanvas.style.cursor=(hi>=0&&pano.zoneKind[hi])?'pointer':'grab';
  }
});
function panoPointerUp(e){
  if(!pdrag) return;
  const wasClick=!pdrag.moved; pdrag=null;
  if(wasClick){
    const hi=panoZoneAt(e);
    if(hi>=0){ panoSetActive(hi); const link=panoFirstLink(hi); if(link){ openCard(link,false,'link'); return; } }
  }
  const hi=panoZoneAt(e); pcanvas.style.cursor=(hi>=0&&pano.zoneKind[hi])?'pointer':'grab';
}
pcanvas.addEventListener('pointerup',panoPointerUp);
pcanvas.addEventListener('pointercancel',()=>{ pdrag=null; pcanvas.style.cursor='grab'; });
pcanvas.addEventListener('pointerleave',()=>{ if(!pdrag) panoSetActive(-1); });
pcanvas.addEventListener('wheel',e=>{ if(!pano.ready) return; e.preventDefault(); const f=Math.exp(e.deltaY*0.001); pano.fov=Math.max(25*Math.PI/180,Math.min(105*Math.PI/180,pano.fov*f)); drawPano(); },{passive:false});
pcanvas.addEventListener('dblclick',()=>{ pano.yaw=0; pano.pitch=0; pano.fov=75*Math.PI/180; panoSetActive(-1); drawPano(); });
$('modal').addEventListener('click',e=>{ if(e.target===$('modal')||e.target===$('stagewrap')) closeCard(); });
document.addEventListener('keydown',e=>{ if(e.key==='Escape'){ if($('modal').classList.contains('open')) closeCard(); return;} if(!$('modal').classList.contains('open')) return; if(e.key==='ArrowLeft') step(-1); else if(e.key==='ArrowRight') step(1); else if(e.key==='h'||e.key==='H') setHot(!hotOn); });
function keyFromHash(){ const m=/^#card=(.+)$/.exec(location.hash); if(!m) return null; let v=m[1]; try{v=decodeURIComponent(v);}catch(e){} if(byId.has(v)) return v; const hit=items.find(x=>x.stem.toLowerCase()===v.toLowerCase()); return hit?hit.id:null; }
window.addEventListener('hashchange',()=>{ const k=keyFromHash(); if(k) openCard(k,true,'hash'); });
renderGrid();
const initKey=keyFromHash(); if(initKey) openCard(initKey,true,'hash');
})();
</script>
</body></html>
"""


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0 if len(argv) >= 2 else 1
    out = argv[2] if len(argv) >= 3 else None
    try:
        path = build_gallery(argv[1], out)
    except Exception as e:
        print("Error: %s" % e)
        return 1
    print("wrote", path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
