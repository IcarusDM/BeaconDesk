const el = id => document.getElementById(id)
const esc = s => String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const clock = t => new Date(t*1000).toLocaleTimeString()
const stamp = t => new Date(t*1000).toLocaleString()
const duration = t => t==null?'—':t<60?Math.floor(t)+'s':t<3600?Math.floor(t/60)+'m '+Math.floor(t%60)+'s':Math.floor(t/3600)+'h '+Math.floor(t%3600/60)+'m'
const ft = v => v<1?'<1':Math.round(v)
const distance = d => d.feet!=null?'≈ '+ft(d.feet)+' ft':'—'
const active = d => !d.link?d.age<=12:['Connected','Wired'].includes(d.state)
const nameOf = (k,d) => data.known[k]||d.alias||d.name||(d.kind==='Unclassified'?'Unknown':d.kind)+' · '+k.slice(-4)
let data, inventory=[], selected='', router=false, filter=0, editKey, operation, revision=0

async function request(payload){
  const response=await fetch('/api',{method:'POST',headers:{'X-Key':token,'Content-Type':'application/json'},body:JSON.stringify(payload)})
  if(response.status===403)location.reload()
  if(!response.ok)throw Error('Request failed')
  return response.json()
}

function radar(rows, focus){
  const radius = feet => Math.max(18,Math.min(182, Math.sqrt(feet/80)*182))
  const ring = (r,style)=>`<circle cx="230" cy="210" r="${r}" fill="none" ${style}/>`
  let svg='<svg viewBox="0 0 460 420" aria-label="Estimated distance rings"><defs><radialGradient id="glow"><stop stop-color="#58e8d2" stop-opacity=".23"/><stop offset="1" stop-color="#58e8d2" stop-opacity="0"/></radialGradient></defs>'
  for(let i=0;i<72;i++){
    const a=i*Math.PI/36
    const r=i%6?190:184
    svg+=`<line x1="${230+r*Math.cos(a)}" x2="${230+194*Math.cos(a)}" y1="${210+r*Math.sin(a)}" y2="${210+194*Math.sin(a)}" stroke="#435d70"/>`
  }
  for(let deg=0;deg<180;deg+=30){
    svg+=`<path d="M48 210H412" stroke="#213747" transform="rotate(${deg} 230 210)"/>`
  }
  if(focus?.feet!=null){
    const lo=radius(focus.low), hi=radius(focus.high)
    svg+=ring((hi+lo)/2,`stroke="#51e7cf" stroke-opacity=".09" stroke-width="${hi-lo}"`)
    svg+=ring(radius(focus.feet),'stroke="#62dac1" stroke-dasharray="4 5" opacity=".8"')
  }
  for(const feet of [5,15,30,50,80]){
    const r=radius(feet)
    const y=feet===15||feet===50?227:202
    svg+=ring(r,'stroke="#30505d"')+`<text text-anchor="middle" x="${230+r}" y="${y}">${feet} ft${feet===80?'+':''}</text>`
  }
  svg+='<circle cx="230" cy="210" r="16" fill="#173b45" stroke="#66e8cf"/><circle cx="230" cy="210" r="5" fill="#76f2dc"/>'
  const positions=[]
  for(const [k,d] of rows){
    if(d.feet==null||!active(d))continue
    const r=radius(d.feet)
    let angle=parseInt(k.slice(-4),16)/65536*Math.PI*2
    let x,y
    for(let i=0;i<36;i++){
      x=230+r*Math.cos(angle)
      y=210+r*Math.sin(angle)
      if(positions.every(([a,b])=>Math.hypot(x-a,y-b)>23)&&!(x>230&&Math.abs(y-210)<27))break
      angle+=.48
    }
    positions.push([x,y])
    const color=k===selected?'#65efd4':data.known[k]?'#86baff':'#ffbd75'
    svg+=`<g data-id="${k}" transform="translate(${x},${y})"><title>${esc(nameOf(k,d))} · ${esc(distance(d))}</title>
    <circle r="23" fill="url(#glow)"/><circle r="11" fill="${color}" fill-opacity=".13" stroke="${color}"/><circle r="5" fill="${color}"/></g>`
  }
  el('radar').innerHTML=svg+'</svg>'
  el('radarNote').textContent=(router?'Access point':'PC')+' at center · '+positions.length+' estimates · Angles only space markers'+(positions.length?'':' · Waiting for 3 readings')
}

