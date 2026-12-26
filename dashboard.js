"use strict";
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => "&#"+c.charCodeAt(0)+";");
const short = id => id.slice(-8).toUpperCase();
const date = time => new Date(time*1000).toLocaleString();
const units = level => level == null ? "—" : level+" dBm";
let data, cellular=false, paused=false, selected="", focusKey="", offset=0, revision=0;
let page=[], active, editAction, editKey, requestId=0;

function ago(time) {
  const seconds = Math.max(0, Math.floor(data.now-time));
  if (seconds < 60) return seconds+"s";
  if (seconds < 3600) return Math.floor(seconds/60)+"m";
  if (seconds < 86400) return Math.floor(seconds/3600)+"h";
  return Math.floor(seconds/86400)+"d";
}

function displayName(group) {
  const named=group.members.find(m=>m.name);
  const server=group.members.some(m=>m.sources.some(s=>s.details.server));
  return group.label || (server?"Server (this PC)":"") || named?.name || group.members[0].kind || "Unknown device";
}

function readings(group) {
  return group.members.flatMap(m=>m.sources.map(s=>({...s,member:m})));
}

function matches(r) {
  return (!$("protocol").value || r.member.protocol===$("protocol").value)
    && r.source.startsWith($("receiver").value)
    && (+$("period").value===0 || data.now-r.last<= +$("period").value)
    && (!$("strength").value || r.signal!=null && r.signal>= +$("strength").value);
}

function visible() {
  let query=$("search").value.toLowerCase().trim();
  if (/^[a-f0-9]{2}(-[a-f0-9]{2}){1,5}$/.test(query)) query=query.replaceAll("-",":");
  const items=[];
  for (const g of data.groups) {
    if ((g.members[0].protocol==="Cell")!==cellular) continue;
    const rows=readings(g).filter(matches);
    if (!rows.length) continue;
    if ($("shared").checked && !rows.some(r=>r.source.startsWith("PC ") &&
        rows.some(p=>p.member.id===r.member.id && p.source.startsWith("Pixel ")))) continue;
    const terms=[g.label,...rows.flatMap(r=>[r.source,r.member.protocol,r.member.id,r.member.name,r.member.kind,...r.member.evidence,...Object.values(r.details),r.details.mac?.replaceAll(":","")])];
    if (query && !terms.join(" ").toLowerCase().includes(query)) continue;
    const best=rows.sort((a,b)=>(b.signal??-999)-(a.signal??-999) || b.last-a.last)[0];
    items.push({g,rows,best,last:Math.max(...rows.map(r=>r.last)),
      count:rows.reduce((sum,r)=>sum+r.count,0)});
  }
  const sort={
    "Strongest":(a,b)=>(b.best.signal??-999)-(a.best.signal??-999) || b.last-a.last,
    "Most recent":(a,b)=>b.last-a.last,
    "Most samples":(a,b)=>b.count-a.count,
    "Name":(a,b)=>displayName(a.g).localeCompare(displayName(b.g))
  };
  return items.sort(sort[$("order").value]);
}

function bars(level) {
  if (level==null) return "—";
  const ticks=[-160,-85,-72,-60].map((cut,i)=>
    '<i class="'+(level>=cut?"filled":"")+'"></i>').join("");
  return '<span class="bars">'+ticks+'</span>'+level;
}

