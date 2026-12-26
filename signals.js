// Radio data is delivered by the existing authenticated dashboard poll.
let radioList=[], radioEpoch=0

function waveBand(f){
  return f<3000?'2.4 GHz':f<5925?'5 GHz':'6 GHz'
}
function spark(s,color){
  if(!s||s.length<2)return ''
  const start=s[0][0], span=Math.max(1,s.at(-1)[0]-start)
  const points=s.map(([t,v])=>(2+96*(t-start)/span).toFixed(1)+','+Math.min(28,Math.max(2,(-v-30)/2.5)).toFixed(1)).join(' ')
  return `<svg viewBox="0 0 100 30" class="rfspark"><polyline points="${points}" fill="none" stroke="${color}" stroke-width="2"/></svg>`
}

function showRadios(){
  if(!data?.radios)return
  const r=data.radios
  radioEpoch=data.wall
  const age=t=>t?duration(Math.max(0,data.wall-t))+' ago':'waiting'
  const newest=rows=>Math.max(0,...rows.map(x=>x.stamp))
  const all=new Map()
  for(const side of ['pc','phone']){
    for(const ap of r[side]){
      const id=ap.ref+'@'+ap.mhz
      const row=all.get(id)||{ref:ap.ref,mhz:ap.mhz,channel:ap.channel}
      row[side]=ap
      all.set(id,row)
    }
  }
  radioList=[...all.values()].sort((x,y)=>Math.max(y.pc?.dbm??-150,y.phone?.dbm??-150)-Math.max(x.pc?.dbm??-150,x.phone?.dbm??-150))
  const common=radioList.filter(x=>x.pc&&x.phone)
  el('scanAge').textContent=r.status+' · Read '+age(r.last)
  el('radioTotals').innerHTML=[[r.pc.length,'PC radios'],[r.phone.length,'Pixel radios'],[common.length,'Shared radios'],[r.cells.length,'Cell readings']].map(([n,label])=>`<div><small>${label}</small><b>${n}</b></div>`).join('')
  el('scanDetail').textContent='PC latest '+age(newest(r.pc))+' · Pixel latest '+age(newest(r.phone))+' · '+r.motion+' · '+Number(r.total).toLocaleString()+' logged readings'
  const chart={}
  for(const ap of radioList){
    const ch=chart[ap.mhz]??={pc:0,phone:0}
    if(ap.pc)ch.pc++
    if(ap.phone)ch.phone++
  }
  const maximum=Math.max(1,...Object.values(chart).flatMap(c=>[c.pc,c.phone]))
  el('bandGraph').innerHTML=Object.entries(chart).map(([f,v])=>{
    const overlap=f>=2400&&f<=2483.5||f>=5170&&f<=5250||f>=5725&&f<=5850
    return `<div class="freqBar ${overlap?'shared':''}" title="${f} MHz · PC ${v.pc} / Pixel ${v.phone}">
      <span style="height:${v.pc*88/maximum}px"></span><span style="height:${v.phone*88/maximum}px"></span><small>${f}</small></div>`
  }).join('')||'<p>Waiting for fresh Wi-Fi results</p>'
  el('cellNote').textContent=r.cellStatus+' · '+age(newest(r.cells))
  el('cellRows').innerHTML=r.cells.map(c=>`<article><b>${esc(c.mode)} ${c.band?' · '+(c.mode==='NR'?'n':'B')+c.band:''}</b>
    <span>${c.serving?'Serving':'Neighbor'} · Channel ${c.channel>0?c.channel:'unavailable'}</span><b>${c.dbm} dBm</b><small>${age(c.stamp)}</small></article>`).join('')||'<p>Waiting for the modem to share a recent measurement.</p>'
  const f=r.air
  el('flightPlot').innerHTML=f?`<p class="gold">${esc(f.source)} · ${age(f.stamp)} ${f.mhz?'· '+f.mhz+' MHz':''}</p>
    <h2>${f.lat.toFixed(6)}, ${f.lon.toFixed(6)}</h2>
    <p>${f.speed!=null?f.speed+' mph':'No speed'} · ${f.heading==null?'Heading unavailable':f.heading+'° true'}
    ${f.heading!=null&&f.speed>=3&&data.wall-f.stamp<10?'<b class="course" style="transform:rotate('+f.heading+'deg)">↑</b>':''}</p>
    <a target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/search/?api=1&amp;query=${f.lat},${f.lon}">Open reported position on map ↗</a>`:'<p>No aircraft location message in the last 45 seconds. Listening for public Remote ID.</p>'
  filterRadios()
}