function inspectDevice(k,d){
  el('ref').textContent=k?'REF '+k.slice(-4).toUpperCase():''
  if(!d){
    el('details').textContent='Waiting for readings from this receiver. Choose a device from the inventory.'
    el('actions').innerHTML=''
    return
  }
  const trusted=!!data.known[k]
  const trail=d.trail||[]
  const values=trail.map(x=>x[1])
  const high=Math.max(...values,-45)+4, low=Math.min(...values,-75)-4
  const path=trail.map(([t,v],i)=>(i?'L':'M')+(5+390*(t-trail[0][0])/Math.max(1,trail.at(-1)[0]-trail[0][0]))+' '+(66-60*(v-low)/(high-low))).join(' ')
  const readings=d.feet!=null?esc(ft(d.low)+'–'+ft(d.high)+' ft · '+d.quality):(d.link==='Wired'?'Wired connection':d.state==='Offline'?'Offline':d.trend==='Quiet'?'Signal quiet':'Collecting readings · '+trail.length+' of 3')
  const fields=[['Est. distance',esc(distance(d))],['Time seen',duration(d.duration)],['Signal trend',d.trend||d.state],['Last reading',d.age!=null?duration(d.age)+' ago':'—']]
  const expanded=el('details').querySelector('details')?.open&&el('details').dataset.key===k
  el('details').dataset.key=k
  el('details').innerHTML=`<div class="title"><h3>${esc(nameOf(k,d))}</h3><span class="tag ${trusted?'mint':'gold'}">${trusted?'Trusted':d.fresh?'New signal':d.visits>1?'Returning':'Unknown'}</span></div>
  <small>${[d.link||'Bluetooth LE',d.band,d.kind,d.maker].filter(Boolean).map(esc).join(' · ')}</small>
  <div class="numbers">${fields.map(([a,b],i)=>`<div><small>${a}</small><strong class="${i?'':'mint'}">${b}</strong></div>`).join('')}</div>
  <div class="heading"><small>${readings}</small><small>${d.level!=null?d.level+' dBm':''}</small></div>
  <div id="plot">${trail.length>1?`<svg viewBox="0 0 400 74" preserveAspectRatio="none"><path stroke="#284251" d="M0 15H400M0 37H400M0 59H400"/><path d="${path} L395 74H5Z" fill="#5bdac011"/><path stroke="#63e6cd" stroke-width="2" fill="none" d="${path}"/></svg>`:'Collecting signal history…'}</div>
  <small>${trail.length?duration(trail.at(-1)[0]-trail[0][0])+' signal history · ':''}${d.count||0} readings · ${d.visits||0} visits</small>
  <p>${esc(d.mac)} · ${esc(d.ip||'BLE')}${d.since?' · Since '+clock(d.since):''}</p>
  <small>${esc(d.link?d.state+' · '+(d.connection||d.band||d.link):duration(d.inRange)+' above threshold')} · ${esc(d.clue)} · Review ${d.score}/100</small>
  <details ${expanded?"open":""}><summary>Evidence &amp; radio details</summary><p>${esc([d.name,d.firstSeen&&'First seen '+stamp(d.firstSeen),d.peak&&'Peak '+d.peak+' dBm',d.lastActivity,d.drops&&'Disassociations '+d.drops,d.deauth&&'Deauth '+d.deauth,...(d.services||[]),...d.reasons].filter(Boolean).join(' · '))}</p></details>`
  el('actions').innerHTML='<button data-act="nickname">Name</button>'+
    (d.feet!=null?'<button data-act="calibrate">Calibrate</button>':'')+
    (d.quality==='Calibrated'?'<button data-act="reset">Reset range</button>':'')+
    (trusted?'<button data-act="forget">Forget</button>':active(d)&&d.link?'<button class="primary" data-act="trust">Trust device</button>':'')
}
function pixelView(){
  const p=data.pixel
  const select=el('transmitter')
  const signals=Object.entries(data.devices).filter(([,d])=>d.age<=12)
  const options=signals.map(([k,d])=>`<option value="${k}">${esc(nameOf(k,d))} · ${esc(d.mac)}</option>`).join('')
  if(select.dataset.options!==options && document.activeElement!==select){
    const prior=select.value||p.target
    select.innerHTML=options||'<option value="">Waiting for Bluetooth…</option>'
    select.dataset.options=options
    if(signals.some(([k])=>k===prior))select.value=prior
  }
  el('linkState').textContent=p.connected?'Pixel connected':'Pixel offline'
  el('linkHint').textContent=p.connected?p.message:'Run Connect Pixel.cmd on the PC and tap Start receiver on your phone.'
  const current=data.devices[p.target]
  el('testSignal').textContent=p.target?(current?nameOf(p.target,current):'Signal expired · choose another transmitter'):'Select a device and click Listen.'
  el('readouts').innerHTML=['pc','phone'].map(side=>{
    const row=p[side]
    return `<div><small>${side==='pc'?'Office PC':'Google Pixel'}</small><strong>${row.level==null?'—':row.level+' dBm'}</strong><small>${row.count} recent readings · ${row.feet==null?'Waiting':distance(row)}</small></div>`
  }).join('')
  const gap=Number(el('gap').value)
  const a=p.pc.feet,b=p.phone.feet
  let note='Both radios need three fresh readings each.'
  let image=''
  if(!p.position.fixed)note='Both receivers must be stationary. '+p.position.state
  else if(!p.results.length||!p.results[0].training)note='Record a calibration point to enable the map.'
  else if(a!=null&&b!=null&&gap>=1&&gap<=150){
    if(Math.abs(a-b)>gap||a+b<gap){
      note='The distance estimates don’t intersect. Check receiver spacing or calibrate.'
    }else{
      const x=(a*a-b*b+gap*gap)/(2*gap)
      const y=Math.sqrt(Math.max(0,a*a-x*x))
      const scale=Math.min(155/(Math.max(a,b)+gap/2),94/Math.max(1,a,b))
      const left=200-gap*scale/2,right=200+gap*scale/2
      const point=left+x*scale
      image=`<svg viewBox="0 0 400 240">${pathLayer(p.position,left,scale)}<path d="M${left} 120H${right}" stroke="#688da8" stroke-dasharray="4 4"/>
        <circle cx="${left}" cy="120" r="${a*scale}" fill="#64e8c810" stroke="#64e8c8"/>
        <circle cx="${right}" cy="120" r="${b*scale}" fill="#86baff10" stroke="#86baff"/>
        <circle cx="${left}" cy="120" r="4" fill="#64e8c8"/><circle cx="${right}" cy="120" r="4" fill="#86baff"/>
        <text x="${left-26}" y="139">PC</text><text x="${right+6}" y="139">Pixel</text>
        <circle cx="${point}" cy="${120-y*scale}" r="6" fill="#ffbc73"/><circle cx="${point}" cy="${120+y*scale}" r="6" fill="#ffbc73"/></svg>`
      note='Orange marks possible positions in the receivers’ plane. Both sides fit the readings.'
    }
  }
  el('lineView').innerHTML=image
  el('lineHint').textContent=note
  const ready=p.connected&&p.position.fixed&&current&&a!=null&&b!=null&&!p.remaining
  el('train').disabled=!ready||p.results.length>0
  el('trial').disabled=!ready
  el('chooseTarget').disabled=!!p.remaining||!signals.length
  el('restoreTrial').hidden=!p.saved||!!p.results.length||!!p.remaining
  if(p.saved)el('restoreTrial').textContent='Restore '+stamp(p.saved)
  if(p.results.length)el('gap').value=p.gap
  el('gap').readOnly=!!p.remaining||!!p.results.length
  el('trialStatus').textContent=p.status+(p.remaining?' · '+p.remaining+'s remaining':'')
  const tests=p.results.filter(v=>!v.training)
  const describe=(row,side)=>row.training?row[side].actual+' ft reference':row[side].estimate+' ft vs '+row[side].actual+' ft · off by '+row[side].error+' ft'
  const mean=side=>(tests.reduce((sum,row)=>sum+row[side].error,0)/tests.length).toFixed(1)
  el('report').innerHTML=(tests.length?`<p>Mean absolute error over ${tests.length} tests · PC ${mean('pc')} ft · Pixel ${mean('phone')} ft</p>`:'')+
    p.results.map((row,i)=>`<article><b>${row.training?'Calibration':'Test '+(i+1-Number(p.results[0].training))}</b><span>PC · ${describe(row,'pc')}</span><span>Pixel · ${describe(row,'phone')}</span></article>`).join('')
}