function draw() {
  if (!data) return;
  $("health").innerHTML=Object.entries(data.health).map(([source,state])=>
    `<span class="${/Waiting|Retry|Starting|Cached/.test(state)?"off":"ok"}"><strong>${esc(source)}</strong>${esc(state)}</span>`).join("");
  if (data.ble && !cellular) {
    $("health").insertAdjacentHTML("beforeend",`<span class="ble-count"><strong>BLE · 60s</strong>PC ${data.ble["PC BLE"]} · Pixel ${data.ble["Pixel BLE"]}</span>`);
  }
  if (!$("atlas").hidden) {
    window.atlasView?.update();
    return;
  }
  const items=visible();
  const samples=items.reduce((sum,item)=>sum+item.count,0);
  const entity=cellular?"channel":"group";
  $("total").textContent=items.length+" "+entity+(items.length===1?"":"s")+"  ·  "+
    samples.toLocaleString()+(samples===1?" sample":" samples");
  if (!items.some(item=>item.g.id===selected)) {
    selected=items[0]?.g.id || "";
    focusKey="";
  }
  $("rows").innerHTML=items.map(({g,best,rows,last})=>{
    const m=best.member;
    const sources=new Set(rows.map(r=>r.source.split(" ")[0]));
    const address=best.details.mac||m.sources.find(r=>r.details.mac)?.details.mac;
    const security=best.details.security || m.sources.find(r=>r.details.security)?.details.security;
    const summary=m.protocol==="Wi-Fi"?[security,best.details.channel?"Ch "+best.details.channel:"",address].filter(Boolean).join(" · "):"";
    const subtitle=summary || (cellular?"Shared channel":(m.kind || "Unknown")+" · "+(address || short(m.id)));
    return `<button class="row" data-id="${esc(g.id)}" aria-pressed="${g.id===selected}">
      <span><span class="name">${esc(displayName(g))}</span><small title="${esc(subtitle)}">${esc(subtitle)}</small></span>
      <span class="tag ${m.protocol.toLowerCase()}">${esc(m.protocol)}${g.members.length>1?" +"+(g.members.length-1):""}</span>
      <span>${[...sources].join(" + ")}</span><span class="signal">${bars(best.signal)}</span>
      <span class="age">${ago(last)}</span></button>`;
  }).join("") || '<div class="empty">No matching signals.<p>Try a longer time window or clear a filter.</p></div>';
  const current=items.find(item=>item.g.id===selected);
  if (!current) {
    revision++;
    active=null;
    $("detail").innerHTML='<div class="empty">Waiting for a matching reading</div>';
    return;
  }
  const all=readings(current.g);
  const key=r=>r.member.id+"/"+r.source;
  const row=all.find(r=>key(r)===focusKey) || current.best;
  if (focusKey!==key(row)) {
    focusKey=key(row);
    offset=0;
    page=[];
  }
  active={...current,row,all};
  inspect();
  if (!offset) historyPage(0);
}

function radioFacts(row) {
  const m=row.member;
  const info=row.details;
  const pairs=[];
  function add(label,value) {
    if (Array.isArray(value)) value=value.join(" · ");
    if (value!=null && value!=="") pairs.push([label,value]);
  }
  add(m.protocol==="Wi-Fi"?"BSSID":"MAC",info.mac||m.sources.find(r=>r.details.mac)?.details.mac);
  add("Vendor prefix",info.vendor);
  const peer=m.sources.find(r=>r.source!==row.source && r.details.security);
  if (peer && (!info.security || info.security==="Unknown")) add("Security · "+peer.source,peer.details.security);
  if (m.protocol==="Wi-Fi") {
    add("Network",m.name || "Hidden or unavailable");
    if (info.security || !peer) add("Advertised security",info.security || "Unknown");
    add("Authentication",info.auth);
    add("Pairwise cipher",info.ciphers);
    add("Group cipher",info.groupCipher);
    add("Frame protection",info.pmf);
    add("Band",info.band);
    add("Channel",info.channel);
    add("Channel width",info.width?info.width+" MHz":null);
    add("Standard",info.standard);
    add("Windows quality",info.quality!=null?info.quality+"%":null);
    add("Capabilities",info.capabilities);
  } else if(m.protocol==="LAN") {
    add("Local IP",info.ip);
    add("Link",info.connection);
    add("Band",info.band);
    add("Drops",info.drops);
    add("Deauth events",info.deauth);
  } else if(m.protocol==="BLE"){
    add("Address type",info.addressType);
    if (info.focused) add("Scan mode","Focused");

    add("Advertisement",info.legacy==null?null:info.legacy?"Legacy":"Extended");
    add("Connectable",info.connectable==null?null:info.connectable?"Yes":"No");
    add("Primary PHY",({1:"1M",2:"2M",3:"Coded"})[info.phy]);
    add("Transmit power",info.tx!=null?units(info.tx):null);
  }
  add("First seen",date(m.first));
  add("Last seen",date(m.last));
  return '<dl class="radio-facts">'+pairs.map(([label,value])=>
    `<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`).join("")+'</dl>';
}

