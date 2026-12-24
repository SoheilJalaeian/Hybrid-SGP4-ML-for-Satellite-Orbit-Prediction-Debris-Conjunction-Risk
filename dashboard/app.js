const $ = selector => document.querySelector(selector);
const paths = {
  overview:"M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  forecasts:"M3 3v18h18 M6 15l5-6 4 3 6-8",
  conjunctions:"M4 4l16 16M4 20L20 4M14 4h6v6M4 14v6h6M4 10V4h6M14 20h6v-6",
  risk:"M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M12 7v5m0 4h.01",
  info:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v5m0-9h.01",
  download:"M12 3v12m-5-5 5 5 5-5 M4 15v5h16v-5",
  clock:"M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 6v6l4 2",
  calendar:"M4 5h16v16H4zM4 10h16M8 3v4m8-4v4",
  sliders:"M3 7h5m5 0h8M3 17h9m5 0h4 M8 5h5v4H8zM12 15h5v4h-5z",
  satellite:"M5 12l7 7 6-6-7-7z M3 5l3-3 4 4-3 3z M15 18l3-3 4 4-3 3zM14 10l5-5m-4-2q6 0 6 6M3 15q0 6 6 6m-3-6q0 3 3 3",
  debris:"M4 5l6-2 2 6-6 2z M14 12l5-2 3 6-5 4-5-3z M5 15l4 4-6 2z M17 4h2v2h-2z",
  warning:"M10.3 4a2 2 0 0 1 3.4 0l8.1 14a2 2 0 0 1-1.7 3H3.9a2 2 0 0 1-1.7-3zM12 9v4m0 4h.01",
  distance:"M3 4v16M21 4v16M6 12h12m-9-3-3 3 3 3m6-6 3 3-3 3",
  arrow:"M3 12h17m-6-6 6 6-6 6",
  next:"M9 6l6 6-6 6",
  expand:"M3 9V3h6M15 3h6v6M3 15v6h6m6 0h6v-6",
  plus:"M5 12h14m-7-7v14",minus:"M5 12h14",close:"M5 5l14 14M5 19 19 5",
  reset:"M4 4v6h6 M4 10a8 8 0 1 1 1 7",
  play:"M6 4l13 8-13 8z",pause:"M6 5h4v14H6zM14 5h4v14h-4z",
  chart:"M4 20v-7m5 7V5m6 15V9m5 11V3",
  search:"M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6",
  target:"M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 1v6m0 10v6M1 12h6m10 0h6",
};
function icon(key) {
  const fill = ["play","pause"].includes(key)?"currentColor":"none";
  return `<svg class="svg" viewBox="0 0 24 24" aria-hidden="true" fill="${fill}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`;
}
const {metrics, config, pairs, bands, events, forecasts, tracks} = DATA;
const {catalog, forecast, risk} = metrics;
const start = new Date(DATA.snapshot);
const {duration_s:duration, threshold_km:limit} = config.catalog;
const names = Object.fromEntries(tracks.objects.map(o=>[o.id,o.name]));
const spacecraft = {14780:"Landsat 5",25338:"NOAA-15",26536:"NOAA-16"};
const methods = {sgp4:"SGP4",bias:"Training bias",orbit:"Orbit ML",weather:"Orbit + weather"};
const number = n => n.toLocaleString("en-US");
const clock = t => t.toISOString().slice(11,19);
const date = t => t.toLocaleDateString("en-GB",{timeZone:"UTC",day:"2-digit",month:"short",year:"numeric"});
const esc = s => String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");
const pct = v => (100*v).toFixed(1)+"%";
const pages = {overview:"Overview",conjunctions:"Conjunctions",forecasts:"Orbit forecasts",risk:"Risk model"};
let dispose, current, selectedPair, sat = "all", cutoff = risk.test.model.threshold;
const tip = $("#tip");
function showTip(e,msg) {
  tip.textContent = msg;
  tip.hidden = false;
  tip.style.left = Math.max(4, Math.min(innerWidth-tip.offsetWidth-10,e.clientX+12))+"px";
  tip.style.top = Math.max(4, Math.min(innerHeight-tip.offsetHeight-10,e.clientY+14))+"px";
}
function hideTip(){tip.hidden=true}
window.addEventListener("scroll",hideTip,true);
function modal(title,html) {
  hideTip();
  $("#dialog-title").textContent = title;
  $("#modal").innerHTML = html;
  $("dialog").showModal();
}
function facts(items) {
  return `<dl>${items.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>`;
}
function spark(values,key) {
  if (values.length<2) return "";
  const max = Math.max(...values)||1, min = Math.min(...values);
  const dots = values.map((v,i)=>[i*110/(values.length-1),36-(v-min)*31/(max-min||1)]);
  const d = "M"+dots.map(([x,y])=>x.toFixed(2)+","+y.toFixed(2)).join(" L");
  return `<svg class="spark" viewBox="0 0 110 45" aria-hidden="true">
    <defs><linearGradient id="g${key}" x1="0" y1="0" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".31"/><stop offset="1" stop-color="currentColor" stop-opacity="0"/></linearGradient></defs>
    <path fill="url(#g${key})" d="${d}V45H0Z"/><path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" d="${d}"/></svg>`;
}
function stats(rows) {
  return `<div class="stats">${rows.map(([key,label,value,unit,small,values=[],help=""],i)=>`
    <article class="card stat c${i}" ${help?'data-tip="'+esc(help)+'" tabindex="0"':""}>
      <div class="stat-label">${icon(key)}${label}</div>
      <strong>${value} <small>${unit}</small></strong>
      <div class="caption">${small}</div>${spark(values,key)}
    </article>`).join("")}</div>`;
}
function overviewStats() {
  const temporal = Array.from({length:18},()=>[]);
  for (const p of pairs) temporal[Math.min(17,Math.floor(p.elapsed_s*18/duration))].push(p.miss_km);
  const ageLabel = "Objects by element age · 2 h bins over the first 48 h";
  const bins = " over time · "+(duration/18/60).toFixed(1)+" min bins";
  return stats([
    ["satellite","Active satellites",number(catalog.sizes.active),"","Sampled from "+number(catalog.available.active),DATA.ages[0],ageLabel],
    ["debris","Debris objects",number(catalog.sizes["cosmos-2251-debris"]),"","COSMOS 2251 fragments",DATA.ages[1],ageLabel],
    ["warning","Close approaches",catalog.screen.flagged,"","Within "+limit+" km",temporal.map(a=>a.length),"Pair count"+bins],
    ["distance","Closest approach",pairs[0]?.miss_km.toFixed(3)??"—",pairs.length?"km":"","Minimum miss distance",temporal.filter(a=>a.length).map(a=>Math.min(...a)),"Minimum distance"+bins+" with approaches"]
  ]);
}
function tool(cls,key,text) {
  return `<button class="icon ${cls}" aria-label="${text}" title="${text}">${icon(key)}</button>`;
}
function globe() {
  return `<article class="card globe">
    <div class="sky">
      <canvas tabindex="0" aria-label="SGP4 orbit simulation. Drag or use arrow keys to rotate."></canvas>
      <div class="overlay"><h2>Orbital view</h2>
        <div class="legend"><button data-layer="0" aria-pressed="true"><i></i>Active</button><button data-layer="1" aria-pressed="true"><i></i>Debris</button></div>
      </div>
      ${tool("expand","expand","Expand globe")}
      <div class="camera">${tool("plus","plus","Zoom in")}${tool("minus","minus","Zoom out")}${tool("reset","reset","Reset camera")}</div>
      <button class="note" id="scope">${icon("info")} ${tracks.objects.length} objects shown</button>
    </div>
    <div class="timeline">${tool("play","play","Play simulation")}<time></time>
      <input type="range" min="0" step="any" value="0" aria-label="Seconds into simulation">
      <span>+${duration/3600}h</span>
      <select aria-label="Playback speed">${[1,10,60,120,300,600].map(n=>`<option value="${n}" ${n===120?"selected":""}>${n}×</option>`).join("")}</select>
    </div>
  </article>`;
}
function panel(title,body,action="",extra="") {
  return `<article class="card ${extra}"><div class="panel-head"><h2>${title}</h2>${action}</div>${body}</article>`;
}
function badge(p) {
  return `<span class="badge ${p.miss_km<3?"pink":p.miss_km<5?"gold":"blue"}" title="Geometric distance only">${p.miss_km.toFixed(3)} km</span>`;
}
function approachTable(rows,full=false) {
  if (!rows.length) return '<div class="empty">No approaches match this selection.</div>';
  return `<div class="scroll"><table class="pairs"><thead><tr>
    <th>Satellite</th><th>Debris ID</th><th>Miss distance</th><th>TCA (UTC)</th>${full?"<th>Speed</th><th>Element age (sat / debris)</th>":""}<th></th>
    </tr></thead><tbody>${rows.map(p=>{
      const name = esc(names[p.active_id].split(" (")[0]);
      return `<tr data-pair="${pairs.indexOf(p)}">
        <td><button title="${esc(names[p.active_id])}">${name}</button><small>${p.active_id}</small></td>
        <td>${p.debris_id}</td><td>${badge(p)}</td><td>${clock(new Date(p.tca_utc))}</td>
        ${full?`<td>${p.speed_kms.toFixed(3)} km/s</td><td>${p.active_age_h.toFixed(1)} / ${p.debris_age_h.toFixed(1)} h</td>`:""}
        <td>${icon("next")}</td></tr>`;
    }).join("")}</tbody></table></div>`;
}
function pairDetails(p) {
  modal("Close approach",`<h3>${esc(names[p.active_id])} &amp; COSMOS 2251 DEB</h3>
    ${facts([["NORAD IDs",p.active_id+" / "+p.debris_id],["Closest approach (UTC)",date(new Date(p.tca_utc))+" · "+p.tca_utc.slice(11,23)],
      ["Miss distance",p.miss_km.toFixed(6)+" km"],["Relative speed",p.speed_kms.toFixed(4)+" km/s"],
      ["Element ages at approach",p.active_age_h.toFixed(2)+" h / "+p.debris_age_h.toFixed(2)+" h"]])}
    <p>SGP4 estimates the separation between these objects. Collision probability requires uncertainties and object sizes.</p>
    <button class="btn primary" id="focus">${icon("target")}Show on globe</button>`);
  $("#focus").onclick = () => {
    $("dialog").close();
    selectedPair = p;
    if (current!=="overview") location.hash = "overview";
    else render();
  };
}
function overview() {
  const list = panel("Closest approaches",approachTable(pairs.slice(0,6)),
    `<a href="#conjunctions">View all ${icon("arrow")}</a>`,"recent");
  const focus = selectedPair?`<div class="focus-line">Tracking ${esc(names[selectedPair.active_id])} and debris ${selectedPair.debris_id} · TCA ${clock(new Date(selectedPair.tca_utc))} UTC <button id="clear">Clear pair ${icon("close")}</button></div>`:"";
  return overviewStats()+focus+`<div class="layout">${globe()}${list}</div><div class="layout charts">
    ${forecastPanel()}${altitudePanel()}</div>`;
}
function conjunctions() {
  return overviewStats()+panel("Screened approaches",`
    <div class="filters"><label>${icon("search")}<input id="query" placeholder="Search satellite or NORAD ID" aria-label="Search satellite or NORAD ID"></label>
    <select id="distance" aria-label="Maximum miss distance">${[...new Set([limit,5,3,2])].filter(x=>x<=limit).map(x=>`<option value="${x}">Within ${x} km</option>`).join("")}</select>
    <select id="sort" aria-label="Sort approaches"><option value="miss_km">Closest first</option><option value="elapsed_s">Earliest first</option><option value="speed_kms">Fastest first</option></select>
    <span id="count"></span></div><div id="results"></div>
    <p class="fine">TCA is the time of closest approach. Colors mark distances below 3 km, below 5 km and 5 km or more. These are geometric estimates only.</p>`);
}
function filteredPairs() {
  const q = $("#query").value.trim().toLowerCase(), key = $("#sort").value;
  return pairs.filter(p=>p.miss_km<=+$("#distance").value && [p.active_id,p.debris_id,names[p.active_id]].some(v=>String(v).toLowerCase().includes(q)))
    .sort((a,b)=>(a[key]-b[key])*(key==="speed_kms"?-1:1));
}
function updatePairs() {
  const rows = filteredPairs();
  $("#results").innerHTML = approachTable(rows,true);
  $("#count").textContent = rows.length+" of "+pairs.length+" pairs";
}
function satelliteSelect() {
  return `<select id="sat" aria-label="Forecast satellite"><option value="all">All satellites</option>
    ${Object.entries(spacecraft).map(([id,label])=>`<option value="${id}" ${sat===id?"selected":""}>${label}</option>`).join("")}</select>`;
}
function forecastRows(){return forecasts.filter(r=>sat==="all" || r[0]===+sat)}
function median(values) {
  values.sort((a,b)=>a-b);
  const mid = (values.length-1)/2;
  return (values[Math.floor(mid)]+values[Math.ceil(mid)])/2;
}
function axis(max,labels,body,tipLabels) {
  return `<div class="plot">
    ${Array.from({length:5},(_,i)=>`<div class="gridline" style="bottom:${25*i}%"><span>${+(max*i/4).toFixed(2)}</span></div>`).join("")}
    ${body}
    <div class="hits">${tipLabels.map(t=>`<span data-tip="${esc(t)}"></span>`).join("")}</div>
    <div class="ticks">${labels.map(([x,t])=>`<span style="left:${x}%">${t}</span>`).join("")}</div></div>`;
}
function forecastPanel() {
  const rows = forecastRows(), begin = Date.parse(forecast.cuts[2].slice(0,10));
  const week = 7*86400000;
  const groups = new Map();
  for (const row of rows) {
    const i = Math.floor((Date.parse(row[1])-begin)/week);
    if (!groups.has(i)) groups.set(i,[]);
    groups.get(i).push(row);
  }
  const key = forecast.selected, model = 2+Object.keys(methods).indexOf(key);
  const pts = [...groups.keys()].sort((a,b)=>a-b).map(i=>{
    const group = groups.get(i), label = date(new Date(begin+i*week)).slice(0,6);
    return [label,median(group.map(r=>r[2])),median(group.map(r=>r[model]))];
  });
  const max = Math.ceil(Math.max(...pts.flatMap(p=>p.slice(1)))*2)/2||1;
  const x = i => i*100/Math.max(1,pts.length-1);
  const svg = `<svg viewBox="0 0 100 100" preserveAspectRatio="none">${[1,2].map(k=>
    `<polyline points="${pts.map((p,i)=>x(i)+","+(100-p[k]*100/max)).join(" ")}" vector-effect="non-scaling-stroke" fill="none" stroke-width="2.2" stroke="${k===1?"var(--purple)":"var(--cyan)"}"/>`).join("")}</svg>`;
  const chart = axis(max,pts.map((p,i)=>[x(i),p[0]]).filter((_,i)=>i%5===0),svg,
    pts.map(p=>p[0]+" · SGP4 "+p[1].toFixed(3)+" km · "+methods[key]+" "+p[2].toFixed(3)+" km"));
  return panel("Forecast error",`<div class="keys"><span><i class="purple"></i>SGP4</span><span><i></i>${methods[key]}</span><span>Weekly median · km</span></div>${chart}`,
    current==="overview"?satelliteSelect():'<span>Test set</span>',"plot-card");
}
function altitudePanel() {
  const max = Math.ceil(Math.max(...bands.map(r=>r.active+r.debris))/100)*100;
  const body = `<div class="bars">${bands.map(r=>`<div><b style="height:${r.debris/max*100}%"></b><b style="height:${r.active/max*100}%"></b></div>`).join("")}</div>`;
  const chart = axis(max,bands.map((b,i)=>[i*100/bands.length,b.lower_km]).filter((_,i)=>i%6===0),body,
    bands.map(r=>r.lower_km+"–"+r.upper_km+" km · "+r.active+" active · "+r.debris+" debris"));
  return panel("Altitude distribution",`<div class="keys"><span><i></i>Active</span><span><i class="gold"></i>Debris</span><span>Altitude · km</span></div>${chart}`,
    `<button class="link" id="bands">All bands ${icon("arrow")}</button>`,"plot-card");
}
function simpleTable(head,rows) {
  return `<div class="scroll"><table><thead><tr>${head.map(t=>"<th>"+t+"</th>").join("")}</tr></thead><tbody>${rows.map(r=>"<tr>"+r.map(x=>"<td>"+x+"</td>").join("")+"</tr>").join("")}</tbody></table></div>`;
}
function forecastPage() {
  const data = sat==="all"?forecast.test:forecast.by_id[sat], chosen = data[forecast.selected];
  const gain = 100*(1-chosen.median/data.sgp4.median);
  const cards = stats([
    ["satellite","Test pairs",number(chosen.n),"",spacecraft[sat]||"All satellites"],
    ["distance","SGP4 median",data.sgp4.median.toFixed(4),"km","Baseline disagreement"],
    ["forecasts","ML median",chosen.median.toFixed(4),"km",methods[forecast.selected]],
    ["chart","Median change",Math.abs(gain).toFixed(2),"%",gain>=0?"Lower with ML":"Higher with ML"]
  ]);
  const table = simpleTable(["Method","Median (km)","P90 (km)","3D RMSE (km)","Transverse MAE (km)"],
    Object.entries(data).map(([key,v])=>[methods[key],...[v.median,v.p90,v.rmse,v.transverse_mae].map(x=>x.toFixed(4))]));
  const range = forecast.sensitivity.km_percentiles.map(n=>(n*1000).toFixed(1));
  return cards+panel("Held-out forecasts",table,satelliteSelect())+
    `<div class="layout charts">${forecastPanel()}${panel("Reading the comparison",`<div class="explain">
    <p>Each forecast uses an older orbit fit to predict the position at a later fit’s epoch. The later fit is a proxy for the actual position.</p>
    <p>Validation selected <b>${methods[forecast.selected]}</b> among the ML variants. The benchmark recommends <b>${methods[forecast.recommended]}</b>.</p>
    <p>Across all satellites the 95% resampling range for the median reduction was <b>${range.join(" to ")} m</b>.${range[0]<=0&&range[1]>=0?" It includes zero, so a consistent improvement remains uncertain.":""}</p></div>`)}</div>`;
}
function evaluate() {
  let tp=0, fp=0, tn=0, fn=0;
  for (const row of events) {
    if (row[2]>=cutoff) row[4]?tp++:fp++;
    else row[4]?fn++:tn++;
  }
  return {tp,fp,fn,tn,alerts:tp+fp,precision:tp/(tp+fp)||0,recall:tp/(tp+fn)||0,f2:5*tp/(5*tp+4*fn+fp)||0};
}
function riskPage() {
  return `<div id="risk-stats"></div>`+panel("Logistic alert threshold",`
    <div class="tune"><output for="cutoff"></output><input id="cutoff" type="range" min="0" max="1" step="any" value="${cutoff}" aria-label="Logistic score cutoff"><button id="default" class="btn">Reset cutoff</button></div>
    <div id="scores"></div>
    <p class="fine">The saved cutoff (${risk.test.model.threshold.toFixed(4)}) maximizes validation F2. Adjustments here explore held-out events only. A positive is a final log₁₀ risk ≥ ${risk.test.early.threshold}. Scores rank historical ESA assessments and do not apply to the catalog screen.</p>`)+
    panel("Historical events",`<div id="event-rows"></div>`,
    `<select id="subset" aria-label="Filter ESA events"><option value="positive">Final positives</option><option value="alert">Model alerts</option><option value="miss">Missed positives</option><option value="false">False alerts</option><option value="all">All test events</option></select>`,"event-panel");
}
function updateRisk() {
  const model = evaluate();
  $("#risk-stats").innerHTML = stats([
    ["chart","Test events",number(events.length),"",risk.counts.test.sum+" final positives"],
    ["target","True positives",model.tp,"",pct(model.recall)+" recall"],
    ["warning","False alerts",model.fp,"",pct(model.precision)+" precision"],
    ["risk","Missed positives",model.fn,"","Logistic classifier"]
  ]);
  $("output").textContent = cutoff.toFixed(4);
  $("#cutoff").style.setProperty("--fill",cutoff*100+"%");
  $("#scores").innerHTML = simpleTable(["Rule","Alerts","Hits","False alerts","Misses","Precision","Recall","F2"],
    [risk.test.early,model].map((r,i)=>[i?"Logistic":"Early risk",r.alerts,r.tp,r.fp,r.fn,pct(r.precision),pct(r.recall),r.f2.toFixed(4)]));
  const rows = events.filter(r=>({positive:r[4],alert:r[2]>=cutoff,miss:r[4]&&r[2]<cutoff,false:!r[4]&&r[2]>=cutoff,all:true}[$("#subset").value]));
  $("#event-rows").innerHTML = rows.length?simpleTable(["Event ID","Early lead (days)","Early log₁₀ risk","Model score","Final log₁₀ risk","Logistic outcome"],
    rows.map(([id,early,score,final,high,days])=>[id,days.toFixed(3),early.toFixed(3),score.toFixed(4),final.toFixed(3),
      score>=cutoff?(high?"Hit":"False alert"):(high?"Miss":"True negative")])):'<div class="empty">No events match this filter.</div>';
}