async function command(payload){
  el('trialError').textContent=''
  try{
    const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Key':token},body:JSON.stringify(payload)})
    if(!res.ok)throw Error(await res.text())
    await sync()
  }catch(e){el('trialError').textContent=e.message}
}
el('chooseTarget').onclick=()=>command({receiver:el('transmitter').value})
el('restoreTrial').onclick=()=>command({restoreTrial:data.pixel.target})
el('endTrial').onclick=()=>command({receiver:''})
el('accuracyForm').onsubmit=e=>{
  e.preventDefault()
  command({measure:{gap:el('gap').value,pc:el('pcFeet').value,phone:el('phoneFeet').value,training:e.submitter.id==='train'}})
}
const narrow=matchMedia('(max-width: 760px)')
function openView(tab){
  if(!['live','radar','devices','signals','pixel','routes','history','settings'].includes(tab))tab='live'
  document.body.dataset.view=tab
  for(const section of document.querySelectorAll('main>section')){
    section.hidden=section.id!==({devices:'live',radar:'radarView'}[tab]||tab)
  }
  for(const button of document.querySelectorAll('nav button')){
    const current=button.dataset.tab===(tab==='devices'&&!narrow.matches?'live':tab)
    button.classList.toggle('active',current)
    button.setAttribute('aria-current',current?'page':'false')
  }
  routeView(tab)
  radarView(tab)
  if(tab==='signals'&&data)showRadios()
  window.scrollTo(0,0)
  if(tab==='devices'&&!narrow.matches)el('inventoryPanel').scrollIntoView()
}
function navigate(tab){
  if(location.hash!=='#'+tab)window.history.pushState(null,'','#'+tab)
  openView(tab)
}
function route(){openView(location.hash.slice(1))}
window.addEventListener('hashchange',route)
narrow.addEventListener('change',()=>{route();if(data)render()})
route()
function render(){
  pixelView()
  anchorView(data.pixel)
  if(!el("signals").hidden)showRadios()
  const rid=data.remoteId
  const elapsed=rid?.last?Math.max(0,data.wall-rid.last):null
  const indicator=el('ridState')
  indicator.className=elapsed!==null&&elapsed<15?'gold':''
  indicator.textContent=(data.status!=='Scanning'?'Scan paused · ':'')+
    (elapsed===null?'No matches this session':(elapsed<15?'Broadcast detected':'Last broadcast')+
      ' · '+duration(elapsed)+' ago · '+rid.strength+' dBm · '+rid.format)
  const ble=Object.entries(data.devices)
  const lan=Object.entries(data.wifi)
  const connected=lan.filter(([,d])=>d.state==='Connected')
  inventory=ble.concat(lan).sort(([x,a],[y,b])=>active(b)-active(a)||b.fresh-a.fresh||b.score-a.score||x.localeCompare(y))
  const live=inventory.filter(([,d])=>active(d))
  const unknown=live.filter(([k])=>!data.known[k])
  const metrics=[[live.length,'Live devices'],[unknown.length,'Unknown now'],[unknown.filter(([,d])=>d.fresh).length,'New in 2 min'],[live.length-unknown.length,'Trusted online']]
  el('metrics').innerHTML=metrics.map(([n,s])=>`<div><small>${s}</small><strong>${n}</strong></div>`).join('')
  el('status').textContent=data.status
  el('metrics').querySelectorAll('div').forEach((node,i)=>{
    if(i===3)return
    node.onclick=()=>{
      filter=[0,1,2,0][i]
      el('search').value=''
      highlight('filters',filter)
      navigate('devices')
      render()
    }
  })
  el('source').textContent=data.network+'  /  '+connected.length+' Wi-Fi · '+ble.length+' BLE'
  const scope=router?connected:ble
  if(!selected || !inventory.some(([k])=>k===selected)){
    selected=(scope[0]||[''])[0]

  }
  const device=inventory.find(([k])=>k===selected)?.[1]
  highlight('receivers',Number(router))
  radar(router?connected:ble,device&&!!device.link===router?device:null)
  inspectDevice(selected,device)
  const q=el('search').value.toLowerCase()
  const visible=inventory.filter(([k,d])=>{
    const views=[d.state!=='Offline',active(d)&&!data.known[k],active(d)&&d.fresh&&!data.known[k],!d.link,d.link==='Wi-Fi'&&d.state!=='Offline',d.state==='Wired',d.state==='Offline']
    return views[filter] && [nameOf(k,d),d.mac,d.ip,d.maker,d.name,d.kind,k].some(v=>v&&v.toLowerCase().includes(q))
  })
  el('list').innerHTML=visible.map(([k,d])=>`<tr data-id="${k}" class="${k===selected?'picked':''}">
    <td>${esc(nameOf(k,d))}<br><small>${esc(d.ip||d.mac)}</small></td><td>${esc(d.band||d.link||'BLE')}</td>
    <td class="${data.known[k]?'mint':'gold'}">${data.known[k]?'Trusted':d.fresh?'New':d.visits>1?'Returning':'Unknown'} · ${esc(d.state||(d.near?'In range':d.age>12?'Quiet':'Detected'))}</td>
    <td>${duration(d.duration)}</td><td>${d.age!=null?duration(d.age)+' ago':esc(d.lastActivity||'—')}</td><td>${esc(distance(d))}</td>
    <td>${esc(d.trend||'—')}</td><td>${d.score}</td></tr>`).join('')||'<tr><td colspan="8">No matching devices</td></tr>'
  el('visits').innerHTML=data.visits.map(([k,f,t,n,name,src,seconds])=>`<tr><td>${esc(data.known[k]||data.aliases[k]||name||k)} · ${k.slice(-4)}</td><td>${esc(src)}</td><td>${stamp(f)}</td><td>${stamp(t)}</td><td>${duration(seconds)}</td><td>${n}</td></tr>`).join('')
    if(narrow.matches){
    for(const id of ['list','visits']){
      const body=el(id)
      const labels=body.closest('table').tHead.rows[0].cells
      for(const row of body.rows){
        if(row.cells.length<2)continue
        for(let i=1;i<row.cells.length;i++)row.cells[i].dataset.label=labels[i].textContent
      }
    }
  }
  const arrivalEvents=data.history.filter(([,k,event])=>['Detected','In range','Signal lost','Wi-Fi joined','Wi-Fi left'].includes(event)&&!data.known[k])
  el('arrivals').innerHTML=arrivalEvents.slice(0,5).map(([t,k,event])=>{
    const device=data.wifi[k]||data.devices[k]
    const name=device?nameOf(k,device):data.aliases[k]||data.visits.find(v=>v[0]===k)?.[4]||'Unknown'
    return `<article><small>${clock(t)}</small><b>${esc(name)} · ${k.slice(-4)}</b><small>${esc(event)}</small></article>`
  }).join('')||'<p>No new events</p>'
  el('events').innerHTML=data.history.map(([t,k,e,r])=>`<article><small>${stamp(t)}</small>${esc(data.known[k]||data.aliases[k]||data.wifi[k]?.name||data.devices[k]?.name||k)} · ${k.slice(-4)}<b>${esc(e)}</b><small>${r==null?'LAN':r+' dBm'}</small></article>`).join('')
  el('trusted').innerHTML=Object.entries(data.known).map(([k,v])=>`<article>${esc(v)} <button data-forget="${k}">Forget</button></article>`).join('')||'No verified devices'
  el('topic').textContent=data.topic
  el('delivery').textContent=data.delivery
  el('bleAlert').textContent=(data.on?'Disable':'Enable')+' Bluetooth alerts'
  el('lanAlert').textContent=(data.lanAlerts?'Disable':'Enable')+' Wi-Fi alerts'
  if(!el('limit').matches(':active')){
    el('limit').value=data.limit
    el('dbm').value=data.limit
  }
}