function inspect() {
  const {g,row,all}=active;
  const m=row.member;
  const compare=m.sources.length>1?`<div class="compare">${m.sources.map(r=>
    `<div><strong>${esc(r.source)}</strong><span>${units(r.signal)}</span><small>${ago(r.last)} ago · ${r.count.toLocaleString()} readings</small>${r.details.security?`<small>${esc(r.details.security)}</small>`:""}</div>`
  ).join("")}</div>`:"";
  const select=all.map((r,i)=>`<option value="${i}" ${r===row?"selected":""}>${esc(r.source)} · ${cellular?"Channel":short(r.member.id)}</option>`).join("");
  const actions=cellular?"":`<div class="actions">
    <button data-action="map">Show on map</button>
    <button data-action="label">Rename</button><button data-action="link">Link radio</button>
    ${g.members.length>1?'<button data-action="split">Unlink radio</button>':""}
    ${data.selectable.includes(m.id)||data.target===m.id?`<button data-action="target">${data.target===m.id?"Clear Pixel focus":"Focus on Pixel"}</button>`:""}
    </div>`;
  const panel=$("detail");
  const scroll=panel.scrollTop;
  panel.innerHTML=`<div class="block">
    <div class="eyebrow">${cellular?"Channel detail":"Device detail"}</div>
    <h2>${esc(displayName(g))}</h2>
    <p>${cellular?"Shared spectrum":g.members.length>1?"Manually linked radios":m.protocol==="Wi-Fi"?"Matched by BSSID":"Matched by "+m.protocol+" address"}</p>
    ${compare}
    <div class="line"><select id="source" aria-label="Inspect radio and receiver">${select}</select></div>
    ${cellular?"":`<p>${esc(m.name || "No advertised name")} · ${esc(m.kind || "Unknown")}</p>`}
    ${cellular?"":`<p>${esc(m.reason || "Limited evidence")}</p><p>${esc(m.evidence.join(" · "))}</p>`}
    ${cellular?"":radioFacts(row)}
    ${actions}</div>
    <div class="block"><div class="eyebrow">Latest reading</div>
    <div class="line"><span class="big">${units(row.signal)}</span><span>${row.mhz?row.mhz+" MHz":esc(row.source)}</span></div>
    <p>${date(row.last)} · ${row.count.toLocaleString()} ${row.count===1?"sample":"samples"}</p></div>
    <div class="block" id="log"></div>`;
  showHistory();
  panel.scrollTop=scroll;
}

async function historyPage(before) {
  const version=++revision;
  const {member,source}=active.row;
  const q=new URLSearchParams({id:member.id,source});
  if (before) q.set("before",before);
  try {
    const result=await get("/api/history?"+q);
    if (version!==revision) return;
    offset=before;
    page=result;
    showHistory();
  } catch {
    if (version===revision) $("log").textContent="Could not load readings";
  }
}

function showHistory() {
  const values=page.filter(v=>v.signal!=null).reverse();
  let chart="";
  if (values.length>1) {
    const points=values.map((v,i)=>[i*300/(values.length-1),Math.max(3,Math.min(84,(-v.signal-25)*.8))].join(",")).join(" ");
    chart=`<svg class="trace" viewBox="0 0 300 90" role="img" aria-label="Signal by sample, oldest to newest">
      <path d="M0 15H300M0 45H300M0 75H300" stroke="#d5dfef" stroke-dasharray="4 4"/>
      <polygon points="0,90 ${points} 300,90" fill="#edf3ff" opacity=".8"/>
      <polyline points="${points}" stroke="#345eea" stroke-width="2.2" stroke-linejoin="round" fill="none"/></svg>`;
  }
  $("log").innerHTML=`<div class="line"><div class="eyebrow">Sample history</div><small>${page.length} ${page.length===1?"reading":"readings"}</small></div>${chart}
    ${page.map(v=>`<div class="history" title="${esc(date(v.time))}"><span>${new Date(v.time*1000).toLocaleTimeString()}</span><span>${esc((v.name||v.link||"").slice(0,22))}</span><span>${units(v.signal)}</span></div>`).join("")}
    <div class="actions">${offset?'<button data-action="latest">Latest</button>':""}
    ${page.length===60?'<button data-action="older">Older readings</button>':""}</div>`;
}

