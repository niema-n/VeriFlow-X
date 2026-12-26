"""Static batch-confirmation page for the human review of the P2.12 public proxy v2.

Opens from disk (file://), no server, no network. It shows the AI pre-review as hints only; every
decision is a click by the reviewer, whose id must be typed (never pre-filled). The exported CSV has the
layout of review-template-v2.csv plus condition columns and is the only input of p212_review_apply.
"""

import csv
import html
import json
from pathlib import Path

import cv2

from scripts.v3_cv.p212_ai_sheets import cell
from scripts.v3_cv.p212_public_v2 import CORPUS, META, sha_file

PAGE = r"""<!doctype html><html lang="fr"><meta charset="utf-8"><title>P2.12 v2 - confirmation humaine par lots</title>
<style>
body{font:14px system-ui,sans-serif;margin:0;background:#1b1d21;color:#e8e8e8}
header{position:sticky;top:0;z-index:5;background:#262a31;padding:8px 12px;border-bottom:1px solid #444}
header label{margin-right:12px} input[type=text]{background:#111;color:#fff;border:1px solid #666;padding:3px 6px}
button{background:#3a4252;color:#fff;border:1px solid #667;padding:4px 10px;border-radius:4px;cursor:pointer;margin-right:6px}
button.go{background:#2f6f3e} button.warn{background:#7a3030}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:8px;padding:10px}
.card{background:#262a31;border:2px solid #333;border-radius:6px;padding:6px}
.card.accepted{border-color:#3fa45b}.card.corrected{border-color:#c9b037}.card.rejected{border-color:#c44}
.card img{width:100%;display:block;cursor:zoom-in}
.tag{display:inline-block;padding:1px 6px;border-radius:9px;font-size:12px;margin:2px 3px 2px 0;background:#444}
.conform{background:#2f6f3e}.correction_proposed{background:#8a7a1e}.human_decision{background:#9a4a2a}
.note{font-size:12px;color:#bbb;min-height:32px}.row{margin-top:4px}.row label{margin-right:8px;font-size:12px}
#modal{display:none;position:fixed;inset:0;background:#000d;z-index:9;overflow:auto}#modal img{max-width:none;display:block;margin:auto}
</style>
<header>
<b>Confirmation humaine</b> - <span id="count"></span><br>
<label>Votre identifiant relecteur (à saisir, jamais prérempli) <input id="rid" type="text" size="18"></label>
<label>Partition <select id="fs"><option value="">toutes</option><option>DEV</option><option>VAL</option><option>TRAIN</option></select></label>
<label>Avis IA <select id="fv"><option value="">tous</option><option>conform</option><option>correction_proposed</option><option>human_decision</option></select></label>
<label>Recommandation IA <select id="fr"><option value="">toutes</option><option>accept</option><option>accept_with_tolerance</option><option>accept_hard_negative</option><option>eyeball</option><option>exclude_recommended</option></select></label>
<label>Nature <select id="fk"><option value="">toutes</option><option value="pos">positives</option><option value="neg">négatives</option></select></label>
<label>État <select id="fd"><option value="">tous</option><option value="none">non décidées</option><option value="accepted">acceptées</option><option value="corrected">correction IA acceptée</option><option value="rejected">refusées</option></select></label><br>
<button class="go" onclick="batch('accepted')">Accepter les cartes affichées non décidées</button>
<button onclick="batch('rejected')">Refuser les affichées non décidées</button>
<button class="warn" onclick="clearVisible()">Effacer les décisions affichées</button>
<button class="go" onclick="exportCsv()">Exporter le CSV de validation humaine</button>
</header><div id="grid"></div><div id="modal" onclick="this.style.display='none'"><img id="big"></div>
<script>
const DATA=__DATA__, TEMPLATE=__TEMPLATE__, KEY="p212v2-review-__SHA__";
let S=JSON.parse(localStorage.getItem(KEY)||"{}");
const C=["low_light","strong_perspective","blur","cluttered_background","occluded"];
function save(){localStorage.setItem(KEY,JSON.stringify(S))}
function st(id){return S[id]||(S[id]={d:"",c:{},n:""})}
function vis(r){const s=st(r.id),f=id=>document.getElementById(id).value;
 return(!f("fs")||r.split==f("fs"))&&(!f("fv")||r.verdict==f("fv"))&&(!f("fr")||r.rec==f("fr"))&&(!f("fk")||(f("fk")=="pos")==r.pos)&&
 (!f("fd")||(f("fd")=="none"?!s.d:s.d==f("fd")))}
function render(){const g=document.getElementById("grid");g.innerHTML="";let n=0;
 for(const r of DATA){if(!vis(r))continue;n++;const s=st(r.id);const el=document.createElement("div");
  el.className="card "+(s.d||"");
  el.innerHTML=`<img src="thumbs/${r.id}.jpg" loading="lazy" onclick="zoom('${r.id}')">
  <div><span class="tag">${r.split}</span><span class="tag">${r.kind}</span><span class="tag ${r.rec.startsWith("accept")?"conform":r.rec=="eyeball"?"human_decision":"correction_proposed"}">IA recommande : ${r.rec}</span>
  <span class="tag">confiance ${r.conf}</span>${r.hints?`<span class="tag">indices : ${r.hints}</span>`:""}</div>
  <div class="note"><b>${r.id.replace("smartdoc_","").replace("openimages_","oi_")}</b><br>${r.note}<br><i>${r.why}</i> ${r.tiles?`<a href="#" onclick="tiles('${r.id}');return false">bords ×2,5</a>`:""}</div>
  <div class="row"><label><input type="radio" name="d_${r.id}" ${s.d=="accepted"?"checked":""} onchange="set('${r.id}','accepted')">Accepter tel quel</label>
  ${r.prop?`<label><input type="radio" name="d_${r.id}" ${s.d=="corrected"?"checked":""} onchange="set('${r.id}','corrected')">Accepter la correction IA (magenta)</label>`:""}
  <label><input type="radio" name="d_${r.id}" ${s.d=="rejected"?"checked":""} onchange="set('${r.id}','rejected')">Refuser / à corriger dans CVAT</label></div>
  ${r.pos?`<div class="row">${C.map(c=>`<label><input type="checkbox" ${s.c[c]?"checked":""} onchange="cond('${r.id}','${c}',this.checked)">${c}</label>`).join("")}</div>`:""}
  <div class="row"><input type="text" style="width:96%" placeholder="note" value="${s.n.replace(/"/g,"&quot;")}" onchange="note('${r.id}',this.value)"></div>`;
  g.appendChild(el)}
 const dec=DATA.filter(r=>st(r.id).d).length;
 document.getElementById("count").textContent=`${n} affichées - ${dec}/${DATA.length} décidées`}
function set(id,d){st(id).d=d;save();render()}function cond(id,c,v){st(id).c[c]=v;save()}function note(id,v){st(id).n=v;save()}
function tiles(id){const m=document.getElementById("modal");document.getElementById("big").src="tiles/"+id+".jpg";m.style.display="block"}
function zoom(id){const m=document.getElementById("modal");document.getElementById("big").src="zoom/"+id+".jpg";m.style.display="block"}
function batch(d){const v=DATA.filter(r=>vis(r)&&!st(r.id).d);if(!v.length)return alert("Rien à décider dans la sélection.");
 if(!document.getElementById("rid").value.trim())return alert("Saisissez d'abord votre identifiant relecteur.");
 if(!confirm(`${d=="accepted"?"ACCEPTER":"REFUSER"} ${v.length} images affichées sans les avoir ouvertes une à une ?`))return;
 v.forEach(r=>st(r.id).d=d);save();render()}
function clearVisible(){if(!confirm("Effacer les décisions des cartes affichées ?"))return;DATA.filter(vis).forEach(r=>delete S[r.id]);save();render()}
function exportCsv(){const rid=document.getElementById("rid").value.trim();
 if(!rid)return alert("Identifiant relecteur obligatoire.");
 const q=v=>`"${String(v).replace(/"/g,'""')}"`;const byId=Object.fromEntries(DATA.map(r=>[r.id,r]));
 const head=["id","split","kind","review_required","review_status","reviewer_id","mask_accepted","document_absent","notes","correction_accepted",...C,"confirmed_at"];
 const rows=TEMPLATE.map(t=>{const s=S[t.id]||{d:"",c:{},n:""},r=byId[t.id];let status="unreviewed",mask="",absent="",corr="";
  if(s.d){status=s.d=="rejected"?"rejected":"accepted";if(status=="accepted"){if(r.pos)mask="yes";else absent="yes";}corr=s.d=="corrected"?"yes":"no"}
  return [t.id,t.split,t.kind,t.review_required,status,s.d?rid:"",mask,absent,s.n||"",corr,...C.map(c=>s.c[c]?"true":"false"),s.d?new Date().toISOString():""].map(q).join(",")});
 const blob=new Blob(["\ufeff"+head.join(",")+"\n"+rows.join("\n")],{type:"text/csv"});
 const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="review-decisions-v2-human.csv";a.click()}
["fs","fv","fr","fk","fd"].forEach(i=>document.getElementById(i).onchange=render);render();
</script></html>"""


