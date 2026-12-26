// GPS fixes are ordered by the phone's persistent sequence, including return passes.
function routeView(tab){
  if(!routeView.instance)routeView.instance=routeLibrary()
  routeView.instance(tab==='routes')
}
function routeLibrary(){
  const canvas=el('routeCanvas'), cursor=el('cursor'), list=el('routeList'), devices=el('recordedDevice')
  let active=false, busy=false, selectedTrip='', points=[], playback, frame, showZone=true, imagery=false
  const tiles=new Map()
  const date=t=>new Date(t).toLocaleString()
  const split=(a,b)=>!a||b[0]!==a[0]+1||b[1]<=a[1]||b[1]-a[1]>12000||a[4]>60||b[4]>60
  const world=([,,lat,lon])=>[(lon+180)/360,(1-Math.asinh(Math.tan(Math.max(-85.05,Math.min(85.05,lat))*Math.PI/180))/Math.PI)/2]
  function options(select,items,empty){
    const old=select.value
    if(document.activeElement===select && select.value)return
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
      const available=placements.filter(([id])=>id===geometry)
      el('localHistory').hidden=!available.length
      if(!available.length)return
      options(sessions,available.map(([,anchor,count])=>[String(anchor),stamp(anchor)+' · '+count+' estimates']),'')
      const anchor=Number(sessions.value), key=geometry+'/'+anchor
      if(key!==measurementKey){
        estimates=[]
        measurementKey=key
        step.max=step.value=0
        plotPlacement()
      }
      const expected=available.find(r=>r[1]===anchor)?.[2]||0
      while(active && estimates.length<expected){
        const batch=await request({geometry,anchor,after:estimates.at(-1)?.[0]||0})
        if(!batch.length||geometry!==devices.value||anchor!==Number(sessions.value))break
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
  devices.onchange=()=>{sessions.replaceChildren();refresh()}
  sessions.onchange=()=>refresh()
  step.oninput=plotPlacement
  new ResizeObserver(plotPlacement).observe(el('localCanvas'))
  async function refresh(){
    if(!active||busy)return
    busy=true
    try{
      const info=await request({library:true})
      el('archiveStatus').textContent=info.failed?'Backup failed · retrying':info.backup?'Local backup · '+stamp(info.backup):'Preparing local backup'
      options(list,info.routes.map(([id,device,t])=>[id,'Pixel · '+date(t)+' · '+id.slice(-4)]),'No GPS routes yet')
      options(devices,info.devices.map(([id,count,last])=>{
        const name=data?.known[id]||data?.aliases[id]||data?.devices[id]?.name||data?.wifi[id]?.name
        return [id,(name?name+' · ':'')+id+' · '+count.toLocaleString()+' samples · '+stamp(last)]
      }),'Waiting for observations')
      el('saveReadings').disabled=!devices.value
      el('deviceSummary').textContent=info.devices.length.toLocaleString()+' device references · '+info.devices.reduce((sum,r)=>sum+r[1],0).toLocaleString()+' readings'
      placements=info.sessions
      await loadPlacement()
      if(selectedTrip!==list.value){
        stop()
        points=[]
        tiles.clear()
        selectedTrip=list.value
        cursor.max=cursor.value=0
        draw()
      }
      const total=info.routes.find(r=>r[0]===selectedTrip)?.[4]||0
      while(active&&points.length<total){
        const batch=await request({trip:selectedTrip,after:points.at(-1)?.[0]||0})
        if(!batch.length||selectedTrip!==list.value)break
        const follow=!points.length||(!playback&&+cursor.value===points.length-1)
        points.push(...batch)
        cursor.max=points.length-1
        if(follow)cursor.value=cursor.max
        draw()
      }
    }catch(error){el('archiveStatus').textContent='Archive unavailable · retrying'}
    finally{busy=false}
  }
  function draw(){
    cancelAnimationFrame(frame)
    if(active)frame=requestAnimationFrame(paint)
  }
  function background(ctx,width,height,scale,ox,oy){
    if(!imagery||!points.length)return
    const z=Math.max(2,Math.min(16,Math.round(Math.log2(scale/256))))
    const size=scale/2**z
    let missing=false
    for(let x=Math.max(0,Math.floor(-ox/size));x<Math.min(2**z,(width-ox)/size);x++){
      for(let y=Math.max(0,Math.floor(-oy/size));y<Math.min(2**z,(height-oy)/size);y++){
        const name=[z,x,y].join('/')
        if(!tiles.has(name)){
          tiles.set(name,null)
          fetch('/api',{method:'POST',headers:{'X-Key':token,'Content-Type':'application/json'},body:JSON.stringify({tile:[z,x,y]})})
            .then(r=>{if(!r.ok)throw Error();return r.blob()}).then(blob=>createImageBitmap(blob))
            .then(image=>{tiles.set(name,image);draw()})
            .catch(()=>{tiles.set(name,false);draw()})
        }
        const image=tiles.get(name)
        if(image)ctx.drawImage(image,ox+x*size,oy+y*size,size+.5,size+.5)
        if(image===false)missing=true
      }
    }
    el('mapCredit').textContent='Imagery · USGS The National Map · saved locally'+(missing?' · Some tiles unavailable':'')
  }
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
    if(!points.length){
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
    const meters=40075017*Math.cos(points[0][2]*Math.PI/180)
    const scale=Math.min((w-80)/Math.max(maxX-minX,40/meters),(h-80)/Math.max(maxY-minY,40/meters))
    const ox=w/2-scale*(minX+maxX)/2,oy=h/2-scale*(minY+maxY)/2
    const xy=coords.map(([x,y])=>[x*scale+ox,y*scale+oy])
    background(c,w,h,scale,ox,oy)
    const dot=(i,r)=>{c.moveTo(xy[i][0]+r,xy[i][1]);c.arc(...xy[i],r,0,Math.PI*2)}
    if(showZone){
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
    for(let i=0;i<=index;i++)dot(i,1.9)
    c.fillStyle='#cdfbf4'
    c.fill()
    for(const [i,color,label] of [[0,'#89b9ff','Start'],[index,'#ffbd75',index===points.length-1?'Last':'Here']]){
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
    const distance=Math.hypot(...delta)*meters/scale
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
  list.onchange=()=>{stop();refresh()}
  el('zone').onclick=()=>{showZone=!showZone;el('zone').textContent=showZone?'Hide zone':'Show zone';draw()}
  el('aerial').onclick=()=>{
    imagery=!imagery
    el('aerial').textContent=imagery?'Grid only':'Load US imagery'
    for(const [k,v] of tiles)if(v===false)tiles.delete(k)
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
    const features=[],runs=[]
    points.forEach(([seq,t,lat,lon,accuracy,speed,heading],i)=>{
      if(split(points[i-1],points[i]))runs.push([])
      runs.at(-1).push([lon,lat])
      features.push({type:'Feature',geometry:{type:'Point',coordinates:[lon,lat]},
        properties:{seq,time:new Date(t).toISOString(),accuracyMeters:accuracy,speedMps:speed<0?null:speed,heading:heading<0?null:heading}})
    })
    for(const coordinates of runs)if(coordinates.length>1)features.push({type:'Feature',properties:{device:'Pixel'},geometry:{type:'LineString',coordinates}})
    download(selectedTrip+'.geojson',{type:'FeatureCollection',features})
  }
  el('saveReadings').onclick=async()=>{
    const observations=devices.value, rows=[]
    if(!observations)return
    try{
      let after=0
      do{
        const batch=await request({observations,after})
        for(const [seq,t,v] of batch)rows.push({seq,time:new Date(t*1000).toISOString(),...JSON.parse(v)})
        if(batch.length<5000)break
        after=batch.at(-1)[0]
      }while(true)
      download('device-'+observations+'.json',{device:observations,rows})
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