function exportModal() {
  const rows = current==="conjunctions"?filteredPairs():pairs;
  const files = [
    ["approaches","Close approaches"+(current==="conjunctions"?" · filtered":""),Object.keys(pairs[0]||{}),rows.map(Object.values)],
    ["bands","Altitude bands",Object.keys(bands[0]),bands.map(Object.values)],
    ["forecasts","Forecast errors · "+(spacecraft[sat]||"All satellites"),["norad","origin_date",...Object.keys(methods).map(k=>k+"_error_km")],forecastRows()],
    ["events","ESA test events",["event_id","early_risk","score","final_risk","high_risk","early_days","cutoff","model_alert"],events.map(r=>[...r,cutoff,+(r[2]>=cutoff)])],
    ["metrics","Saved run metrics"]
  ];
  modal("Export data",files.map(([key,name,head,records],i)=>`<button class="file" data-file="${i}" ${records?.length===0?"disabled":""}>${name}<small>${head?number(records.length)+(records.length===1?" row":" rows")+" · CSV":"JSON"}</small>${icon("download")}</button>`).join(""));
  document.querySelectorAll(".file").forEach(btn=>btn.onclick = ()=>{
    const [key,,cols,body] = files[btn.dataset.file];
    const data = cols?[cols,...body].map(row=>row.join(",")).join("\r\n")+"\r\n":JSON.stringify(metrics,null,2);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([data],{type:cols?"text/csv":"application/json"}));
    a.download = key+(cols?".csv":".json");
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    $("dialog").close();
  });
}
function details() {
  modal("Run details",facts([["Snapshot",date(start)+" · "+clock(start)+" UTC"],["Propagation","SGP4 · WGS-72"],
    ["Screening window",duration/3600+" h · "+config.catalog.step_s+" s steps"],["Sample size",number(Object.values(catalog.sizes).reduce((a,b)=>a+b))+" objects"],
    ["Refined candidates",number(catalog.screen.candidates)],["Pairs within "+limit+" km",catalog.screen.flagged],
    ["Random seed",config.seed],["Forecast test pairs",number(forecast.test.sgp4.n)],["ESA test events",number(events.length)]])+
    '<p>The catalog uses frozen CelesTrak elements. Orbit corrections and ESA scores belong to separate historical experiments.</p>');
}
function info() {
  modal("About OrbitLab",`<p>This offline dashboard explores a hybrid SGP4 and machine learning research project.</p>
    <p>The globe shows ${tracks.objects.length} sampled objects, including all flagged pairs. Positions interpolate SGP4 states at ${tracks.step} s intervals. The display exaggerates altitude by 3.8× and uses illustrative lighting. The table uses refined distances from the original screen.</p>
    <p>Drag the globe to rotate it. Toggle groups using the legend, or select a close approach to inspect the pair at its closest point.</p>
    <p>Catalog and historical elements from CelesTrak. Event data derived from the <a href="https://doi.org/10.5281/zenodo.4463683" target="_blank" rel="noopener">ESA Collision Avoidance Challenge</a>, Uriot et al. (2021). Earth textures adapted with custom lighting from <a href="https://www.solarsystemscope.com/textures/" target="_blank" rel="noopener">Solar System Scope</a>. Both use <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener">CC BY 4.0</a>.</p>`);
}
function render() {
  dispose?.();
  dispose = null;
  hideTip();
  const hash = location.hash.slice(1);
  current = Object.hasOwn(pages,hash)?hash:"overview";
  const overviewMode = current==="overview";
  $("nav").innerHTML = Object.entries(pages).map(([key,title])=>`<a href="#${key}" ${key===current?'aria-current="page"':""}>${icon(key)}${title}</a>`).join("");
  $("h1").textContent = overviewMode?"Mission overview":pages[current];
  $("#subtitle").innerHTML = current==="forecasts"?icon("calendar")+forecast.cuts[2].slice(0,10)+" to "+forecast.cuts[3].slice(0,10)+" · Test partition":
    current==="risk"?icon("risk")+"ESA historical assessments · "+config.risk.early_days*24+" h warning":
    icon("calendar")+date(start)+"<b>·</b>"+clock(start)+" UTC<hr>"+icon("clock")+duration/3600+"h screening window";
  $("#content").innerHTML = {overview,conjunctions,forecasts:forecastPage,risk:riskPage}[current]();
  if (overviewMode) {
    dispose = createGlobe($(".globe"),selectedPair);
    $("#scope").onclick = info;
    if ($("#clear")) $("#clear").onclick = ()=>{selectedPair=null;render()};
    $("#bands").onclick = ()=>modal("Altitude bands",simpleTable(["Altitude (km)","Active","Debris","Total"],
      bands.map(r=>[r.lower_km+"–"+r.upper_km,r.active,r.debris,r.active+r.debris])));
  }
  if ($("#sat")) $("#sat").onchange = e=>{
    sat = e.target.value;
    if (overviewMode) {
      $(".plot-card .plot").outerHTML = new DOMParser().parseFromString(forecastPanel(),"text/html").querySelector(".plot").outerHTML;
    } else render();
  };
  if (current==="conjunctions") {
    $("#query").oninput = $("#sort").onchange = $("#distance").onchange = updatePairs;
    updatePairs();
  }
  if (current==="risk") {
    $("#cutoff").oninput = e=>{cutoff=+e.target.value;updateRisk()};
    $("#default").onclick = ()=>{cutoff=risk.test.model.threshold;$("#cutoff").value=cutoff;updateRisk()};
    $("#subset").onchange = updateRisk;
    updateRisk();
  }
}
$("#content").onclick = e=>{
  const row = e.target.closest("[data-pair]");
  if (row) pairDetails(pairs[row.dataset.pair]);
};
$("#content").onpointermove = e=>{
  const target = e.target.closest("[data-tip]");
  if (target) showTip(e,target.dataset.tip);
  else if (e.target.tagName!=="CANVAS") hideTip();
};
$("#content").onpointerleave = hideTip;
$("#content").onfocusin = e=>{
  if (e.target.dataset.tip) {
    const box = e.target.getBoundingClientRect();
    showTip({clientX:box.left,clientY:box.bottom},e.target.dataset.tip);
  }
};
$("#content").onfocusout = hideTip;
$("#about").innerHTML = icon("info");
$("#details").insertAdjacentHTML("afterbegin",icon("sliders"));
$("#export").insertAdjacentHTML("afterbegin",icon("download"));
$("#close").innerHTML = icon("close");
$("#close").onclick = ()=>$("dialog").close();
$("dialog").onclick = e=>{if (e.target===$("dialog")) e.target.close()};
$("#details").onclick = details;
$("#export").onclick = exportModal;
$("#about").onclick = info;
window.onhashchange = ()=>{selectedPair=location.hash==="#overview"?selectedPair:null;render();window.scrollTo(0,0)};
render();