async function sync(p={}){
  const sequence=++revision
  try{
    const next=await request(p)
    if(sequence!==revision)return
    data=next
    render()
  }catch(error){
    el('status').textContent='Offline · retrying'
    console.error(error)
  }
}
function highlight(id,index){
  Array.from(el(id).children).forEach((b,i)=>b.classList.toggle('active',i===index))
}
document.addEventListener('click',e=>{
  const target=e.target.closest('button,[data-id]')
  if(!target)return
  if(target.dataset.tab){
    navigate(target.dataset.tab)
    return
  }
  if(!data)return
  if(target.parentElement.id==='filters'){
    filter=Array.from(el('filters').children).indexOf(target)
    highlight('filters',filter)
    if(filter===3||filter===4)router=filter===4
    if(filter===3||filter===4)selected=''
    render()
  }
  if(target.parentElement.id==='receivers'){
    router=target!==el('receivers').firstElementChild
    selected=inventory.find(([,d])=>router?d.state==='Connected':!d.link)?.[0]||''
    highlight('receivers',Number(router))
    if(!selected){
      radar([],null)
      inspectDevice('',null)
    }else render()
  }
  if(target.dataset.id){
    selected=target.dataset.id
    router=!!data.wifi[selected]
    render()
    if(narrow.matches){
      if(target.tagName==='TR' && document.body.dataset.view==='devices')navigate('live')
      el('details').parentElement.scrollIntoView({block:'start'})
    }else if(target.tagName==='TR')el('details').parentElement.scrollIntoView({block:'nearest'})
  }
  if(target.dataset.forget)sync({forget:target.dataset.forget})
  if(target.dataset.act)openEditor(target.dataset.act)
})