async function get(path,options) {
  const response=await fetch(path,options);
  if (!response.ok) throw Error(response.status);
  return response.json();
}

async function refresh(force=false) {
  if (paused && !force) return;
  const current=++requestId;
  try {
    const fresh=await get("/api/inventory");
    if (current!==requestId || paused&&!force) return;
    data=fresh;
    $("live").textContent=paused?"Paused":"Live";
    $("live").classList.toggle("off",paused);
    if (!document.querySelector("aside select:focus")) draw();
  } catch {
    $("live").textContent="Offline";
    $("live").classList.add("off");
  }
}

async function save(action,id,value) {
  try {
    await get("/api/edit",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action,id,value})});
    $("editor").close();
    await refresh(true);
  } catch {
    alert("Could not save the change. Check the receiver and try again.");
  }
}

$("detail").onchange=e=>{
  const row=active.all[Number(e.target.value)];
  focusKey=row.member.id+"/"+row.source;
  offset=0;
  page=[];
  e.target.blur();
  draw();
};
$("detail").onclick=e=>{
  const action=e.target.dataset.action;
  if (!action) return;
  if (action==="map") return window.atlasView.open(active.row.member.id);
  const {g,row}=active;
  editKey=row.member.id;
  if (action==="latest") return historyPage(0);
  if (action==="older") return historyPage(page.at(-1).seq);
  if (action==="target") return save(action,data.target===editKey?"":editKey,"");
  editAction=action;
  $("editTitle").textContent={label:"Rename device",link:"Link this radio",split:"Unlink this radio"}[action];
  $("label").hidden=action!=="label";
  $("label").value=g.label||"";
  $("destination").hidden=action!=="link";
  $("destination").required=action==="link";
  $("destination").innerHTML='<option value="">Choose a device</option>'+data.groups
    .filter(d=>d.id!==g.id && d.members[0].protocol!=="Cell")
    .map(d=>`<option value="${esc(d.members[0].id)}">${esc(displayName(d))} · ${short(d.members[0].id)}</option>`).join("");
  $("explain").textContent=action==="label"?"Clear the name to use the broadcast label.":
    "Move "+row.member.protocol+" "+short(editKey)+(action==="split"?" into its own group.":" to the chosen device. All readings follow this radio.");
  $("editor").showModal();
};
$("editForm").onsubmit=e=>{
  e.preventDefault();
  save(editAction,editKey,editAction==="label"?$("label").value:$("destination").value);
};
$("cancel").onclick=()=>$("editor").close();
$("rows").onclick=e=>{
  const row=e.target.closest(".row");
  if (!row) return;
  $("detail").scrollTop=0;
  selected=row.dataset.id;
  focusKey="";
  draw();
};
$("pause").onclick=()=>{
  paused=!paused;
  $("pause").textContent=paused?"Resume":"Pause view";
  $("live").textContent=paused?"Paused":"Connecting";
  $("live").classList.toggle("off",paused);
  refresh();
};
function inspectInventoryRadio(id,source) {
  $("search").value=id;
  focusKey=id+"/"+source;
  draw();
}
function switchTab(cell) {
  $("atlas").hidden=true;
  $("inventoryView").hidden=false;
  $("mapTab").classList.remove("active");
  cellular=cell;
  $("devices").classList.toggle("active",!cell);
  $("cells").classList.toggle("active",cell);
  $("title").textContent=cell?"Cellular channels":"Signal inventory";
  $("entity").textContent=cell?"Channel":"Device";
  $("shared").parentElement.hidden=cellular;
  $("protocol").hidden=$("receiver").hidden=cell;
  $("shared").checked=false;
  $("protocol").value=$("receiver").value=$("search").value="";
  draw();
}
$("devices").onclick=()=>switchTab(false);
$("cells").onclick=()=>switchTab(true);
document.querySelector(".filters").oninput=()=>{
  focusKey="";
  draw();
};
refresh();
setInterval(()=>refresh(),3000);