function filterRadios(){
  const q=el('radioSearch').value.trim().toLowerCase()
  const mode=el('rfSelect').selectedIndex
  const band=el('rfBand').value
  const subset=radioList.filter(row=>{
    const find=[row.ref,row.mhz,row.pc?.label,'ch '+row.channel].join(' ').toLowerCase()
    return find.includes(q) && [true,!!row.pc,!!row.phone,!!row.pc&&!!row.phone][mode] && (!el('rfBand').selectedIndex||waveBand(row.mhz)===band)
  })
  const signal=(ap,color)=>{
    if(!ap)return '<div><small>—</small></div>'
    const age=Math.max(0,radioEpoch-ap.stamp)
    return `<div class="${age>45?'faded':''}"><b>${ap.dbm} dBm</b><small>${duration(age)} ago</small>${spark(ap.series,color)}</div>`
  }
  el('rfRows').innerHTML='<div class="rfEntry rfHead"><span>Network / ref</span><span>Radio</span><span>PC</span><span>Pixel</span></div>'+subset.map(r=>
    `<div class="rfEntry"><div><b>${esc(r.pc?.label||'Unlabeled radio')}</b><small>${esc(r.ref)}</small></div><div>${r.mhz} MHz<small>${waveBand(r.mhz)} · Ch ${r.channel||'?'}</small></div>${signal(r.pc,'#61e1c8')}${signal(r.phone,'#8abaff')}</div>`).join('')
  el('rfCount').textContent=subset.length+' of '+radioList.length+' access point / frequency pairs'
}

function anchorView(p){
  const pos=p.position
  const motion=data.radios.motion
  el('anchorMotion').textContent='Pixel · '+motion
  el('anchorLock').textContent=pos.fixed?'Release Pixel':'Confirm stationary Pixel'
  el('anchorLock').disabled=!p.target||!p.connected||motion!=='Still'||!!p.remaining
  el('bearingHint').textContent=pos.state+' · Geometry quality '+pos.quality
}
function pathLayer(pos,left,scale){
  if(!pos?.points.length)return ''
  // Break at the same gaps as saved placement playback.
  const runs=[]
  pos.points.forEach((point,i)=>{
    const elapsed=i?point[0]-pos.points[i-1][0]:0
    if(!(elapsed>0&&elapsed<=6))runs.push([])
    runs.at(-1).push(point)
  })
  return [-1,1].map(side=>runs.map(run=>{
    const coords=run.map(([,x,y])=>[left+x*scale,120+side*y*scale])
    if(coords.length===1)return '<circle fill="#ffb96c" opacity=".66" r="1.5" cx="'+coords[0][0]+'" cy="'+coords[0][1]+'"/>'
    return '<polyline stroke="#ffb96c" stroke-width="2" fill="none" opacity=".66" points="'+coords.map(p=>p.join(',')).join(' ')+'"/>'
  }).join('')).join('')
}

function radioSetup(){
  el('radioSearch').oninput=filterRadios
  el('rfBand').onchange=el('rfSelect').onchange=filterRadios
  el('anchorLock').onclick=()=>command({fixPixel:!data.pixel.position.fixed})
  el('exportRadio').onclick=async()=>{
    try{
      const rows=await request({radioHistory:true})
      const csv=['Source,Radio reference,Observed UTC,MHz,dBm',...rows.map(([src,id,t,f,r])=>[src,id,new Date(t*1000).toISOString(),f,r].join(','))].join('\r\n')
      const file=document.createElement('a')
      file.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}))
      file.download='BeaconDesk-radio.csv'
      file.click()
      setTimeout(()=>URL.revokeObjectURL(file.href),3000)
    }catch(e){el('rfCount').textContent='Could not load radio log'}
  }
}