function openEditor(act){
  const d=data.wifi[selected]||data.devices[selected]
  editKey=selected
  operation=act
  if(act==='forget')return sync({forget:selected})
  if(act==='reset')return sync({calibrate:selected,reset:true})
  el('promptTitle').textContent={nickname:'Name this signal',trust:'Confirm network device',calibrate:'Calibrate distance'}[act]
  el('instruction').textContent=act==='calibrate'?'Enter the measured distance in feet from the '+(d.link?'access point':'PC')+'. Use a stable signal.':d.mac+' · '+(d.name||d.maker||'Unknown')
  el('entry').type=act==='calibrate'?'number':'text'
  el('entry').value=act==='calibrate'?'':d.alias||d.name||''
  el('entry').min=1
  el('entry').max=100
  el('entry').step='0.1'
  el('feedback').textContent=''
  el('edit').showModal()
}
el('editor').onsubmit=async e=>{
  e.preventDefault()
  const input=el('entry').value.trim()
  if(!input)return
  const key=editKey
  const act=operation
  if(act==='calibrate'&&!(data.wifi[key]||data.devices[key])?.feet){
    el('feedback').textContent='Wait for fresh readings and try again.'
    return
  }
  await sync({[act]:key,label:input,feet:act==='calibrate'?Number(input):undefined})
  if(act==='trust'&&!data.known[key])el('feedback').textContent='Trust requires an active network connection.'
  else el('edit').close()
}
el('search').oninput=()=>{if(data)render()}
el('lookup').onsubmit=async e=>{
  e.preventDefault()
  const term=el('term').value.trim()
  const result=await request({lookup:term})
  el('answer').textContent=/^[a-f0-9]{6}([a-f0-9]{6})?$/i.test(term.replace(/[:.\s-]/g,''))?result.vendor:result.kind
}
el('limit').oninput=e=>el('dbm').value=e.target.value
el('limit').onchange=e=>sync({limit:e.target.value})
el('copy').onclick=async()=>{await navigator.clipboard.writeText(data.topic);el('copy').textContent='Copied'}
el('test').onclick=()=>sync({test:true})
el('bleAlert').onclick=()=>sync({on:!data.on})
el('lanAlert').onclick=()=>sync({lanAlerts:!data.lanAlerts})
radioSetup()
sync()
document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync()})
setInterval(()=>{if(!document.hidden)sync()},2000)