def build(corpus=CORPUS, meta=META):
    ai = list(csv.DictReader((meta / "ai-prereview-v2.csv").open(encoding="utf-8")))
    template = list(csv.DictReader((meta / "review-template-v2.csv").open(encoding="utf-8")))
    manifest = {r["id"]: r for r in json.loads((meta / "manifest-v2.json").read_text(encoding="utf-8"))["frames"]}
    ui = Path(corpus) / "review-ui"
    (ui / "thumbs").mkdir(parents=True, exist_ok=True)
    (ui / "zoom").mkdir(exist_ok=True)
    (ui / "tiles").mkdir(exist_ok=True)
    data = []
    order = {"eyeball": 0, "exclude_recommended": 1, "accept_hard_negative": 2, "accept_with_tolerance": 3, "accept": 4}
    for r in sorted(ai, key=lambda r: ({"DEV": 0, "VAL": 1, "TRAIN": 2}[r["split"]], order[r["ai_recommendation"]], r["id"])):
        m = manifest[r["id"]]
        quad = m["annotation"]["corners_tl_tr_br_bl"] if m["positive"] else None
        prop = [tuple(map(float, p.split(","))) for p in r["proposed_points"].split(";")] if r["proposed_points"] else None
        for folder, size in (("thumbs", (640, 480)), ("zoom", (1400, 1050))):
            import scripts.v3_cv.p212_ai_sheets as sheets
            sheets.CELL = size
            c = cell(corpus, m, quad, prop, r["id"])
            cv2.imwrite(str(ui / folder / f"{r['id']}.jpg"), c, [cv2.IMWRITE_JPEG_QUALITY, 88])
        has_tiles = m["positive"] and r["split"] == "DEV"
        if has_tiles:
            from scripts.v3_cv.p212_fullres_sheets import edge_tiles
            cv2.imwrite(str(ui / "tiles" / f"{r['id']}.jpg"), edge_tiles(m, corpus), [cv2.IMWRITE_JPEG_QUALITY, 88])
        data.append({"rec": r["ai_recommendation"], "why": html.escape(r["ai_recommendation_reason"]), "tiles": has_tiles, "id": r["id"], "split": r["split"], "kind": r["kind"], "pos": m["positive"], "verdict": r["ai_final_verdict"],
                     "conf": r["ai_confidence"], "note": html.escape(r["ai_note"]), "hints": r["ai_condition_hints"],
                     "prop": bool(prop)})
    page = (PAGE.replace("__DATA__", json.dumps(data)).replace("__TEMPLATE__", json.dumps(template))
            .replace("__SHA__", sha_file(meta / "manifest-v2.json")[:12]))
    (ui / "index.html").write_text(page, encoding="utf-8")
    return {"page": str(ui / "index.html"), "cards": len(data)}


if __name__ == "__main__":
    print(json.dumps(build(), indent=1))
