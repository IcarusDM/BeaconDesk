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
