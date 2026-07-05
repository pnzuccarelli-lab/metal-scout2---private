"""Dashboard output: data.json (every scan) + dashboard.html (static, once).

The HTML file is fully self-contained (no CDNs, no webfonts) so it works
offline. It fetches ./data.json and re-fetches on an interval. All rendering,
sorting, and filtering happen client-side. If data.json is missing or a source
errored, the dashboard shows explicit error states — never placeholder data.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


def write_data_json(out_dir: Path, *, listings: list[dict], statuses: list[dict],
                    spot_status: dict, cfg: dict, skipped: list[dict]):
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": time.time(),
        "config": {
            "threshold_pct": cfg["threshold_pct"],
            "sales_tax_rate": cfg["sales_tax_rate"],
            "stone_weight_haircut": cfg["stone_weight_haircut"],
            "min_confidence_for_top": cfg["min_confidence_for_top"],
            "auto_refresh_seconds": cfg["dashboard"]["auto_refresh_seconds"],
        },
        "spot": spot_status,
        "sources": statuses,
        "listings": listings,
        "skipped": skipped[:100],
    }
    tmp = out_dir / "data.json.tmp"
    tmp.write_text(json.dumps(payload), encoding="utf-8")
    tmp.replace(out_dir / "data.json")


def write_dashboard_html(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dashboard.html").write_text(DASHBOARD_HTML, encoding="utf-8")
    (out_dir / "index.html").write_text(DASHBOARD_HTML, encoding="utf-8")


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Metal Scout — melt arbitrage scanner</title>
<style>
:root{
  --bg:#171a1f; --panel:#1e232a; --panel2:#242a33; --line:#323a45;
  --ink:#e9e6dd; --ink-dim:#9aa3ad; --ink-faint:#6b7480;
  --gold:#d4a537; --gold-dim:#8a6f2c; --silver:#aab4be;
  --good:#5cb878; --good-bg:#1d3326; --warn:#e0b34c; --warn-bg:#33301d;
  --bad:#d2604f; --bad-bg:#33211e; --hot:#e2574a;
  --mono:"SF Mono","Cascadia Code","JetBrains Mono",Consolas,ui-monospace,monospace;
  --cond:"Avenir Next Condensed","Arial Narrow","Helvetica Neue",Arial,sans-serif;
}
@media (prefers-reduced-motion: reduce){*{animation:none!important;transition:none!important}}
*{box-sizing:border-box;margin:0}
body{background:var(--bg);color:var(--ink);font:14px/1.45 var(--mono);padding:0 0 60px}
a{color:inherit}
button,input,select{font:inherit;color:inherit}

/* ---- assay-bar header (signature) ---- */
header{
  display:flex;flex-wrap:wrap;align-items:stretch;gap:0;
  border-bottom:2px solid var(--gold-dim);background:var(--panel);
}
.brand{padding:14px 22px;border-right:1px solid var(--line)}
.brand h1{font:700 26px/1 var(--cond);letter-spacing:.12em;text-transform:uppercase}
.brand h1 span{color:var(--gold)}
.brand small{color:var(--ink-faint);letter-spacing:.06em}
.spot{display:flex;align-items:center;gap:26px;padding:10px 22px;border-right:1px solid var(--line)}
.spot .q{display:flex;flex-direction:column}
.spot .q b{font-size:20px;font-variant-numeric:tabular-nums}
.spot .q .lbl{font:600 11px var(--cond);letter-spacing:.18em;text-transform:uppercase}
.spot .q.au .lbl{color:var(--gold)} .spot .q.ag .lbl{color:var(--silver)}
.spot .q i{font-style:normal;color:var(--ink-faint);font-size:11px}
.meta{margin-left:auto;padding:10px 22px;text-align:right;color:var(--ink-dim);font-size:12px}
.meta .stale{color:var(--warn)}
.badge{display:inline-block;padding:2px 8px;border:1px solid var(--line);border-radius:3px;margin-left:6px;font-size:11px}
.badge.ok{border-color:var(--good);color:var(--good)}
.badge.err{border-color:var(--bad);color:var(--bad);cursor:help}

/* ---- banners ---- */
.banner{margin:14px 22px 0;padding:10px 14px;border-radius:4px;font-size:13px}
.banner.err{background:var(--bad-bg);border:1px solid var(--bad);color:#f0b9b0}
.banner.warn{background:var(--warn-bg);border:1px solid var(--warn);color:#efd9a1}

/* ---- filter rail ---- */
.filters{display:flex;flex-wrap:wrap;gap:18px;align-items:center;padding:14px 22px;
  border-bottom:1px solid var(--line);background:var(--panel2)}
.filters label{display:flex;align-items:center;gap:8px;font:600 11px var(--cond);
  letter-spacing:.14em;text-transform:uppercase;color:var(--ink-dim)}
.filters select,.filters input[type=number]{background:var(--bg);border:1px solid var(--line);
  border-radius:3px;padding:4px 8px}
.filters input[type=range]{accent-color:var(--gold)}
.filters .val{color:var(--ink);min-width:44px;font-family:var(--mono)}
.filters input[type=checkbox]{accent-color:var(--gold);width:15px;height:15px}

/* ---- table ---- */
.wrap{padding:16px 22px;overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:1080px}
th{font:600 11px var(--cond);letter-spacing:.14em;text-transform:uppercase;color:var(--ink-dim);
  text-align:left;padding:8px 10px;border-bottom:1px solid var(--gold-dim);cursor:pointer;
  user-select:none;white-space:nowrap;position:sticky;top:0;background:var(--bg)}
th .arr{color:var(--gold)}
td{padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top;
  font-variant-numeric:tabular-nums;white-space:nowrap}
td.title{white-space:normal;min-width:260px;max-width:420px}
td.title a{color:var(--ink);text-decoration:none;border-bottom:1px dotted var(--ink-faint)}
td.title a:hover,td.title a:focus{border-bottom-color:var(--gold);color:#fff}
td.title .src{display:block;font-size:11px;color:var(--ink-faint);margin-top:2px;letter-spacing:.05em}
tr.metal-gold td.metalcell{color:var(--gold)}
tr.metal-silver td.metalcell{color:var(--silver)}
tr.green{background:var(--good-bg)} tr.yellow{background:var(--warn-bg)}
tr.ending td.end{color:var(--hot);font-weight:700}
tr.ending td.end::before{content:"◉ ";animation:pulse 1.2s infinite}
@keyframes pulse{50%{opacity:.35}}

/* % of melt gauge */
.gauge{display:flex;align-items:center;gap:8px}
.gauge .bar{width:86px;height:8px;background:var(--bg);border:1px solid var(--line);
  border-radius:2px;overflow:hidden}
.gauge .fill{height:100%}
.gauge.g .fill{background:var(--good)} .gauge.y .fill{background:var(--warn)}
.gauge.r .fill{background:var(--bad)}
.pct{font-weight:700}
.flags span{display:inline-block;background:var(--bad-bg);border:1px solid var(--bad);
  color:#eab3a9;border-radius:3px;padding:0 6px;font-size:11px;margin:1px 3px 1px 0}
.flags span.mild{border-color:var(--warn);background:var(--warn-bg);color:#e8d3a0}
.conf{display:inline-block;min-width:34px;text-align:center;border-radius:3px;padding:1px 5px}
.conf.hi{background:var(--good-bg);color:var(--good)}
.conf.mid{background:var(--warn-bg);color:var(--warn)}
.conf.lo{background:var(--bad-bg);color:var(--bad)}

h2{font:700 17px var(--cond);letter-spacing:.14em;text-transform:uppercase;
  margin:26px 22px 0;color:var(--ink-dim)}
h2 b{color:var(--ink)}
.empty{padding:40px 22px;color:var(--ink-faint);text-align:center;font-size:15px}
details.skips{margin:20px 22px;color:var(--ink-dim);font-size:12px}
details.skips summary{cursor:pointer;font:600 12px var(--cond);letter-spacing:.12em;text-transform:uppercase}
details.skips li{margin:4px 0 4px 18px}
footer{padding:20px 22px;color:var(--ink-faint);font-size:11px;line-height:1.6}
:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
</style>
</head>
<body>
<header>
  <div class="brand"><h1>Metal<span>Scout</span></h1><small>melt-value arbitrage scanner</small></div>
  <div class="spot" id="spotbar"><span style="color:var(--ink-faint)">loading spot…</span></div>
  <div class="meta" id="meta"></div>
</header>
<div id="banners"></div>
<div class="filters">
  <label>Metal
    <select id="f-metal"><option value="">all</option><option value="gold">gold</option><option value="silver">silver</option></select>
  </label>
  <label>Max % of melt
    <input type="range" id="f-pct" min="10" max="150" value="150" step="5"><span class="val" id="f-pct-val">150%</span>
  </label>
  <label>Min confidence
    <input type="range" id="f-conf" min="0" max="100" value="0" step="5"><span class="val" id="f-conf-val">0</span>
  </label>
  <label><input type="checkbox" id="f-flags" checked>Hide risk-flagged</label>
  <label><input type="checkbox" id="f-review">Show needs-review</label>
</div>

<h2>Opportunities &amp; watchlist <b id="count"></b></h2>
<div class="wrap"><table id="tbl">
  <thead><tr>
    <th data-k="title">Item</th><th data-k="metal">Metal</th>
    <th data-k="current_price">Bid/BIN</th><th data-k="all_in">All-in</th>
    <th data-k="melt">Melt</th><th data-k="pct">% of melt</th>
    <th data-k="end">Ends</th><th data-k="conf">Conf</th><th>Flags</th>
  </tr></thead>
  <tbody id="rows"></tbody>
</table><div class="empty" id="empty" hidden></div></div>

<div id="review-section" hidden>
  <h2>Needs review (no weight / no purity) <b id="rcount"></b></h2>
  <div class="wrap"><table><thead><tr><th>Item</th><th>Metal</th><th>Bid/BIN</th><th>Why</th><th>Ends</th></tr></thead>
  <tbody id="rrows"></tbody></table></div>
</div>

<details class="skips"><summary>Skipped / unparseable listings (parser improvement log)</summary><ul id="skips"></ul></details>
<footer>Melt = weight × purity × spot/g. All-in = price × (1+premium) × (1+tax) + shipping.
Green ≤ 70% of melt · yellow 70–80% · red row-glow = ends within 1 h. Estimates only — verify weight, purity, premium, and shipping on the listing before bidding. Not financial advice.</footer>

<script>
"use strict";
const $=s=>document.querySelector(s);
let DATA=null, sortKey="pct", sortAsc=true;

const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const usd=v=>v==null?"—":"$"+Number(v).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});

function timeLeft(iso){
  if(!iso) return {txt:"BIN / —",mins:Infinity};
  const ms=new Date(iso)-Date.now();
  if(isNaN(ms)) return {txt:"—",mins:Infinity};
  if(ms<=0) return {txt:"ended",mins:-1};
  const m=Math.floor(ms/60000);
  if(m<60) return {txt:m+"m",mins:m};
  if(m<1440) return {txt:Math.floor(m/60)+"h "+(m%60)+"m",mins:m};
  return {txt:Math.floor(m/1440)+"d "+Math.floor((m%1440)/60)+"h",mins:m};
}
function rowModel(l){
  const ev=l.evaluation||{};
  const t=timeLeft(l.end_time);
  return {title:l.title,url:l.url,source:l.source,metal:ev.metal||"?",
    current_price:l.current_price,all_in:ev.all_in_cost,melt:ev.melt_value,
    pct:ev.pct_of_melt,end:t.mins,endTxt:t.txt,conf:ev.confidence||0,
    flags:(ev.risk_flags||[]),review:!!ev.needs_review,skip:ev.skip_reason,
    weight:ev.weight_g,purity:ev.purity_label};
}
function render(){
  if(!DATA) return;
  const rows=(DATA.listings||[]).map(rowModel);
  const maxPct=+$("#f-pct").value/100, minConf=+$("#f-conf").value;
  const metal=$("#f-metal").value, hideFlags=$("#f-flags").checked;
  $("#f-pct-val").textContent=$("#f-pct").value+"%";
  $("#f-conf-val").textContent=minConf;

  const main=rows.filter(r=>!r.review && r.pct!=null)
    .filter(r=>!metal||r.metal===metal)
    .filter(r=>r.pct<=maxPct && r.conf>=minConf)
    .filter(r=>!hideFlags || r.flags.filter(f=>f!=="ambiguous_oz").length===0);
  main.sort((a,b)=>{let x=a[sortKey],y=b[sortKey];
    if(typeof x==="string"){x=x.toLowerCase();y=(y||"").toLowerCase()}
    if(x==null)return 1; if(y==null)return -1;
    return (x<y?-1:x>y?1:0)*(sortAsc?1:-1);});

  $("#count").textContent="("+main.length+")";
  $("#rows").innerHTML=main.map(r=>{
    const pctP=r.pct*100;
    const cls=[r.metal==="gold"?"metal-gold":"metal-silver",
      pctP<=70?"green":pctP<=80?"yellow":"", r.end>=0&&r.end<=60?"ending":""].join(" ");
    const g=pctP<=70?"g":pctP<=80?"y":"r";
    const fills=Math.min(100,pctP);
    return `<tr class="${cls}">
      <td class="title"><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>
        <span class="src">${esc(r.source)} · ${r.weight!=null?r.weight+" g":"?"} · ${esc(r.purity||"")}</span></td>
      <td class="metalcell">${esc(r.metal)}</td>
      <td>${usd(r.current_price)}</td><td>${usd(r.all_in)}</td><td>${usd(r.melt)}</td>
      <td><div class="gauge ${g}"><div class="bar"><div class="fill" style="width:${fills}%"></div></div>
        <span class="pct">${pctP.toFixed(1)}%</span></div></td>
      <td class="end">${esc(r.endTxt)}</td>
      <td><span class="conf ${r.conf>=70?"hi":r.conf>=40?"mid":"lo"}">${r.conf}</span></td>
      <td class="flags">${r.flags.map(f=>`<span class="${f==="ambiguous_oz"||f==="untested"?"mild":""}">${esc(f)}</span>`).join("")}</td>
    </tr>`;}).join("");
  $("#empty").hidden=main.length>0;
  $("#empty").textContent=(DATA.listings||[]).length===0
    ?"No listings yet. If the first scan just started, wait a cycle — otherwise check the source status chips above for errors."
    :"No rows match the current filters.";

  const review=rows.filter(r=>r.review);
  $("#review-section").hidden=!$("#f-review").checked||review.length===0;
  $("#rcount").textContent="("+review.length+")";
  $("#rrows").innerHTML=review.map(r=>`<tr>
    <td class="title"><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a>
      <span class="src">${esc(r.source)}</span></td>
    <td>${esc(r.metal)}</td><td>${usd(r.current_price)}</td>
    <td>${esc(r.skip||"")}</td><td>${esc(r.endTxt)}</td></tr>`).join("");
}
function renderHeader(){
  const s=DATA.spot||{}, parts=[];
  for(const[m,cls,sym]of[["gold","au","AU"],["silver","ag","AG"]]){
    const q=s[m];
    parts.push(q?`<div class="q ${cls}"><span class="lbl">${sym} spot</span>
      <b>$${q.usd_per_ozt.toFixed(2)}/ozt</b>
      <i>$${q.usd_per_gram.toFixed(3)}/g · ${q.provider}${q.stale?" · STALE "+q.age_minutes+"m":""}</i></div>`
      :`<div class="q ${cls}"><span class="lbl">${sym} spot</span><b>—</b><i>unavailable</i></div>`);
  }
  $("#spotbar").innerHTML=parts.join("");
  const chips=(DATA.sources||[]).map(x=>
    `<span class="badge ${x.ok?"ok":"err"}" title="${esc(x.message)}">${esc(x.source)}${x.ok?" ✓":" ✗"}</span>`).join("");
  $("#meta").innerHTML=`last scan: ${new Date(DATA.generated_at*1000).toLocaleTimeString()}
    · threshold ${(DATA.config.threshold_pct*100).toFixed(0)}%<br>${chips}`;
  const b=[];
  if((s.gold&&s.gold.stale)||(s.silver&&s.silver.stale))
    b.push(`<div class="banner warn">Spot price is stale (provider unreachable). Melt values use the last known price — treat % of melt with suspicion.</div>`);
  if(!s.gold&&!s.silver)
    b.push(`<div class="banner err">No spot prices available${s.error?": "+esc(s.error):""}. Melt math is disabled until a price is fetched.</div>`);
  (DATA.sources||[]).filter(x=>!x.ok).forEach(x=>
    b.push(`<div class="banner err"><b>${esc(x.source)}</b> failed: ${esc(x.message)}</div>`));
  $("#banners").innerHTML=b.join("");
  const sk=DATA.skipped||[];
  $("#skips").innerHTML=sk.length?sk.map(x=>`<li>[${esc(x.source)}] ${esc(x.reason)} — ${esc(x.title)}</li>`).join(""):"<li>none this scan</li>";
}
async function load(){
  try{
    const r=await fetch("data.json?ts="+Date.now());
    if(!r.ok) throw new Error("HTTP "+r.status);
    DATA=await r.json();
    renderHeader(); render();
    setTimeout(load,(DATA.config.auto_refresh_seconds||120)*1000);
  }catch(e){
    $("#banners").innerHTML=`<div class="banner err">Could not load data.json (${esc(e.message)}). Is the scanner running? Retrying in 30 s…</div>`;
    setTimeout(load,30000);
  }
}
document.querySelectorAll("th[data-k]").forEach(th=>{
  th.addEventListener("click",()=>{
    const k=th.dataset.k;
    sortAsc = sortKey===k ? !sortAsc : true; sortKey=k;
    document.querySelectorAll("th .arr").forEach(a=>a.remove());
    th.insertAdjacentHTML("beforeend",`<span class="arr"> ${sortAsc?"▲":"▼"}</span>`);
    render();
  });
});
["f-metal","f-pct","f-conf","f-flags","f-review"].forEach(id=>
  $("#"+id).addEventListener("input",render));
setInterval(()=>DATA&&render(),30000); // keep countdowns fresh
load();
</script>
</body>
</html>
"""
