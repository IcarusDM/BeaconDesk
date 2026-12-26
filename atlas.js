"use strict";

// The survey is loaded on demand; normal inventory polling never requests imagery.
window.atlasView=(()=>{
  const geo=$("geo"), atlas=$("atlas"), images=$("tileLayer");
  const colors={fix:"#589bff",estimate:"#65f4aa",alert:"#ffb657",zone:"#d9acff"};
  const shortId=id=>id.slice(-8).toUpperCase();
  let model=null, radios=[], filtered=[], lookup=new Map(), picked="", loaded=0, pending=false;
  let scope="", lastRender="", center=[39,-97], zoom=4, fitted=false, drag=null, errors=0;
  const position=r=>r?.sample?.estimate || r?.sample?.heard || r?.rough;
  let areaIds=null,areaLabel="";
  const onScreen=new Map();
  const status=r=>r.sample?.estimate?"estimated":r.sample?"heard":r.rough?"rough":"none";
  const labels={estimated:"Estimated",heard:"Heard here",rough:"Coarse GPS",none:"No position"};
  const pixelsToMeters=()=>Math.max(1,Math.cos(center[0]*Math.PI/180)*40075016.7/(256*2**zoom)*1000)/1000;
  // A hand-placed point is good to about 8 screen pixels, and never better than 4 m.
  const clickAccuracy=lat=>Math.ceil(Math.max(4,8*40075016.7*Math.cos(lat*Math.PI/180)/(256*2**zoom)));
  const pixel=(lat,lon,z=zoom)=>{
    const scale=256*2**z;
    const rad=Math.max(-85,Math.min(85,lat))*Math.PI/180;
    return [(lon+180)/360*scale,(1-Math.asinh(Math.tan(rad))/Math.PI)/2*scale];
  };
  function location(x,y,z=zoom) {
    const scale=256*2**z;
    return [Math.max(-85,Math.min(85,Math.atan(Math.sinh(Math.PI*(1-2*y/scale)))*180/Math.PI)),
      ((x/scale*360)%360+360)%360-180];
  }
  function project(lat,lon) {
    const [x,y]=pixel(lat,lon),[cx,cy]=pixel(...center);
    const width=256*2**zoom;
    return [geo.clientWidth/2+x-cx-width*Math.round((x-cx)/width),geo.clientHeight/2+y-cy];
  }
  function frame(points,smallest=0) {
    if (!points.length) return;
    let level=19;
    for (;level>3;level--) {
      const coords=points.map(p=>pixel(p.lat,p.lon,level));
      const [x0]=coords[0];
      const size=256*2**level;
      const xs=coords.map(([x])=>x-size*Math.round((x-x0)/size));
      const ys=coords.map(p=>p[1]);
      const pad=smallest/Math.max(.05,40075016.7*Math.cos(points[0].lat*Math.PI/180)/size);
      if (Math.max(...xs)-Math.min(...xs)+pad*2>geo.clientWidth*.79 ||
          Math.max(...ys)-Math.min(...ys)+pad*2>geo.clientHeight*.67) continue;
      center=location((Math.max(...xs)+Math.min(...xs))/2,(Math.max(...ys)+Math.min(...ys))/2,level);
      break;
    }
    zoom=level;
  }
  function fit() {
    if (!model) return;
    const pts=model.route.map(([lat,lon])=>({lat,lon}));
    for (const {estimate} of Object.values(model.radios)) if (estimate) pts.push(estimate);
    if (model.receiver) pts.push(model.receiver);
    if (model.anchor) pts.push(model.anchor);
    if (pts.length) frame(pts,Math.max(65,model.receiver?.accuracy||0));
    else {center=[39,-97];zoom=4;}
    render();
  }
  function notice(){
    if(!model) return;
    const r=lookup.get(picked);
    let html="";
    if(placing) html="<strong>Click where the server PC is</strong>A click at this zoom is good to about ±"+clickAccuracy(center[0])+" m. Zoom in for a closer one. Press Esc to cancel.";
    else if(!model.receiver) html="<strong>Start a Pixel survey</strong>Record a GPS route in the receiver app to match radio readings to locations.";
    else if (r && status(r)==="rough") html="<strong>Pixel position · ±"+Math.ceil(r.rough.accuracy)+" m</strong>Heard from this area. The dashed ring shows receiver uncertainty.";
    else if (!model.usable) html="<strong>Phone GPS was too rough</strong>All "+model.fixes+" points the Pixel recorded were off by more than 35 m, so they cannot place a radio. Record a route outdoors.";
    else if (r && status(r)==="heard") html="<strong>Last heard here</strong>More viewing angles or clearer signal changes are needed for a transmitter estimate.";
    else if (r && status(r)==="none") html="<strong>Unplaced radio</strong>This radio has no matching Pixel survey readings.";
    if (errors && $("aerial").checked) html+="<p>Some aerial tiles are unavailable. Radio overlays are still active.</p>";
    $("geoNotice").innerHTML=html;
  }
  function tiles() {
    if (atlas.hidden) return;
    const top_=Math.max(2,Math.min(19,zoom));
    const visible=new Set();
    const wanted=[];
    // Close views keep the level 16 tiles underneath while sharper ones load.
    for (const level of top_>16?[16,top_]:[top_]) {
      const size=256*2**(zoom-level);
      const [x,y]=pixel(...center,level);
      const left=x/256-geo.clientWidth/(2*size),top=y/256-geo.clientHeight/(2*size);
      if (!$("aerial").checked) continue;
      for (let i=Math.floor(left);i<Math.ceil(left+geo.clientWidth/size);i++)
        for (let j=Math.floor(top);j<Math.ceil(top+geo.clientHeight/size);j++) {
          if (j<0||j>=2**level) continue;
          const wrap=(i%2**level+2**level)%2**level;
          const url="/api/imagery/"+level+"/"+wrap+"/"+j+($("cachedOnly").checked?"?cached=1":"");
          visible.add(url);
          wanted.push([url,Math.floor((i-left)*size),Math.floor((j-top)*size),size,level]);
        }
    }
    for (const img of [...images.children]) if(!visible.has(img.dataset.url)) img.remove();
    const old=new Map([...images.children].map(t=>[t.dataset.url,t]));
    const changed=()=>{ errors=images.querySelectorAll(".failed").length;notice(); };
    for(const [url,px,py,size,level] of wanted) {
      let img=old.get(url);
      if (!img) {
        img=new Image();
        img.alt="";
        img.dataset.url=url;
        img.onload=()=>{img.className="loaded";changed();};
        img.onerror=()=>{img.className="failed";changed();};
        img.src=url;
        images.append(img);
      }
      Object.assign(img.style,{left:px+"px",top:py+"px",width:size+1+"px",height:size+1+"px",zIndex:level});
    }
    changed();
    $("attribution").hidden=!$("aerial").checked;
  }
  function render() {
    if(atlas.hidden||!model)return;
    tiles();
    const meter=pixelsToMeters(), scale=10**Math.floor(Math.log10(meter*95));
    const width=[5,2,1].find(n=>n*scale/meter<125)*scale;
    $("mapScale").textContent=width>=1000?width/1000+" km":width+" m";
    $("mapScale").style.width=width/meter+"px";
    $("closer").disabled=zoom>=20;
    $("wider").disabled=zoom<=3;
    const svg=[], pins=[];
    const ring=(point,radius,tone,dashes="5 4")=>{
      const [x,y]=project(point.lat,point.lon);
      svg.push(`<circle cx="${x}" cy="${y}" r="${Math.max(3,radius/meter)}" fill="${tone}" fill-opacity=".19" stroke="${tone}" stroke-width="2" stroke-dasharray="${dashes}"/>`);
    };
    function marker(p,key,kind,name,label="",count="") {
      const [x,y]=project(p.lat,p.lon);
      if (x<-100||y<-80||x>geo.clientWidth+100||y>geo.clientHeight+80) return;
      pins.push(`<button data-marker="${esc(key)}" class="${kind} ${picked && picked===key?"active":""}" title="${esc(name)}" aria-label="${esc(name)}" data-x="${x}" data-y="${y}">${esc(count)}
          ${label?`<span class="nameplate">${esc(label)}</span>`:""}</button>`);
    }
    function path(pts,color,dash="",fill="none") {
      if(pts.length<2)return;
      const shape=fill==="none"?"polyline":"polygon";
      svg.push(`<${shape} points="${pts.map(p=>project(p[0],p[1]).join(",")).join(" ")}" fill="${fill}" fill-opacity=".18" stroke="${color}" stroke-width="2.5" stroke-linejoin="round" stroke-dasharray="${dash}"/>`);
    }
    if ($("travelPath").checked) {
      let segment=[];
      for(const p of model.route) {
        const prev=segment.at(-1);
        if(prev && (prev[3]!==p[3] || p[2]-prev[2]>30)) {path(segment,"#a6ddff");segment=[];}
        segment.push(p);
      }
      path(segment,"#a6ddff");
    }
    if($("surveyAreas").checked)for(const [i,z] of model.zones.entries()){
      if(picked&&!z.ids.includes(picked))continue;
      ring(z,Math.max(z.radius,30),colors.zone);
      marker(z,"zone:"+i,"place","Recurring receiver area · "+z.ids.length+" radios","","Z");
    }
    if ($("footprints").checked)for (const r of filtered) {
      if (r.sample?.usual) path(r.sample.usual.outline,"#b3f7ac","6 3","#6adc86");
    }
    const focus=lookup.get(picked);
    const fresh=new Set(filtered.map(r=>r.id));
    if ($("relations").checked) for (const link of model.links) {
      if ((!fresh.has(link.a)||!fresh.has(link.b)) && ![link.a,link.b].includes(picked)) continue;
      for(const segment of link.paths)path(segment,colors.zone,"6 3");
    }
    onScreen.clear();
    // Group coincident observations in screen space. Moving the map never merges IDs.
    const buckets=new Map();
    for (const r of filtered) {
      if (!r.sample || r.id===picked) continue;
      const p=position(r),[x,y]=project(p.lat,p.lon);
      const slot=Math.round(x/34)+":"+Math.round(y/34);
      if (!buckets.has(slot))buckets.set(slot,[]);
      buckets.get(slot).push(r);
    }
    for (const bucket of buckets.values()) {
      const first=bucket[0], p=position(first);
      const name=bucket.length>1?bucket.length+" radios here · view group":first.name;
      if(first.sample.estimate)ring(p,p.radius,colors.estimate);
      const markerId=bucket.length===1?first.id:"bucket:"+first.id;
      if(bucket.length>1)onScreen.set(markerId,bucket);
      marker(p,markerId,bucket.some(r=>r.sample.flags.length)?"review":first.sample.estimate?"estimate":"heard",
        name,"",bucket.length>1?bucket.length:first.sample.estimate?"◆":"◌");
    }
    if(model.anchor) {
      const a=model.anchor, label=a.accuracy?"Server · ±"+Math.ceil(a.accuracy)+" m":"Server";
      if(a.accuracy) ring(a,a.accuracy,"#8fa0c4");
      marker(a,"anchor","anchor","Server · this PC"+(a.auto?" · located by Windows":""),label,"PC");
    }
    if(model.receiver) {
      const fix=model.receiver;
      ring(fix,fix.accuracy,colors.fix);
      const nearby=filtered.filter(r=>status(r)==="rough" && r.rough.time<=fix.time+2 && r.rough.time>=fix.time-300);
      const area=!picked && nearby.length;
      const label=area?nearby.length+" heard · Pixel ±"+Math.ceil(fix.accuracy)+" m":"Pixel · ±"+Math.ceil(fix.accuracy)+" m";
      if (area) onScreen.set("recent",nearby);
      marker(fix,area?"recent":"receiver","fix","Pixel GPS fix · "+date(fix.time),picked?"":label);
    }
    if (focus && position(focus)) {
      const p=position(focus);
      const color=focus.sample?.flags.length?colors.alert:colors.estimate;
      if (focus.sample?.estimate) {
        if($("footprints").checked)path(p.outline,"#fff","4 4");
        ring(p,p.radius,color);
        if(focus.sample.change)ring(focus.sample.change.previous,focus.sample.change.previous.radius,colors.alert);
      } else ring(p,p.accuracy,colors.fix);
      if(focus.sample){
        for(const [lat,lon,,level] of focus.sample.path) {
          const [x,y]=project(lat,lon);
          svg.push(`<circle cx="${x}" cy="${y}" r="3" fill="${level>-65?"#a4f993":"#bbe5ff"}" stroke="#18304f"/>`);
        }
      }
      const pinned=!!focus.sample?.estimate;
      marker(p,focus.id,pinned?(focus.sample.flags.length?"review":"estimate"):"heard",focus.name,
          pinned?focus.name:"Pixel heard · "+focus.name,pinned?"◆":"◌");
    }
    $("overlay").innerHTML=svg.join("");
    $("hotspots").innerHTML=pins.join("");
    for (const pin of $("hotspots").children) {
      pin.style.left=pin.dataset.x+"px";
      pin.style.top=pin.dataset.y+"px";
    }
  }

  function zoomBy(steps,sx=geo.clientWidth/2,sy=geo.clientHeight/2) {
    const to=Math.min(20,Math.max(3,zoom+steps)), [x,y]=pixel(...center);
    const factor=1-2**(zoom-to);
    center=location(x+(sx-geo.clientWidth/2)*factor,y+(sy-geo.clientHeight/2)*factor);
    zoom=to;
    render();
  }
  function pan(dx,dy) {
    const [x,y]=pixel(...center);
    center=location(x+dx,y+dy);
    render();
  }
  let placing=false;
  function setPlacing(on) {
    placing=on;
    $("placePc").setAttribute("aria-pressed",String(on));
    if(!on)$("geoNotice").innerHTML="";
    notice();
  }
  async function savePc(body) {
    const response=await fetch("/api/anchor",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    if(response.ok)update(true);
    else $("surveyStats").textContent="Could not save the PC position";
  }
  $("placePc").onclick=()=>setPlacing(!placing);
  // Drops the placed point; the server falls back to the Windows location.
  $("autoPc").onclick=()=>{setPlacing(false);savePc({clear:true});};
  window.addEventListener("keydown",e=>{if(e.key==="Escape"&&placing)setPlacing(false);});
  geo.addEventListener("pointerdown",e=>{
    if(e.button!==0)return;
    if(placing) {
      const box=geo.getBoundingClientRect(),[x,y]=pixel(...center);
      const [lat,lon]=location(x+e.clientX-box.left-geo.clientWidth/2,y+e.clientY-box.top-geo.clientHeight/2);
      setPlacing(false);
      savePc({lat,lon,accuracy:clickAccuracy(lat)});
      return;
    }
    if(e.target.closest("button"))return;
    geo.setPointerCapture(e.pointerId);
    drag=[e.pointerId,e.clientX,e.clientY];
  });
  geo.addEventListener("pointermove",e=>{
    if(!drag||drag[0]!==e.pointerId)return;
    pan(drag[1]-e.clientX,drag[2]-e.clientY);
    drag=[e.pointerId,e.clientX,e.clientY];
  });
  geo.onlostpointercapture=()=>{drag=null;};
  geo.addEventListener("wheel",e=>{
    e.preventDefault();
    const box=geo.getBoundingClientRect();
    zoomBy(e.deltaY<0?1:-1,e.clientX-box.left,e.clientY-box.top);
  },{passive:false});
  geo.onkeydown=e=>{
    const delta={ArrowLeft:[-90,0],ArrowRight:[90,0],ArrowUp:[0,-90],ArrowDown:[0,90]}[e.key];
    if(delta) {pan(...delta);e.preventDefault();}
    else if (["-","+","="].includes(e.key))zoomBy(e.key==="-"?-1:1);
  };
  $("closer").onclick=()=>zoomBy(1);
  $("wider").onclick=()=>zoomBy(-1);
  $("homeView").onclick=()=>{picked="";draw();fit();};
  $("mapOptions").onclick=()=>{
    $("layerMenu").hidden=!$("layerMenu").hidden;
    $("mapOptions").setAttribute("aria-expanded",String(!$("layerMenu").hidden));
  };
  $("layerMenu").onchange=render;
  $("geo").addEventListener("pointerdown",()=>{$("layerMenu").hidden=true;$("mapOptions").setAttribute("aria-expanded","false");});
  new ResizeObserver(()=>{if(!atlas.hidden)render();}).observe(geo);

  function details(r) {
    if(!r)return "";
    const sample=r.sample, fit=sample?.estimate;
    const p=position(r);
    const output=['<button class="closeRadio" data-close aria-label="Close signal details">×</button>',
      '<span class="eyebrow">'+esc(r.member.protocol)+' · '+esc(shortId(r.id))+'</span>',
      '<h2>'+esc(r.name)+'</h2>'];
    if (r.group.members.length>1) output.push("<p>Manually linked group · Showing this radio only</p>");
    if (fit) {
      output.push(`<b>${esc(fit.confidence)} confidence · ≈ ${Math.round(fit.radius)} m radius</b>
        <p>Stationary estimate from ${fit.count} separated receiver positions${fit.pc?" and your PC":""}. The ring shows model uncertainty.</p>`);
    } else if (sample) {
      output.push("<b>Receiver sighting only</b><p>Need a wider survey around this radio or a clearer signal pattern.</p>");
    } else if (r.rough) {
      output.push(`<b>Coarse Pixel fix · ±${Math.ceil(p.accuracy)} m</b><p>${p.count} timed readings. Excluded from location estimates and movement scores.</p>`);
    } else {
      output.push("<b>Waiting for survey coverage</b><p>"+(r.member.protocol==="LAN"?"The gateway has no surveyed radio position.":r.pixel?"Record an accurate GPS survey while the Pixel hears this radio.":"Only the PC heard this radio. A fixed receiver alone cannot resolve a position.")+"</p>");
    }
    if (sample) output.push(`<p>${sample.samples} matched readings · ${sample.visits} survey${sample.visits===1?"":"s"}</p>`);
    if (p) output.push(`<p>Pixel · ${esc(date((sample?.heard||p).time))} · ${units((sample?.heard||p).signal)}</p>`);
    if (sample?.usual) output.push(`<p>Usual area from ${sample.usual.visits} independent fits. ${sample.usual.excluded} outlying fits excluded.</p>`);
    for(const reason of sample?.flags||[])output.push('<div class="why">'+esc(reason)+'</div>');
    if (sample?.peers.length)output.push("<p>Shared movement describes where the receiver heard both signals. Scores are evidence weights, not probabilities.</p>");
    for (const peer of (sample?.peers||[]).slice(0,12)) {
      const other=lookup.get(peer.id);
      if(!other)continue;
      output.push(`<div class="why"><b>Shared movement · ${peer.score}/100</b><p>${peer.reasons.map(esc).join(" · ")}</p>
        <button data-radio="${esc(peer.id)}">${esc(other.name)} ↗</button></div>`);
    }
    output.push('<div class="actions"><button data-inventory>Open readings</button>'+
      (fit?'<button data-focus>Fit estimate</button>':"")+'</div>');
    return output.join("");
  }

  function draw(){
    if (!model || !data || atlas.hidden)return;
    radios=[];
    for(const g of data.groups)for(const m of g.members){
      if (m.protocol==="Cell")continue;
      const sample=model.radios[m.id],rough=model.coarse[m.id];
      const hints=m.sources.flatMap(s=>Object.values(s.details)).filter(Boolean);
      const name=g.label||(m.sources.some(s=>s.details.server)?"Server (this PC)":"")||m.name||[m.kind||m.protocol,shortId(m.id)].join(" · ");
      radios.push({name,id:m.id,quick:[name,m.id,m.protocol,...hints].join(" ").toLowerCase(),
                   pixel:m.sources.some(s=>s.source.startsWith("Pixel")),group:g,member:m,sample,rough});
    }
    lookup=new Map(radios.map(r=>[r.id,r]));
    const ranking=r=>r.sample?.flags.length?0:r.sample?.estimate?1:r.sample?2:r.rough?3:4;
    const q=$("mapSearch").value.trim().toLowerCase(),flt=$("mapFilter").value;
    filtered=radios.filter(r=>(!areaIds || areaIds.has(r.id)) && (!q || r.quick.includes(q)) &&
      (!flt || status(r)===flt || flt==="linked"&&r.sample?.peers.length || flt==="review"&&r.sample?.flags.length));
    filtered.sort((a,b)=>ranking(a)-ranking(b) || (b.sample?.samples||b.rough?.count||0)-(a.sample?.samples||a.rough?.count||0) || a.id.localeCompare(b.id));
    $("mapCount").textContent=filtered.length.toLocaleString()+" radios · "+filtered.filter(r=>r.sample?.estimate).length+" estimated";
    const areas=$("areas");
    const choices=[];
    for(const [i,set] of model.companions.entries()){
      choices.push(`<button data-area="set:${i}">Travel group ${i+1} · ${set.ids.length} radios</button>`);
    }
    for(const [i,z] of model.zones.entries()){
      choices.push(`<button data-area="zone:${i}">Place ${i+1} · ${z.ids.length} radios</button>`);
    }
    areas.hidden=!choices.length && !areaIds;
    areas.innerHTML=areaIds?`<button data-area="clear">× ${esc(areaLabel)} · Show all</button>`:
      choices.length?'<b>Suggested groups</b>'+choices.join(""):"";
    const before=$("radioList").scrollTop;
    const list=filtered.map(r=>{
      const state=status(r);
      const text=r.sample?.flags.length?"Review":labels[state];
      const num=r.sample?.samples||r.rough?.count;
      return `<button data-radio="${esc(r.id)}" class="${picked===r.id?"picked":""}" aria-pressed="${picked===r.id}">
        <span><b>${esc(r.name)}</b><small>${esc(r.member.protocol)} · ${esc(shortId(r.id))}${num?" · "+num+" readings":""}</small></span>
        <em class="${r.sample?.flags.length?"review":state}">${text}</em></button>`;
    }).join("");
    $("radioList").innerHTML=list||'<p class="empty">No matching radios in this view.</p>';
    $("radioList").scrollTop=before;
    const inspector=$("inspector");
    const scroll=inspector.scrollTop;
    inspector.innerHTML=details(lookup.get(picked));
    inspector.scrollTop=scroll;
    const stepped=Object.keys(model.radios).length;
    const rough=radios.filter(r=>status(r)==="rough").length;
    $("surveyStats").textContent=model.fixes+" GPS fixes · "+model.usable+" usable · "+stepped+" surveyed · "+rough+" coarse";
    const pc=!model.anchor?"Use Set server location to add this PC as a fixed receiver."
      :model.anchor.accuracy>35?(model.anchor.auto
        ?"Windows only knows where the server is to ±"+Math.ceil(model.anchor.accuracy)+" m. Click Set server location to pin it and use it in estimates."
        :"The server location you set is only good to ±"+Math.ceil(model.anchor.accuracy)+" m, so estimates leave it out. Zoom in and set it again.")
      :model.compared>=3?"PC and Pixel antennas compared on "+model.compared+" radios."
      :"To calibrate the PC, record a route and hold the Pixel next to it for a minute.";
    $("autoPc").hidden=!model.anchor||!!model.anchor.auto;
    $("surveyNotes").innerHTML=`<p>${pc}</p><p><b>${model.links.length} movement links · ${model.zones.length} recurring places · ${radios.filter(r=>r.sample?.flags.length).length} flagged radios.</b> ${model.latest?"Last survey fix "+esc(date(model.latest))+".":""} ${model.limited?"Only the newest survey records are included. Narrow the time range.":""}</p>
      <p>Blue circles show receiver accuracy. Outlined estimates assume a stationary radio. Green areas combine repeated survey estimates. Purple markings show recurring visits and possible travel links.</p>`;
    render();
  }
  function choose(key){
    if (key==="recent") {
      const near=onScreen.get(key);
      if(!near)return;
      $("mapFilter").value="rough";
      $("mapSearch").value=picked="";
      areaIds=new Set(near.map(r=>r.id));
      areaLabel="Pixel survey area";
      $("radioList").scrollTop=0;
      draw();
      return;
    }
    if(onScreen.has(key)){
      const members=onScreen.get(key);
      picked=$("mapSearch").value=$("mapFilter").value="";
      areaIds=new Set(members.map(r=>r.id));
      areaLabel=members.length+" nearby radios";
      const points=members.map(position);
      frame(points,25);
      $("radioList").scrollTop=0;
      draw();
      return;
    }
    if(key.startsWith("zone:"))return groupView(key);

    if (key==="anchor") {frame([model.anchor],45);render();return;}
    if (key==="receiver") {
      picked="";
      $("mapFilter").value="";
      fit();draw();return;
    }
    if (key && !lookup.has(key))return;
    if (key && !filtered.some(item=>item.id===key)) {
      areaIds=null;
      $("mapSearch").value=$("mapFilter").value="";
    }
    picked=key;
    $("inspector").scrollTop=0;
    const r=lookup.get(key);
    const p=position(r);
    if(p)frame([p],Math.max(p.radius||p.accuracy||40,45));
    draw();
    const btn=[...$("radioList").children].find(b=>b.dataset.radio===key);
    if (btn) $("radioList").scrollTop=btn.offsetTop-$("radioList").firstElementChild.offsetTop;
  }
  function toDevice(key) {
    const r=lookup.get(key);
    if (!r)return;
    $("period").value="0";
    $("strength").value="";
    selected=r.group.id;
    switchTab(false);
    inspectInventoryRadio(r.id,r.member.sources[0].source);
    $("rows").scrollTop=0;
  }
  $("inspector").onclick=e=>{
    const btn=e.target.closest("button");
    if (!btn)return;
    if(btn.hasAttribute("data-close"))return choose("");
    if(btn.hasAttribute("data-inventory"))return toDevice(picked);
    if(btn.hasAttribute("data-focus"))return choose(picked);
    if(btn.dataset.radio)choose(btn.dataset.radio);
  };
  $("radioList").onclick=e=>{
    const b=e.target.closest("[data-radio]");
    if(b)choose(b.dataset.radio);
  };
  $("hotspots").onclick=e=>{
    const b=e.target.closest("[data-marker]");
    if(b)choose(b.dataset.marker);
  };
  function groupView(key) {
    if(key==="clear"){filter();fit();return;}
    const [kind,index]=key.split(":");
    const zone=kind==="zone";
    const entry=(zone?model.zones:model.companions)[Number(index)];
    if(!entry)return;
    $("mapFilter").value=$("mapSearch").value=picked="";
    areaIds=new Set(entry.ids);
    areaLabel=(zone?"Recurring place ":"Travel group ")+(Number(index)+1);
    if(zone) frame([entry],Math.max(70,entry.radius));
    else {
      const points=entry.ids.flatMap(id=>model.radios[id]?.path||[]).map(([lat,lon])=>({lat,lon}));
      if(points.length)frame(points,50);
    }
    $("radioList").scrollTop=0;
    draw();
  }
  $("areas").onclick=e=>{
    const btn=e.target.closest("[data-area]");
    if(btn)groupView(btn.dataset.area);
  };
  function filter(){
    areaIds=null;
    picked="";
    $("radioList").scrollTop=0;
    draw();
  }
  $("mapSearch").oninput=filter;
  $("mapFilter").onchange=filter;
  $("surveyHelp").onclick=()=>$("surveyGuide").showModal();
  $("guideDone").onclick=()=>$("surveyGuide").close();
  async function update(force=false) {
    if (pending || atlas.hidden || !data)return;
    const days=$("surveyDays").value;
    if(force || !model || days!==scope || Date.now()-loaded>11500) {
      pending=true;
      try {
        const latest=await get("/api/atlas?days="+days);
        if(days!==$("surveyDays").value)return;
        if(scope && scope!==days) {picked="";areaIds=null;}
        model=latest;
        scope=days;
        loaded=Date.now();
        if(!fitted && model.receiver){fit();fitted=true;}
      } catch {
        $("surveyStats").textContent="Survey unavailable · retrying";
        return;
      } finally {
        pending=false;
        if(days!==$("surveyDays").value)update(true);
      }
    }
    if (atlas.hidden || !model) return;
    const version=JSON.stringify([loaded,data.groups.length,data.groups.map(g=>g.label)]);
    if (version!==lastRender || force) {draw();lastRender=version;}
    if (picked && !lookup.has(picked))choose("");
  }
  async function open(id="") {
    $("inventoryView").hidden=true;
    atlas.hidden=false;
    $("devices").classList.remove("active");
    $("cells").classList.remove("active");
    $("mapTab").classList.add("active");
    $("mapFilter").value=$("mapSearch").value="";
    areaIds=null;
    picked=id;
    if(!data)await refresh(true);
    await update(true);
    if(!model || atlas.hidden)return;
    if(id)choose(id);
    else fit();
  }
  $("mapTab").onclick=()=>open();
  $("surveyDays").onchange=()=>{fitted=false;update(true);};
  $("surveyGuide").addEventListener("click",e=>{if(e.target===e.currentTarget)e.currentTarget.close();});
  window.addEventListener("resize",render);
  if(window.location.hash==="#map")open();
  return {open,update};
})();