// Radar: estimated areas on an optional aerial map. A signal without a position never gets a point or an angle.
const RADAR_KINDS=[['wifi','Wi-Fi networks & radios','#61e1c8'],['ble','Bluetooth','#86baff'],['lan','LAN devices','#c9a8ff'],
  ['remoteid','Remote ID','#ff8f8f'],['cell','Cellular','#ffdb6e'],['other','Other sources','#c3d0dc']]
// Ring radius is a share of the canvas, so it never changes with the map scale.
const RADAR_BANDS=[['Strong signal',-55,.17],['Medium signal',-70,.29],['Weak signal',-Infinity,.41]]
const RADAR_PAGE=50, RADAR_LABELS=40, METRES_AROUND=40075016.686
function radarView(tab){
  if(!radarView.instance)radarView.instance=radarScreen()
  radarView.instance.show(tab==='radar')
}
function radarScreen(){
  const canvas=el('sweepCanvas'), stored='beacondesk.radarImagery'
  let active=false, busy=false, timer, frame, revision=0, skip=0
  // The newest home choice wins over slower location answers and server replies.
  let choice=0, saving=0
  let home=null, items=[], generated=0, loaded=false, selected='', view=null
  let imagery=false, adjusting=false, liveOnly=true, owner=0, query=''
  const hidden=new Set(), pages={placed:0,unplaced:0}
  try{imagery=localStorage.getItem(stored)==='1'}catch{}
  const layer=tileLayer(draw)

  // Broadcast names are chosen by strangers: drop control and direction overrides, then escape in HTML.
  const clean=(value,size=60)=>String(value??'').replace(/[\p{C}\p{Zl}\p{Zp}]/gu,'').slice(0,size)
  const number=v=>typeof v==='number'&&Number.isFinite(v)
  const place=p=>!!p&&number(p.lat)&&number(p.lon)&&Math.abs(p.lat)<=85&&Math.abs(p.lon)<=180
  const world=(lat,lon)=>[(lon+180)/360,(1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)/2]
  const earth=(x,y)=>({lat:Math.atan(Math.sinh(Math.PI*(1-2*y)))*180/Math.PI,lon:x*360-180})
  const kindOf=raw=>{
    const k=String(raw??'').toLowerCase()
    if(k==='cellular')return 'cell'
    return RADAR_KINDS.some(([id])=>id===k)?k:'other'
  }
  const kindRow=id=>RADAR_KINDS.find(row=>row[0]===id)
  const bandOf=rssi=>RADAR_BANDS.findIndex(([,floor])=>rssi>=floor)
  const metres=m=>m<1000?Math.round(m)+' m':(m/1000).toFixed(1)+' km'
  const seen=t=>number(t)?clock(t)+(generated-t>0?' · '+Math.round(generated-t)+' s ago':''):'Unknown'
  const mine=row=>typeof row.own==='boolean'?row.own:!!(typeof data!=='undefined'&&data?.known?.[row.id])

  function normal(row,placed){
    const located=placed&&place(row)&&number(row.radiusM)&&row.radiusM>0
    return {key:clean(row.kind,40)+'/'+clean(row.id,120),id:String(row.id),kind:kindOf(row.kind),rawKind:clean(row.kind,30),
      label:clean(row.label)||'Unnamed',placed:located,lat:row.lat,lon:row.lon,radius:located?Math.max(10,row.radiusM):null,samples:row.samples,
      rssi:number(row.rssi)?row.rssi:null,lastSeen:row.lastSeen,own:mine(row),
      live:typeof row.live==='boolean'?row.live:!number(row.lastSeen)||generated-row.lastSeen<=120,
      reason:clean(row.reason||(placed&&!located?'No usable position':''),160)}
  }
  function shown(){
    return items.filter(row=>!hidden.has(row.kind)&&(!liveOnly||row.live)&&(!owner||row.own===(owner===1))&&
      (!query||(row.label+' '+row.rawKind+' '+row.key).toLowerCase().includes(query)))
  }

  function accept(reply){
    generated=number(reply.generated)?reply.generated:Date.now()/1000
    const before=home
    home=place(reply.home)?{lat:reply.home.lat,lon:reply.home.lon}:null
    if(!!before!==!!home)view=null
    items=[...reply.areas.filter(Boolean).map(r=>normal(r,true)),...reply.unplaced.filter(Boolean).map(r=>normal(r,false))]
    loaded=true
  }
  async function refresh(){
    if(!active||busy)return
    busy=true
    const sent=revision
    try{
      const reply=await request({radar:true})
      // Home changed while this poll was out: its answer is stale.
      if(sent!==revision)return
      if(!Array.isArray(reply?.areas)||!Array.isArray(reply?.unplaced)){
        skip=7
        el('sweepStatus').textContent='Radar data is not available from this server yet. It may need a restart.'
        return
      }
      accept(reply)
      update()
      el('sweepStatus').textContent='Updated '+clock(generated)
    }catch(error){
      el('sweepStatus').textContent='Radar update failed · retrying'+(loaded?' · showing data from '+clock(generated):'')
    }finally{busy=false}
  }

  function fit(){
    const points=[]
    if(home)points.push([...world(home.lat,home.lon),0])
    for(const row of shown())if(row.placed){
      points.push([...world(row.lat,row.lon),row.radius/(METRES_AROUND*Math.cos(row.lat*Math.PI/180))])
    }
    const w=canvas.clientWidth,h=canvas.clientHeight
    if(!points.length||!w||!h)return
    let left=1,top=1,right=0,bottom=0
    for(const [x,y,r] of points){
      left=Math.min(left,x-r);right=Math.max(right,x+r);top=Math.min(top,y-r);bottom=Math.max(bottom,y+r)
    }
    const least=250/(METRES_AROUND*Math.cos(earth(0,(top+bottom)/2).lat*Math.PI/180))
    view={cx:(left+right)/2,cy:(top+bottom)/2,
      scale:limit(Math.min((w-80)/Math.max(right-left,least),(h-80)/Math.max(bottom-top,least)))}
  }
  const limit=scale=>Math.max(1024,Math.min(256*2**19,scale))
  function zoom(factor,px=canvas.clientWidth/2,py=canvas.clientHeight/2){
    if(!view)return
    const dx=px-canvas.clientWidth/2, dy=py-canvas.clientHeight/2, next=limit(view.scale*factor)
    view={cx:view.cx+dx/view.scale-dx/next,cy:view.cy+dy/view.scale-dy/next,scale:next}
    draw()
  }
  function screen(lat,lon){
    const [x,y]=world(lat,lon)
    return [canvas.clientWidth/2+(x-view.cx)*view.scale,canvas.clientHeight/2+(y-view.cy)*view.scale]
  }
  // To scale, but never so small that an estimate reads as a pinpoint.
  const radiusOn=row=>Math.max(10,row.radius*view.scale/(METRES_AROUND*Math.cos(row.lat*Math.PI/180)))

  function draw(){
    cancelAnimationFrame(frame)
    if(active)frame=requestAnimationFrame(paint)
  }
  function paint(){
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1
    if(!w||!h)return
    canvas.width=Math.round(w*dpr)
    canvas.height=Math.round(h*dpr)
    const c=canvas.getContext('2d')
    c.scale(dpr,dpr)
    c.strokeStyle='#193040';c.lineWidth=1
    for(let i=0;i<w;i+=40)c.strokeRect(i,0,40,h)
    for(let i=0;i<h;i+=40)c.strokeRect(0,i,w,40)
    if(!view)fit()
    el('sweepAdjust').disabled=!imagery||!view
    for(const id of ['sweepZoomIn','sweepZoomOut'])el(id).disabled=!view
    const caption=(words,x,y,color='#eef7fb')=>{
      c.font='12px system-ui';c.textAlign='center';c.lineWidth=3;c.setLineDash([])
      c.strokeStyle='#07131f';c.strokeText(words,x,y);c.fillStyle=color;c.fillText(words,x,y)
    }
    if(!view){
      caption(loaded?'Set a home location to start the map':'Waiting for radar data',w/2,h/2)
      return
    }
    if(imagery){
      const missing=layer.paint(c,w,h,view.scale,w/2-view.cx*view.scale,h/2-view.cy*view.scale)
      el('sweepCredit').textContent='Imagery: USGS The National Map. Loading it shares visible tile coordinates with The National Map and saves images on this PC.'+
        (missing?' Some areas have limited coverage.':'')
    }
    const rows=shown()
    const circles=rows.filter(r=>r.placed).map(row=>({row,at:screen(row.lat,row.lon),r:radiusOn(row)}))
      .filter(({at:[x,y],r})=>x+r>0&&y+r>0&&x-r<w&&y-r<h).sort((a,b)=>b.r-a.r)
    for(const {row,at:[x,y],r} of circles){
      const color=kindRow(row.kind)[2], chosen=row.key===selected
      c.beginPath();c.arc(x,y,r,0,Math.PI*2)
      // Fills stack into an opaque blob when there are many areas.
      if(chosen||circles.length<=40){c.fillStyle=color+(chosen?'38':'18');c.fill()}
      c.setLineDash([6,4]);c.lineWidth=chosen?4:1.5;c.globalAlpha=row.live?1:.45
      c.strokeStyle=color;c.stroke();c.globalAlpha=1
    }
    const [hx,hy]=home?screen(home.lat,home.lon):[0,0]
    const loose=rows.filter(r=>!r.placed&&r.rssi!=null)
    const ringed=home&&loose.length
    const boxes=ringed?RADAR_BANDS.map(([,,share])=>[hx,{half:110,y:hy-Math.min(w,h)*share+4}]):[]
    const reserved=boxes.length
    for(const {row,at:[x,y],r} of [...circles].sort((a,b)=>(b.row.key===selected)-(a.row.key===selected))){
      if(boxes.length-reserved>=RADAR_LABELS)break
      const words=row.label.slice(0,24)+' · est. ±'+metres(row.radius), half=words.length*3.2, at=Math.max(14,y-r-5)
      if(row.key!==selected&&boxes.some(([a,b])=>Math.abs(a-x)<half+b.half&&Math.abs(b.y-at)<14))continue
      boxes.push([x,{half,y:at}])
      caption(words,x,at)
    }
    if(!home)return
    if(ringed){
      const chosen=loose.find(r=>r.key===selected)
      RADAR_BANDS.forEach(([name,,share],band)=>{
        const size=Math.min(w,h)*share, count=loose.filter(r=>bandOf(r.rssi)===band).length
        const lit=!!chosen&&bandOf(chosen.rssi)===band
        c.setLineDash([2,6]);c.lineWidth=lit?6:2;c.strokeStyle=lit?kindRow(chosen.kind)[2]:'#dce8f1aa'
        c.beginPath();c.arc(hx,hy,size,0,Math.PI*2);c.stroke()
        caption(name+' ('+count+') · not to scale',hx,hy-size+4,'#dce8f1')
      })
    }
    c.setLineDash([]);c.fillStyle='#ffbd75';c.strokeStyle='#07131f';c.lineWidth=2
    c.fillRect(hx-5,hy-5,10,10);c.strokeRect(hx-5,hy-5,10,10)
    caption('Home',hx,hy+20,'#ffbd75')
  }

  function html(id,value){
    const node=el(id)
    if(node.innerHTML===value)return
    // Rebuilding a list must not throw keyboard focus back to the top of the page.
    const mark=button=>button?.dataset?.radarKey??button?.dataset?.radarKind??button?.dataset?.radarPage
    const held=node.contains?.(document.activeElement)?mark(document.activeElement):null
    node.innerHTML=value
    if(held!=null)for(const button of node.querySelectorAll('button'))if(mark(button)===held)button.focus()
  }
  function list(name,id,rows){
    const order=row=>RADAR_KINDS.indexOf(kindRow(row.kind))
    rows.sort((a,b)=>order(a)-order(b)||b.live-a.live||a.label.localeCompare(b.label)||a.key.localeCompare(b.key))
    pages[name]=Math.max(0,Math.min(pages[name],Math.ceil(rows.length/RADAR_PAGE)-1))
    const first=pages[name]*RADAR_PAGE
    let group=''
    html(id,rows.slice(first,first+RADAR_PAGE).map(row=>{
      const [kind,title,color]=kindRow(row.kind)
      const head=group===kind?'':'<h3>'+esc(title)+' · '+rows.filter(r=>r.kind===kind).length+'</h3>'
      group=kind
      const detail=row.placed?'Estimated area ±'+metres(row.radius):row.rssi!=null?row.rssi+' dBm · '+RADAR_BANDS[bandOf(row.rssi)][0]:'No signal reading'
      return head+'<button type="button" class="sweepRow'+(row.key===selected?' active':'')+'" data-radar-key="'+esc(row.key)+'" aria-pressed="'+(row.key===selected)+'">'+
        '<span class="swatch" style="background:'+color+'"></span><span>'+esc(row.label)+'</span><small>'+esc(detail)+(row.live?'':' · Not live')+(row.own?' · Mine':'')+'</small></button>'
    }).join('')||'<p>'+(loaded?'Nothing matches.':'Waiting for radar data.')+'</p>')
    html(id+'Pager',rows.length>RADAR_PAGE?
      '<button type="button" data-radar-page="'+name+':-1"'+(first?'':' disabled')+'>Previous</button><small>'+(first+1)+'–'+Math.min(rows.length,first+RADAR_PAGE)+' of '+rows.length+'</small>'+
      '<button type="button" data-radar-page="'+name+':1"'+(first+RADAR_PAGE<rows.length?'':' disabled')+'>Next</button>':'')
  }
  function details(row){
    if(!row)return '<p>Select an area or a list entry.</p>'
    const fields=[['Source',kindRow(row.kind)[1]+(row.kind==='other'&&row.rawKind?' ('+row.rawKind+')':'')],
      ['Status',row.live?'Live':'Not live'],['Ownership',row.own?'Marked mine':'Not marked mine'],['Last seen',seen(row.lastSeen)]]
    if(row.placed)fields.push(['Estimated area','About ±'+metres(row.radius)+' around the circle centre'],['Readings used',row.samples??'Unknown'])
    else fields.push(['Signal',row.rssi!=null?row.rssi+' dBm · '+RADAR_BANDS[bandOf(row.rssi)][0]:'No signal reading'],['Why unplaced',row.reason||'Not enough to estimate a position'])
    return '<h3>'+esc(row.label)+'</h3><dl>'+fields.map(([a,b])=>'<dt>'+esc(a)+'</dt><dd>'+esc(b)+'</dd>').join('')+'</dl><p>'+
      (row.placed?'This circle is an estimate from signal readings, not an exact position.':
        'Direction and distance are unknown. '+(row.rssi==null?'Without a signal reading it has no ring.':
        home?'The highlighted ring shows signal strength only.':'Set a home location to show signal rings.'))+'</p>'
  }
  function update(){
    const rows=shown()
    const chosen=rows.find(r=>r.key===selected)
    if(loaded&&!chosen)selected=''
    html('sweepKinds',RADAR_KINDS.map(([id,title,color])=>'<button type="button" data-radar-kind="'+id+'" aria-pressed="'+!hidden.has(id)+'">'+
      '<span class="swatch" style="background:'+color+'"></span>'+esc(title)+' <small>'+items.filter(r=>r.kind===id&&(!liveOnly||r.live)).length+'</small></button>').join(''))
    list('placed','sweepPlaced',rows.filter(r=>r.placed))
    list('unplaced','sweepUnplaced',rows.filter(r=>!r.placed))
    html('sweepDetails',details(chosen))
    el('sweepCount').textContent=rows.filter(r=>r.placed).length+' on the map · '+rows.filter(r=>!r.placed).length+' without a position · '+(items.length-rows.length)+' hidden by filters'
    el('homeState').textContent=home?'Home: '+home.lat.toFixed(5)+', '+home.lon.toFixed(5):loaded?'No home location set. Enter it, or use this PC\'s location.':'Waiting for radar data'
    el('homeClear').disabled=!home
    draw()
  }

  async function saveHome(next,note='',keepView=false){
    revision++
    choice++
    const mine=++saving
    el('homeMessage').textContent='Saving…'
    try{
      const reply=await request({setHome:next})
      if(mine!==saving)return
      if(next?!place(reply?.home):reply?.home!==null)throw Error('Not saved')
      revision++
      home=next?{lat:reply.home.lat,lon:reply.home.lon}:null
      if(!keepView)view=null
      el('homeMessage').textContent=(next?'Home saved. ':'Home cleared. ')+note
      update()
    }catch(error){
      if(mine===saving)el('homeMessage').textContent='Home was not saved. This server may need a restart, or be offline.'
    }
  }
  function setAdjust(on){
    adjusting=on
    el('sweepAdjust').textContent=on?'Cancel move':'Move home on map'
    el('sweepAdjust').setAttribute('aria-pressed',on)
  }
  function imageryLabel(){
    el('sweepAerial').textContent=imagery?'Grid only':'Load US imagery'
    if(!imagery)el('sweepCredit').textContent='USGS · loading imagery shares visible tile coordinates with The National Map, including the area around home. Images are saved on this PC.'
  }
  el('sweepAerial').onclick=()=>{
    imagery=!imagery
    try{localStorage.setItem(stored,imagery?'1':'0')}catch{}
    layer.reset()
    if(!imagery)setAdjust(false)
    imageryLabel()
    draw()
  }
  el('sweepAdjust').onclick=()=>setAdjust(!adjusting)
  el('sweepZoomIn').onclick=()=>zoom(1.5)
  el('sweepZoomOut').onclick=()=>zoom(1/1.5)
  el('sweepRecenter').onclick=()=>{view=null;draw()}
  el('sweepLive').onchange=()=>{liveOnly=el('sweepLive').checked;update()}
  el('sweepOwn').onchange=()=>{owner=el('sweepOwn').selectedIndex;update()}
  el('sweepSearch').oninput=()=>{query=el('sweepSearch').value.trim().toLowerCase();pages.placed=pages.unplaced=0;update()}
  el('homeForm').onsubmit=event=>{
    event.preventDefault()
    const typed=[el('homeLat').value,el('homeLon').value].map(v=>String(v).trim())
    const next={lat:Number(typed[0]),lon:Number(typed[1])}
    if(typed.includes('')||!place(next)){
      el('homeMessage').textContent='Enter a latitude from -85 to 85 and a longitude from -180 to 180.'
      return
    }
    saveHome(next)
  }
  el('homeClear').onclick=()=>saveHome(null)
  el('homeLocate').onclick=()=>{
    if(!navigator.geolocation){el('homeMessage').textContent='This browser cannot provide a location.';return}
    el('homeMessage').textContent='Asking the browser for this PC\'s location…'
    const asked=++choice
    navigator.geolocation.getCurrentPosition(({coords})=>{
      if(asked!==choice||!active)return
      const next={lat:coords.latitude,lon:coords.longitude}
      if(!place(next)){el('homeMessage').textContent='The browser returned no usable location.';return}
      saveHome(next,'The browser reports ±'+metres(coords.accuracy)+'. Move it on the map if it is off.')
    },()=>{if(asked===choice)el('homeMessage').textContent='Location was not shared. Enter it by hand.'},{enableHighAccuracy:true,timeout:15000,maximumAge:0})
  }
  el('radarView').onclick=event=>{
    const target=event.target.closest('[data-radar-key],[data-radar-kind],[data-radar-page]')
    if(!target)return
    // The buttons are rebuilt below, so the dashboard's click handler must not see this one.
    event.stopPropagation()
    const {radarKey,radarKind,radarPage}=target.dataset
    if(radarKind!=null){
      if(!hidden.delete(radarKind))hidden.add(radarKind)
    }else if(radarPage!=null){
      const [name,step]=radarPage.split(':')
      pages[name]+=Number(step)
    }else{
      selected=radarKey
      const row=items.find(r=>r.key===selected)
      // Bring a chosen area on screen.
      if(row?.placed&&view){
        const [x,y]=screen(row.lat,row.lon)
        if(x<0||y<0||x>canvas.clientWidth||y>canvas.clientHeight){
          const [cx,cy]=world(row.lat,row.lon)
          view={...view,cx,cy}
        }
      }
    }
    update()
  }

  const pointers=new Map()
  let moved=false
  const at=event=>{
    const rect=canvas.getBoundingClientRect()
    return [event.clientX-rect.left,event.clientY-rect.top]
  }
  function tap([px,py]){
    if(!view)return
    if(adjusting){
      setAdjust(false)
      const next=earth(view.cx+(px-canvas.clientWidth/2)/view.scale,view.cy+(py-canvas.clientHeight/2)/view.scale)
      if(place(next))saveHome(next,'',true)
      return
    }
    const hits=shown().filter(row=>{
      if(!row.placed)return false
      const [x,y]=screen(row.lat,row.lon)
      return Math.hypot(px-x,py-y)<=radiusOn(row)
    }).sort((a,b)=>a.radius-b.radius)
    if(!hits.length)return
    // Clicking again steps through overlapping areas.
    selected=hits[(hits.findIndex(r=>r.key===selected)+1)%hits.length].key
    update()
  }
  canvas.onpointerdown=event=>{
    if(event.button>0)return
    canvas.setPointerCapture(event.pointerId)
    if(!pointers.size)moved=false
    const point=at(event)
    pointers.set(event.pointerId,{point,start:point})
  }
  canvas.onpointermove=event=>{
    const held=pointers.get(event.pointerId)
    if(!held||!view)return
    const next=at(event), [x,y]=held.point
    if(Math.hypot(next[0]-held.start[0],next[1]-held.start[1])>6||pointers.size>1)moved=true
    if(!moved)return
    const other=[...pointers].find(([id])=>id!==event.pointerId)?.[1].point
    if(other){
      const before=Math.hypot(x-other[0],y-other[1]), after=Math.hypot(next[0]-other[0],next[1]-other[1])
      if(before>10&&after>10)zoom(after/before,(next[0]+other[0])/2,(next[1]+other[1])/2)
    }else{
      view={...view,cx:view.cx-(next[0]-x)/view.scale,cy:view.cy-(next[1]-y)/view.scale}
      draw()
    }
    held.point=next
  }
  canvas.onpointerup=event=>{
    if(pointers.delete(event.pointerId)&&!moved&&!pointers.size)tap(at(event))
  }
  canvas.onpointercancel=event=>{pointers.delete(event.pointerId)}
  canvas.onwheel=event=>{
    if(!view)return
    event.preventDefault()
    zoom(event.deltaY<0?1.25:.8,...at(event))
  }
  canvas.onkeydown=event=>{
    const pan={ArrowLeft:[-60,0],ArrowRight:[60,0],ArrowUp:[0,-60],ArrowDown:[0,60]}[event.key]
    if(pan&&view){view={...view,cx:view.cx+pan[0]/view.scale,cy:view.cy+pan[1]/view.scale};draw()}
    else if(event.key==='+'||event.key==='=')zoom(1.5)
    else if(event.key==='-')zoom(1/1.5)
    else return
    event.preventDefault()
  }
  new ResizeObserver(draw).observe(canvas)
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh()})

  function show(visible){
    active=visible
    clearInterval(timer)
    if(!visible){
      pointers.clear()
      setAdjust(false)
      return
    }
    skip=0
    imageryLabel()
    update()
    refresh()
    timer=setInterval(()=>{
      if(document.hidden)return
      if(skip){skip--;return}
      refresh()
    },4000)
  }
  return {show,view:()=>view}
}
