// GPS fixes are ordered by the phone's persistent sequence, including return passes.
function routeView(tab){
  if(!routeView.instance)routeView.instance=routeLibrary()
  routeView.instance(tab==='routes')
}
function routeLibrary(){
  const canvas=el('routeCanvas'), cursor=el('cursor'), list=el('routeList'), devices=el('recordedDevice')
  let active=false, busy=false, selectedTrip='', points=[], playback, frame, showZone=true, imagery=false
  const date=t=>new Date(t).toLocaleString()
  function split(a,b){
    if(!a || !b || b[0]!==a[0]+1 || a[4]>60 || b[4]>60)return true
    const gap=a[7]!=null && b[7]!=null ? b[7]-a[7] : b[1]-a[1]
    return gap<=0 || gap>12000 || b[1]<=a[1] || b[1]-a[1]>12000 || Math.abs(a[3]-b[3])>180
  }
  const world=([,,lat,lon])=>[(lon+180)/360,(1-Math.asinh(Math.tan(Math.max(-85.05,Math.min(85.05,lat))*Math.PI/180))/Math.PI)/2]
  function options(select,items,empty){
    const old=select.value
    if(document.activeElement===select && items.some(([key])=>key===old))return
    select.replaceChildren(...(items.length?items.map(([key,label])=>new Option(label,key)):[new Option(empty,'')]))
    if(items.some(([key])=>key===old))select.value=old
  }
  const sessions=el('localSession'), step=el('localStep')
  let placements=[], measurementKey='', estimates=[], loading=false
  async function loadPlacement(){
    if(loading)return
    loading=true
    try{
      const geometry=devices.value
      const available=placements.filter(([id,,,run])=>id===geometry &&
        (!runs.value || (run??'legacy')===runs.value))
      el('localHistory').hidden=!available.length
      if(!available.length)return
      const placementId=([,anchor,,run])=>[run,anchor].join('/')
      options(sessions,available.map(row=>[placementId(row),stamp(row[1])+' / '+row[2]+' estimates']),'')
      const chosen=available.find(row=>placementId(row)===sessions.value)
      if(!chosen)return
      const [,anchor,expected,placementRun]=chosen, key=geometry+'/'+sessions.value
      if(key!==measurementKey){
        estimates=[]
        el('localReading').textContent=''
        measurementKey=key
        step.max=step.value=0
        plotPlacement()
      }
      while(active && estimates.length<expected){
        const rows=estimates
        const batch=await request({geometry,anchor,placementRun,after:rows.at(-1)?.[4]||0})
        if(rows!==estimates||!batch.length||geometry!==devices.value||key!==devices.value+'/'+sessions.value)break
        const follow=step.value===step.max
        estimates.push(...batch)
        step.max=estimates.length-1
        if(follow)step.value=step.max
        plotPlacement()
      }
    }finally{loading=false}
  }
  function plotPlacement(){
    const plot=el('localCanvas'), c=plot.getContext('2d')
    const w=plot.clientWidth,h=plot.clientHeight,r=window.devicePixelRatio||1
    plot.width=w*r;plot.height=h*r;c.scale(r,r)
    if(!estimates.length)return
    const idx=+step.value, [t,x,y,gap]=estimates[idx]
    let radius=gap/2
    for(const [,a,b] of estimates)radius=Math.max(radius,Math.abs(a-gap/2),b)
    const scale=Math.min(w-70,h-48)/(2*radius)
    const px=a=>w/2+(a-gap/2)*scale, py=b=>h/2-b*scale
    c.setLineDash([4,5]);c.strokeStyle='#41748c';c.beginPath()
    c.moveTo(0,h/2);c.lineTo(w,h/2);c.stroke()
    c.setLineDash([]);c.lineWidth=2.5;c.lineJoin='round'
    for(const side of [1,-1]){
      c.strokeStyle=side===1?'#6eead1':'#ffbc70'
      c.beginPath()
      for(let i=0;i<=idx;i++){
        const [when,a,b]=estimates[i]
        if(!i||when-estimates[i-1][0]>6||when<=estimates[i-1][0])c.moveTo(px(a),py(side*b))
        else c.lineTo(px(a),py(side*b))
      }
      c.stroke()
      c.fillStyle=c.strokeStyle
      for(const i of [0,idx]){
        c.beginPath();c.arc(px(estimates[i][1]),py(side*estimates[i][2]),i===idx?6:3,0,2*Math.PI);c.fill()
      }
    }
    c.fillStyle='#e0edfa';c.font='13px system-ui'
    c.textAlign='right';c.fillText('PC',px(0)-4,h/2-7)
    c.textAlign='left';c.fillText('Pixel',px(gap)+4,h/2-7)
    el('localReading').textContent=stamp(t)+' · '+(idx+1)+' / '+estimates.length+' · X '+x.toFixed(1)+' ft · Y ±'+y.toFixed(1)+' ft · Both paths fit the readings'
  }
  const runs=el('recordingRun'), sample=el('sampleStep'), filter=el('findDevice')
  let catalogue=[], history=[], historyKey='', pendingRefresh=false, complete=false
  function selectDevices(){
    const term=filter.value.trim().toLowerCase()
    options(devices,catalogue.filter(([,label])=>label.toLowerCase().includes(term)),'No matching devices')
  }
  function selection(){
    const row=history.find(r=>(r[0]??'legacy')===runs.value)
    if(row)return {session:row[0],until:row[4],count:row[3]}
    return {until:history[0]?.[4]||0,count:history.reduce((sum,r)=>sum+r[3],0)}
  }
  async function showReading(){
    const observations=devices.value, key=observations+'/'+runs.value
    const {until,count,...scope}=selection()
    if(historyKey!==key){
      sample.max=sample.value=0
      el("sampleDetail").textContent=""
      historyKey=key
    }
    const follow=sample.value===sample.max
    sample.max=Math.max(0,count-1)
    if(follow)sample.value=sample.max
    el('sampleHistory').hidden=!count
    el('saveReadings').disabled=!count
    if(!count)return
    const index=+sample.value
    const row=await request({observations,until,...scope,readingIndex:index})
    if(key!==devices.value+'/'+runs.value || index!==+sample.value || !row.length)return
    const [seq,t,json]=row[0], reading=JSON.parse(json)
    const details=[(index+1).toLocaleString()+' / '+count.toLocaleString(),stamp(t),reading.source||'Unknown source',
      reading.event||reading.state,reading.signal!=null?reading.signal+' dBm':'',reading.mhz?reading.mhz+' MHz':'',
      reading.anchor?'Placement '+stamp(reading.anchor):'',reading.absYFeet!=null?'Y +/-'+reading.absYFeet.toFixed(1)+' ft':'']
    el('sampleDetail').textContent=details.filter(Boolean).join(' / ')
  }
  async function loadHistory(){
    const historyFor=devices.value
    const result=historyFor?await request({historyFor}):[]
    if(historyFor!==devices.value)return
    history=result
    const items=history.map(([id,start,end,count])=>[id??'legacy',
      (id?stamp(start)+' / '+id.slice(-6):'Earlier archive (sessions unknown)')+' / '+count.toLocaleString()])
    if(items.length)items.unshift(['','All sessions'])
    options(runs,items,'No readings')
    el('deviceSummary').textContent=history.length?
      selection().count.toLocaleString()+' readings selected. Each PC start begins a new recording session.':
      'Choose a recorded device.'
    await showReading()
  }
  function clearDevice(){
    el("sampleDetail").textContent=""
    el("localReading").textContent=""
    sessions.replaceChildren()
    runs.replaceChildren()
    history=[]
    el('localHistory').hidden=el('sampleHistory').hidden=el('saveReadings').disabled=true
  }
  function changeDevice(){
    clearDevice()
    refresh()
  }
  devices.onchange=changeDevice
  filter.oninput=()=>{
    const old=devices.value
    selectDevices()
    if(old!==devices.value)changeDevice()
  }
  runs.onchange=()=>{
    sessions.replaceChildren()
    el('localHistory').hidden=true
    el('sampleHistory').hidden=true
    el('saveReadings').disabled=true
    refresh()
  }
  sample.oninput=()=>showReading().catch(()=>{el('sampleDetail').textContent='Reading unavailable'})
  sessions.onchange=()=>{measurementKey='';el('localReading').textContent='';estimates=[];plotPlacement();refresh()}
  step.oninput=plotPlacement
  new ResizeObserver(plotPlacement).observe(el('localCanvas'))
  let tripRevision=0
  function changeTrip(){
    tripRevision++
    stop()
    points=[]
    complete=false
    selectedTrip=list.value
    cursor.max=cursor.value=0
    el('downloadGeo').disabled=true
    draw()
  }
  async function loadTrip(routes){
    if(selectedTrip!==list.value)changeTrip()
    const trip=selectedTrip, revision=tripRevision
    const route=routes.find(r=>r[0]===trip)
    if(!route)return
    const [,,,,total,until]=route
    if(points.length===total){complete=true;draw();return}
    complete=false
    el('downloadGeo').disabled=true
    const tail=points.at(-1)?.[0]||0
    const incoming=[]
    async function read(after){
      while(after<until){
        const batch=await request({trip,after,until})
        if(revision!==tripRevision||trip!==list.value||!active)return false
        if(!batch.length)throw Error('Incomplete route')
        incoming.push(...batch)
        after=batch.at(-1)[0]
      }
      return true
    }
    if(!await read(tail)||revision!==tripRevision)return
    // A delayed page can land behind the cursor. Rebuild in phone order.
    const rebuild=points.length+incoming.length!==total
    if(rebuild){
      incoming.length=0
      if(!await read(0)||revision!==tripRevision)return
    }
    // The cursor may have moved while pages were in flight.
    const follow=!points.length||(!playback&&+cursor.value===points.length-1)
    const current=points[+cursor.value]?.[0]
    points=rebuild?incoming:points.concat(incoming)
    complete=points.length===total
    cursor.max=points.length-1
    cursor.value=follow?cursor.max:Math.max(0,points.findIndex(p=>p[0]===current))
    draw()
    if(!complete||rebuild||!tail)return
    // A fix newer than this count can stand in for a missing late one. Count again after the pages.
    complete=false
    const latest=(await request({library:true})).routes.find(r=>r[0]===trip)
    if(revision!==tripRevision||trip!==list.value)return
    complete=latest?.[4]===points.length
    draw()
  }
  async function refresh(){
    if(!active)return
    if(busy){pendingRefresh=true;return}
    busy=true
    try{
      const info=await request({library:true})
      el('archiveStatus').textContent=info.failed?'Backup failed / retrying':info.backup?'Local backup / '+stamp(info.backup):'Preparing local backup'
      options(list,info.routes.map(([id,device,t,end,count])=>[id,date(t)+' / '+count+' fixes / '+id.slice(-6)]),'No GPS routes yet')
      catalogue=info.devices.map(([id,count,last])=>{
        const name=data?.known?.[id]||data?.aliases?.[id]||data?.devices?.[id]?.name||data?.wifi?.[id]?.name
        return [id,(name?name+' / ':'')+id+' / '+count.toLocaleString()+' samples / '+stamp(last)]
      })
      const shown=devices.value
      selectDevices()
      // Renames can move the name filter to another device without a change event.
      if(shown!==devices.value)clearDevice()
      placements=info.sessions
      await Promise.all([loadTrip(info.routes),loadHistory().then(loadPlacement)])
    }catch(error){el('archiveStatus').textContent='Archive unavailable / retrying'}
    finally{
      busy=false
      if(pendingRefresh){pendingRefresh=false;refresh()}
    }
  }
  function draw(){
    cancelAnimationFrame(frame)
    if(active)frame=requestAnimationFrame(paint)
  }
  const layer=tileLayer(draw)
  function background(ctx,width,height,scale,ox,oy){
    if(!imagery||!points.length)return
    const missing=layer.paint(ctx,width,height,scale,ox,oy)
    el('mapCredit').textContent='USGS The National Map / local imagery'+(missing?' / Some areas have limited coverage':'')
  }
  const timeline=el('routeTimeline')
  function paintTimeline(index){
    const width=timeline.clientWidth, height=timeline.clientHeight
    timeline.width=width*devicePixelRatio
    timeline.height=height*devicePixelRatio
    const ctx=timeline.getContext('2d')
    ctx.scale(devicePixelRatio,devicePixelRatio)
    if(!points.length)return
    const x=i=>i*width/Math.max(1,points.length-1)
    ctx.fillStyle='#355165'
    ctx.fillRect(0,8,width,8)
    ctx.fillStyle='#58e5c9'
    ctx.fillRect(0,8,x(index),8)
    ctx.fillStyle='#0a1623'
    for(let i=1;i<points.length;i++)if(split(points[i-1],points[i]))ctx.fillRect(x(i)-1,7,2,10)
    ctx.fillStyle='#ffbd75'
    ctx.fillRect(Math.max(0,x(index)-3),2,6,20)
  }
  function seek(event){
    if(!points.length)return
    stop()
    const rect=timeline.getBoundingClientRect()
    cursor.value=Math.round((event.clientX-rect.left)/rect.width*(points.length-1))
    draw()
  }
  timeline.onpointerdown=event=>{timeline.setPointerCapture(event.pointerId);seek(event)}
  timeline.onpointermove=event=>{if(timeline.hasPointerCapture(event.pointerId))seek(event)}
  function paint(){
    const w=canvas.clientWidth,h=canvas.clientHeight,dpr=window.devicePixelRatio||1
    if(!w||!h)return
    canvas.width=Math.round(w*dpr)
    canvas.height=Math.round(h*dpr)
    const c=canvas.getContext('2d')
    c.scale(dpr,dpr)
    c.strokeStyle='#193040'
    for(let i=0;i<w;i+=40)c.strokeRect(i,0,40,h)
    for(let i=0;i<h;i+=40)c.strokeRect(0,i,w,40)
    for(const id of ['zone','downloadGeo','latestPoint','replay','cursor','aerial'])el(id).disabled=!points.length
    el('downloadGeo').disabled=!complete||!points.length
    paintTimeline(+cursor.value)
    if(!points.length){
      el('routeDetail').textContent=''
      c.textAlign='center'
      c.fillStyle='#91b1c5'
      c.font='16px system-ui'
      c.fillText('Waiting for your first GPS point',w/2,h/2)
      el('routeDetail').textContent=''
      el('routeSummary').textContent='Start the Pixel receiver, then tap Record my GPS route. Offline points sync when the receiver reconnects.'
      return
    }
    const index=+cursor.value, current=points[index]
    const coords=points.map(world)
    let minX=1,minY=1,maxX=0,maxY=0
    for(const [x,y] of coords){
      minX=Math.min(minX,x);maxX=Math.max(maxX,x)
      minY=Math.min(minY,y);maxY=Math.max(maxY,y)
    }
    const meters=40075017*Math.cos(Math.max(-85,Math.min(85,points[0][2]))*Math.PI/180)
    const scale=Math.min((w-80)/Math.max(maxX-minX,40/meters),(h-80)/Math.max(maxY-minY,40/meters))
    const ox=w/2-scale*(minX+maxX)/2,oy=h/2-scale*(minY+maxY)/2
    const xy=coords.map(([x,y])=>[x*scale+ox,y*scale+oy])
    background(c,w,h,scale,ox,oy)
    const dot=(i,r)=>{c.moveTo(xy[i][0]+r,xy[i][1]);c.arc(...xy[i],r,0,Math.PI*2)}
    if(showZone){
      // Connect uncertainty discs only within the same run.
      c.beginPath()
      for(let i=1;i<=index;i++){
        if(split(points[i-1],points[i]))continue
        const [x,y]=xy[i-1], [u,v]=xy[i], length=Math.hypot(u-x,v-y)
        if(!length)continue
        const radius=Math.max(4,Math.min(points[i-1][4],points[i][4])*scale/meters)
        const dx=(v-y)*radius/length, dy=(x-u)*radius/length
        c.moveTo(x+dx,y+dy);c.lineTo(u+dx,v+dy)
        c.lineTo(u-dx,v-dy);c.lineTo(x-dx,y-dy);c.closePath()
      }
      c.fillStyle='rgba(75,225,204,.12)'
      c.fill()
      c.beginPath()
      for(let i=0;i<=index;i++)dot(i,Math.min(w,points[i][4]*scale/meters))
      c.fillStyle='rgba(75,225,204,.16)'
      c.fill()
    }
    // Draw a separate segment across every continuous interval, never across a missing batch.
    c.beginPath()
    let segments=0
    for(let i=0;i<=index;i++){
      if(split(points[i-1],points[i])){c.moveTo(...xy[i]);segments++}
      else c.lineTo(...xy[i])
    }
    c.lineJoin=c.lineCap='round'
    c.strokeStyle='#071621'
    c.lineWidth=6
    c.stroke()
    c.strokeStyle='#58e5c9'
    c.lineWidth=3
    c.stroke()
    c.beginPath()
    for(let i=0;i<=index;i++)if(index<250 || split(points[i-1],points[i]) || split(points[i],points[i+1]))dot(i,2)
    c.fillStyle='#cdfbf4'
    c.fill()
    for(const [i,color,label] of [[0,'#89b9ff','Start'],[index,'#ffbd75',index===points.length-1?'End':'Here']]){
      c.beginPath();dot(i,6);c.fillStyle=color;c.fill()
      c.strokeStyle='#0c1a26';c.lineWidth=2;c.stroke()
      const [x,y]=xy[i]
      c.font='bold 13px system-ui';c.textAlign='center'
      const yLabel=y+(i===0?-13:23)
      c.strokeText(label,x,yLabel);c.fillText(label,x,yLabel)
    }
    const [seq,t,lat,lon,accuracy,speed,heading]=current
    let from=index
    while(from>0 && t-points[from][1]<4500 && !split(points[from-1],points[from]))from--
    const delta=xy[index].map((v,i)=>v-xy[from][i])
    const earlier=points[from], rad=Math.PI/180
    const hav=Math.sin((lat-earlier[2])*rad/2)**2+
      Math.cos(lat*rad)*Math.cos(earlier[2]*rad)*Math.sin((lon-earlier[3])*rad/2)**2
    const distance=12742000*Math.asin(Math.min(1,Math.sqrt(hav)))
    if(index>from && t-points[from][1]>=2000 && distance>Math.max(4,accuracy+points[from][4]) && (speed<0||speed>.75)){
      c.save();c.translate(...xy[index]);c.rotate(Math.atan2(delta[1],delta[0]))
      c.beginPath();c.moveTo(22,0);c.lineTo(8,-6);c.lineTo(8,6);c.closePath()
      c.fill();c.stroke();c.restore()
    }
    const bar=10**Math.floor(Math.log10(w*.28*meters/scale))
    c.fillStyle='#0a1623dd';c.fillRect(9,h-37,bar*scale/meters+24,30)
    c.fillStyle='#ecf6fa';c.textAlign='left';c.fillText(bar+' m',18,h-19)
    c.fillRect(18,h-14,bar*scale/meters,2)
    el('routeSummary').textContent=date(points[0][1])+' → '+date(points.at(-1)[1])+' · '+points.length.toLocaleString()+' fixes · '+segments+' sections shown'
    el('routeDetail').textContent=(index+1)+' / '+points.length+' · '+date(t)+' · '+lat.toFixed(6)+', '+lon.toFixed(6)+' · ±'+Math.round(accuracy*3.28084)+' ft'+(speed>=0?' · '+(speed*2.237).toFixed(1)+' mph':'')+(heading>=0?' · '+Math.round(heading)+'°':'')
  }
  function stop(){clearInterval(playback);playback=null;el('replay').textContent='Play'}
  cursor.oninput=()=>{stop();draw()}
  el('latestPoint').onclick=()=>{stop();cursor.value=cursor.max;draw()}
  el('replay').onclick=()=>{
    if(playback)return stop()
    if(cursor.value===cursor.max)cursor.value=0
    el('replay').textContent='Pause'
    draw()
    playback=setInterval(()=>{
      if(cursor.value===cursor.max)return stop()
      cursor.stepUp()
      draw()
    },200)
  }
  list.onchange=()=>{changeTrip();refresh()}
  el('zone').onclick=()=>{showZone=!showZone;el('zone').textContent=showZone?'Hide zone':'Show zone';draw()}
  el('aerial').onclick=()=>{
    imagery=!imagery
    layer.reset()
    el('aerial').textContent=imagery?'Grid only':'Load US imagery'
    if(!imagery)el('mapCredit').textContent='USGS · loading imagery shares visible tile coordinates with The National Map.'
    draw()
  }
  function download(name,value){
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([JSON.stringify(value)],{type:'application/json'}))
    link.download=name
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),30000)
  }
  el('downloadGeo').onclick=()=>{
    if(!complete||selectedTrip!==list.value||!points.length)return
    const features=[],runs=[]
    const source={device:'Pixel',source:'GPS',trip:selectedTrip}
    points.forEach(([seq,t,lat,lon,accuracy,speed,heading,elapsed],i)=>{
      if(split(points[i-1],points[i]))runs.push([])
      runs.at(-1).push([lon,lat])
      features.push({type:'Feature',geometry:{type:'Point',coordinates:[lon,lat]},
        properties:{...source,seq,stampMs:t,elapsedMs:elapsed,section:runs.length,rawSpeed:speed,rawHeading:heading,time:new Date(t).toISOString(),accuracyMeters:accuracy,speedMps:speed<0?null:speed,heading:heading<0?null:heading}})
    })
    for(const coordinates of runs)if(coordinates.length>1)features.push({type:'Feature',properties:source,geometry:{type:'LineString',coordinates}})
    download(selectedTrip+'.geojson',{type:'FeatureCollection',features})
  }
  el('saveReadings').onclick=async()=>{
    const observations=devices.value, rows=[], run=runs.value||"all"
    const {count,...scope}=selection()
    if(!observations||!count)return
    try{
      let after=0
      while(after<scope.until){
        const batch=await request({observations,after,...scope})
        if(!batch.length)throw Error('Incomplete export')
        for(const [seq,t,v,session,sampleId] of batch){
          rows.push({...JSON.parse(v),seq,stampSeconds:t,time:new Date(t*1000).toISOString(),session,sampleId})
        }
        after=batch.at(-1)[0]
      }
      if(rows.length!==count)throw Error('Incomplete export')
      download('device-'+observations+'-'+run+'.json',
               {device:observations,throughSequence:scope.until,rows})
    }catch(error){el('deviceSummary').textContent='Export failed. Retry when connected.'}
  }
  new ResizeObserver(draw).observe(canvas)
  let timer
  return visible=>{
    active=visible
    clearInterval(timer)
    if(!visible){stop();return}
    draw()
    refresh()
    timer=setInterval(refresh,3000)
  }
}
// Aerial tiles come through the local server, which keeps them on this PC. Callers paint only after opt-in.
function tileLayer(redraw){
  const tiles=new Map()
  let viewport='', generation=0
  function loadTile(tile,savedOnly=false){
    const key=tile.join('/')
    if(tiles.has(key))return
    tiles.set(key,null)
    fetch('/api',{method:'POST',headers:{'X-Key':token,'Content-Type':'application/json'},
      body:JSON.stringify({tile,savedOnly})})
      .then(r=>{if(!r.ok)throw Error();return r.blob()})
      .then(blob=>createImageBitmap(blob))
      .then(image=>{tiles.set(key,image);redraw()})
      .catch(()=>{tiles.set(key,false);redraw()})
  }
  // Returns true when part of the view has no imagery.
  function paint(ctx,width,height,scale,ox,oy){
    const z=Math.max(2,Math.min(16,Math.round(Math.log2(scale/256))))
    const size=scale/2**z, visible=[]
    for(let x=Math.max(0,Math.floor(-ox/size));x<Math.min(2**z,(width-ox)/size);x++){
      for(let y=Math.max(0,Math.floor(-oy/size));y<Math.min(2**z,(height-oy)/size);y++){
        visible.push([z,x,y])
      }
    }
    const key=JSON.stringify(visible)
    if(viewport!==key){
      viewport=key
      const version=++generation
      for(let i=0;i<visible.length;i+=128){
        request({savedTiles:visible.slice(i,i+128)}).then(saved=>{
          if(version===generation)for(const tile of saved)loadTile(tile,true)
        }).catch(()=>{if(version===generation)viewport=''})
      }
    }
    for(const tile of visible)loadTile(tile)
    // Paint cached parents first, then cached detail. Limit browser memory independently of disk.
    const layers=[]
    for(const [id,image] of tiles){
      if(!image)continue
      const [level,x,y]=id.split('/').map(Number), span=scale/2**level
      const left=ox+x*span, top=oy+y*span
      if(left<width&&top<height&&left+span>0&&top+span>0)layers.push({level,left,top,span,image,id})
    }
    for(const {left,top,span,image,id} of layers.sort((a,b)=>a.level-b.level)){
      ctx.drawImage(image,left,top,span+.5,span+.5)
      tiles.delete(id)
      tiles.set(id,image)
    }
    for(const [id,image] of tiles){
      if(tiles.size<=256)break
      if(image!==null && !layers.some(r=>r.id===id)){
        if(image)image.close()
        tiles.delete(id)
      }
    }
    return visible.some(tile=>tiles.get(tile.join('/'))===false)
  }
  function reset(){
    viewport=''
    generation++
    for(const [k,v] of tiles)if(v===false)tiles.delete(k)
  }
  return {paint,reset}
}
