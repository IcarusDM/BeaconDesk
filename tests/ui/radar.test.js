// Synthetic data only. Runs the real routes.js and signals.js against a fake DOM, server and browser.
const assert=require('assert/strict')
const fs=require('fs')
const path=require('path')
const vm=require('vm')

// check.py copies the scripts beside this file. From the repository they are two levels up.
const read=name=>{
  const beside=path.join(__dirname,name)
  return fs.readFileSync(fs.existsSync(beside)?beside:path.join(__dirname,'..','..',name),'utf8')
}
const sources=[read('signals.js'),read('routes.js')]
const flush=async()=>{for(let i=0;i<20;i++)await new Promise(setImmediate)}
const copy=v=>v===undefined?v:JSON.parse(JSON.stringify(v))
const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const W=600,H=400

function element(id,ops){
  return {
    id,value:'',checked:id==='sweepLive',hidden:false,disabled:false,textContent:'',innerHTML:'',selectedIndex:0,
    clientWidth:W,clientHeight:H,attributes:{},
    setAttribute(k,v){this.attributes[k]=String(v)},
    getBoundingClientRect:()=>({left:0,top:0,width:W,height:H}),
    setPointerCapture(){},
    focus(){},
    querySelectorAll:()=>[],
    getContext(){
      return new Proxy({measureText:t=>({width:String(t).length*7})},{
        get:(o,k)=>k in o?o[k]:(...args)=>{ops.push([k,...args])},
        set:(o,k,v)=>{o[k]=v;ops.push(['set',k,v]);return true}
      })
    }
  }
}

const HOME={lat:40,lon:-100}
const area=(id,extra={})=>({id,kind:'ble',label:'synthetic '+id,lat:40,lon:-100,radiusM:50,samples:9,lastSeen:1000,live:true,own:false,...extra})
const loose=(id,extra={})=>({id,kind:'wifi',label:'synthetic '+id,rssi:-60,lastSeen:1000,reason:'No located readings',...extra})
const radar=(extra={})=>({generated:1000,home:{...HOME},areas:[],unplaced:[],...extra})

function app({reply=radar(),stored={},server}={}){
  const nodes={},ops=[],log=[],tiles=[],timers=new Map(),geo=[]
  let frame,nextTimer=0
  const el=id=>nodes[id]||(nodes[id]=element(id,ops))
  const state={reply}
  const context={
    el,esc,token:'synthetic',data:{known:{}},clock:t=>'c'+t,stamp:t=>'t'+t,
    window:{devicePixelRatio:1},devicePixelRatio:1,
    document:{hidden:false,activeElement:null,addEventListener(){}},
    localStorage:{getItem:k=>stored[k]??null,setItem:(k,v)=>{stored[k]=String(v)},removeItem:k=>{delete stored[k]}},
    navigator:{geolocation:{getCurrentPosition:(ok,fail)=>geo.push({ok,fail})}},
    request(payload){
      const sent=copy(payload)
      log.push(sent)
      if(server){const own=server(sent);if(own!==undefined)return own}
      if(sent.radar)return Promise.resolve(copy(state.reply))
      if('setHome' in sent){state.reply.home=sent.setHome;return Promise.resolve({home:copy(sent.setHome)})}
      if(sent.savedTiles)return Promise.resolve([])
      throw Error('unexpected request')
    },
    fetch:(url,options)=>{tiles.push(JSON.parse(options.body));return Promise.reject(Error('offline'))},
    createImageBitmap:()=>Promise.resolve({close(){}}),
    requestAnimationFrame:f=>{frame=f;return 1},cancelAnimationFrame:()=>{frame=null},
    ResizeObserver:class{observe(){}},
    setInterval:(f,ms)=>{timers.set(++nextTimer,{f,ms});return nextTimer},
    clearInterval:id=>{timers.delete(id)}
  }
  vm.createContext(context)
  for(const source of sources)vm.runInContext(source,context)
  const api={
    context,el,ops,log,tiles,timers,geo,stored,state,
    async open(){context.radarView('radar');await flush();api.paint()},
    paint(){const f=frame;frame=null;ops.length=0;if(f)f()},
    async tick(){for(const t of [...timers.values()])t.f();await flush();api.paint()},
    async click(dataset){
      const target={dataset,closest:()=>target}
      api.stopped=false
      el('radarView').onclick({target,stopPropagation(){api.stopped=true}})
      await flush();api.paint()
    },
    async tap(x,y){
      const at={pointerId:1,clientX:x,clientY:y,preventDefault(){}}
      el('sweepCanvas').onpointerdown(at)
      el('sweepCanvas').onpointerup(at)
      await flush();api.paint()
    },
    arcs:()=>ops.filter(o=>o[0]==='arc').map(([,x,y,r,a,b])=>({x,y,r,full:Math.abs(b-a-2*Math.PI)<1e-9})),
    view:()=>context.radarView.instance.view(),
    polls:()=>log.filter(p=>p.radar).length
  }
  return api
}

const mercator=(lat,lon)=>[(lon+180)/360,(1-Math.asinh(Math.tan(lat*Math.PI/180))/Math.PI)/2]
const pixels=(api,metres,lat)=>metres*api.view().scale/(40075016.686*Math.cos(lat*Math.PI/180))
const text=api=>api.ops.filter(o=>o[0]==='fillText').map(o=>o[1])

const tests={
  async 'no imagery or location is requested until clicked, and the imagery choice is remembered'(){
    const stored={},first=app({stored,reply:radar({areas:[area('a')]})})
    await first.open()
    assert.equal(first.tiles.length+first.log.filter(p=>p.savedTiles).length,0)
    assert.equal(first.geo.length,0)
    assert.match(first.el('sweepCredit').textContent,/shares visible tile coordinates with The National Map/)
    first.el('sweepAerial').onclick()
    first.paint();await flush()
    assert(first.tiles.length>0&&first.tiles.every(t=>t.tile.length===3&&t.savedOnly===false))
    assert(first.log.some(p=>p.savedTiles))
    assert.match(first.el('sweepCredit').textContent,/USGS The National Map/)
    const again=app({stored,reply:radar({areas:[area('a')]})})
    await again.open();await flush()
    assert(again.tiles.length>0,'remembered choice was not used')
    again.el('sweepAerial').onclick()
    const off=app({stored,reply:radar()})
    await off.open();await flush()
    assert.equal(off.tiles.length,0)
  },
  async 'estimate circles are drawn to scale with no centre dot and are labelled estimates'(){
    const api=app({reply:radar({areas:[area('a',{radiusM:40}),area('b',{radiusM:80,lat:40.001})]})})
    await api.open()
    const arcs=api.arcs()
    for(const [radius,lat] of [[40,40],[80,40.001]]){
      const want=pixels(api,radius,lat)
      assert(want>10,'fit should show the circle larger than the minimum')
      assert(arcs.some(a=>a.full&&Math.abs(a.r-want)<1e-6),'no circle of '+radius+' m')
    }
    assert(arcs.every(a=>a.r>=10),'a dot was drawn')
    assert(text(api).some(t=>t.includes('synthetic a')&&t.includes('est.')&&t.includes('40 m')))
    api.el('sweepZoomIn').onclick();api.paint()
    assert(api.arcs().some(a=>Math.abs(a.r-pixels(api,40,40))<1e-6))
  },
  async 'unplaced devices only appear as whole rings around home, never at an angle'(){
    const one=app({reply:radar({unplaced:[loose('u0')]})})
    await one.open()
    const many=app({reply:radar({unplaced:Array.from({length:300},(_,i)=>loose('u'+i,{rssi:-40-(i%50)}))})})
    await many.open()
    assert.equal(many.arcs().length,one.arcs().length,'drawing grew with the number of unplaced devices')
    const [hx,hy]=mercator(HOME.lat,HOME.lon),v=many.view()
    const home=[W/2+(hx-v.cx)*v.scale,H/2+(hy-v.cy)*v.scale]
    assert(many.arcs().length>=3)
    for(const a of many.arcs()){
      assert(a.full,'a partial ring implies direction')
      assert(Math.abs(a.x-home[0])<1e-6&&Math.abs(a.y-home[1])<1e-6,'a mark was placed away from home')
    }
    assert(text(many).some(t=>/not to scale/i.test(t)))
    const rings=many.arcs().map(a=>a.r)
    many.el('sweepZoomIn').onclick();many.paint()
    assert.deepEqual(many.arcs().map(a=>a.r),rings,'signal rings must not look like distances')
    await many.click({radarKey:'wifi/u0'})
    const widest=many.ops.reduce((s,o)=>{
      if(o[0]==='set'&&o[1]==='lineWidth')s.width=o[2]
      if(o[0]==='arc')s.arcs.push([s.width,o[3]])
      return s
    },{width:1,arcs:[]}).arcs.sort((a,b)=>b[0]-a[0])[0]
    assert(widest[0]>=4,'selected ring is not highlighted')
    assert.equal(widest[1],rings[0],'u0 at -40 dBm belongs to the strong ring')
    assert.match(many.el('sweepDetails').innerHTML,/Direction and distance are unknown/)
    assert(many.arcs().every(a=>a.full&&Math.abs(a.x-home[0])<1e-6))
  },
  async 'a missing signal reading stays in the list without a ring'(){
    const api=app({reply:radar({unplaced:[loose('quiet',{kind:'lan',rssi:null})]})})
    await api.open()
    assert.equal(api.arcs().length,0)
    assert.match(api.el('sweepUnplaced').innerHTML,/synthetic quiet/)
    await api.click({radarKey:'lan/quiet'})
    assert.equal(api.arcs().length,0)
    assert.match(api.el('sweepDetails').innerHTML,/No signal reading/)
  },
  async 'broadcast names are escaped everywhere'(){
    const bad='<img src=x onerror=alert(1)>"\u202e'
    const api=app({reply:radar({areas:[area('a',{label:bad,kind:bad})],unplaced:[loose(bad,{label:bad,reason:bad})]})})
    await api.open()
    const safe=bad.replace('\u202e','')
    await api.click({radarKey:'wifi/'+safe})
    for(const id of ['sweepPlaced','sweepUnplaced','sweepDetails','sweepKinds']){
      const html=api.el(id).innerHTML
      assert(!html.includes('<img')&&!html.includes('\u202e'),id+' is not escaped')
    }
    assert.match(api.el('sweepDetails').innerHTML,/&lt;img/)
    await api.click({radarKey:safe+'/a'})
    assert.match(api.el('sweepDetails').innerHTML,/Estimated area/)
    assert(!api.el('sweepDetails').innerHTML.includes('<img'))
    assert(text(api).every(t=>!t.includes('\u202e')))
  },
  async 'every source has a filter, unknown kinds show as other, and live and ownership filters work'(){
    const api=app({reply:radar({areas:[area('mine',{own:true,kind:'wifi'}),area('old',{live:false}),
      area('drone',{kind:'remoteid'}),area('odd',{kind:'zigbee'}),area('cell',{kind:'cellular'})],
      unplaced:[loose('net'),loose('tag',{kind:'ble'}),loose('box',{kind:'lan'}),loose('new',{kind:'sonar'})]})})
    await api.open()
    const shown=()=>api.el('sweepPlaced').innerHTML+api.el('sweepUnplaced').innerHTML
    for(const name of ['Wi-Fi','Bluetooth','LAN','Remote ID','Cellular','Other'])assert(api.el('sweepKinds').innerHTML.includes(name),'no filter for '+name)
    for(const id of ['mine','drone','odd','cell','net','tag','box','new'])assert(shown().includes('synthetic '+id),id+' was dropped')
    assert(!shown().includes('synthetic old'),'live only is the default')
    api.el('sweepLive').checked=false;api.el('sweepLive').onchange();api.paint()
    assert(shown().includes('synthetic old'))
    await api.click({radarKind:'other'})
    assert(!shown().includes('synthetic odd')&&!shown().includes('synthetic new'))
    assert(shown().includes('synthetic drone'))
    await api.click({radarKind:'other'})
    api.el('sweepOwn').selectedIndex=1;api.el('sweepOwn').onchange();api.paint()
    assert(shown().includes('synthetic mine')&&!shown().includes('synthetic drone'))
    api.el('sweepOwn').selectedIndex=2;api.el('sweepOwn').onchange();api.paint()
    assert(!shown().includes('synthetic mine')&&shown().includes('synthetic drone'))
  },
  async 'thousands of entries are paged and can all be reached'(){
    const api=app({reply:radar({unplaced:Array.from({length:2000},(_,i)=>loose('n'+String(i).padStart(4,'0'))),
      areas:Array.from({length:500},(_,i)=>area('p'+i))})})
    await api.open()
    const rows=id=>api.el(id).innerHTML.split('data-radar-key=').length-1
    assert.equal(rows('sweepUnplaced'),50)
    assert.equal(rows('sweepPlaced'),50)
    assert(text(api).length<=45,'labels are not capped')
    for(let i=0;i<60;i++)await api.click({radarPage:'unplaced:1'})
    assert(api.el('sweepUnplaced').innerHTML.includes('synthetic n1999'))
  },
  async 'polling runs only while the radar is visible and the page is not hidden'(){
    const api=app()
    assert.equal(api.polls(),0)
    await api.open()
    assert.equal(api.polls(),1)
    assert.equal(api.timers.size,1)
    assert([...api.timers.values()][0].ms>=3000)
    api.context.document.hidden=true
    await api.tick()
    assert.equal(api.polls(),1)
    api.context.document.hidden=false
    await api.tick()
    assert.equal(api.polls(),2)
    api.context.radarView('live')
    assert.equal(api.timers.size,0)
    await api.tick()
    assert.equal(api.polls(),2)
  },
  async 'an older server or a failed request is reported and keeps what was shown'(){
    let mode='old'
    const api=app({reply:radar({areas:[area('kept')]}),server:()=>
      mode==='old'?Promise.resolve({devices:{},wifi:{}}):mode==='error'?Promise.reject(Error('Request failed')):undefined})
    await api.open()
    assert.match(api.el('sweepStatus').textContent,/not available/i)
    mode='ok'
    api.context.radarView('live');await api.open()
    assert(api.el('sweepPlaced').innerHTML.includes('synthetic kept'))
    mode='error'
    await api.tick()
    assert.match(api.el('sweepStatus').textContent,/failed/i)
    assert(api.el('sweepPlaced').innerHTML.includes('synthetic kept'))
    mode='old'
    api.el('homeLat').value='41';api.el('homeLon').value='-101'
    api.el('homeForm').onsubmit({preventDefault(){}})
    await flush()
    assert.match(api.el('homeMessage').textContent,/not saved/i)
  },
  async 'home can be typed, located on request, adjusted on the map and cleared'(){
    const api=app({reply:radar({home:null})})
    await api.open()
    assert.equal(api.el('sweepAdjust').disabled,true)
    assert.equal(api.arcs().length,0)
    const submit=async(lat,lon)=>{
      api.el('homeLat').value=lat;api.el('homeLon').value=lon
      api.el('homeForm').onsubmit({preventDefault(){}})
      await flush();api.paint()
    }
    const sent=()=>api.log.filter(p=>'setHome' in p).map(p=>p.setHome)
    for(const [lat,lon] of [['',''],['91','0'],['0','181'],['x','1']])await submit(lat,lon)
    assert.deepEqual(sent(),[])
    await submit('40','-100')
    assert.deepEqual(sent(),[HOME])
    assert.equal(api.geo.length,0)
    api.el('homeLocate').onclick()
    assert.equal(api.geo.length,1)
    api.geo[0].ok({coords:{latitude:40.5,longitude:-100.5,accuracy:80}})
    await flush();api.paint()
    assert.deepEqual(sent().at(-1),{lat:40.5,lon:-100.5})
    assert.equal(api.el('sweepAdjust').disabled,true,'adjusting needs imagery')
    api.el('sweepAerial').onclick();api.paint();await flush()
    assert.equal(api.el('sweepAdjust').disabled,false)
    api.el('sweepAdjust').onclick()
    const v=api.view()
    await api.tap(W/2+100,H/2-50)
    const [x,y]=mercator(sent().at(-1).lat,sent().at(-1).lon)
    assert(Math.abs(x-(v.cx+100/v.scale))<1e-9&&Math.abs(y-(v.cy-50/v.scale))<1e-9)
    const count=sent().length
    await api.tap(W/2,H/2)
    assert.equal(sent().length,count,'one click moves home once')
    api.el('homeClear').onclick();await flush()
    assert.equal(sent().at(-1),null)
  },
  async 'a poll that started before home was saved cannot undo it'(){
    let release,hold=false
    const api=app({reply:radar({home:null}),server:p=>{
      if(p.radar&&hold){hold=false;return new Promise(done=>release=()=>done(radar({home:null})))}
    }})
    await api.open()
    hold=true
    await api.tick()
    api.el('homeLat').value='40';api.el('homeLon').value='-100'
    api.el('homeForm').onsubmit({preventDefault(){}})
    await flush()
    release();await flush()
    assert.match(api.el('homeState').textContent,/40\.00000/)
  },
  async 'a late browser location never replaces a newer choice or a closed view'(){
    const located={coords:{latitude:45,longitude:-90,accuracy:20}}
    const newer={
      async typed(api){
        api.el('homeLat').value='40';api.el('homeLon').value='-100'
        api.el('homeForm').onsubmit({preventDefault(){}})
      },
      async cleared(api){api.el('homeClear').onclick()},
      async left(api){api.context.radarView('live')}
    }
    for(const [name,act] of Object.entries(newer)){
      const api=app()
      await api.open()
      api.el('homeLocate').onclick()
      await act(api);await flush()
      api.geo[0].ok(located);await flush()
      assert(!api.log.some(p=>p.setHome?.lat===45),'late location saved after home was '+name)
    }
  },
  async 'an older home reply cannot replace a newer one'(){
    const release=[]
    const api=app({server:p=>'setHome' in p?new Promise(done=>release.push(()=>done({home:p.setHome}))):undefined})
    await api.open()
    for(const lat of ['41','42']){
      api.el('homeLat').value=lat;api.el('homeLon').value='-100'
      api.el('homeForm').onsubmit({preventDefault(){}})
    }
    release[1]();await flush()
    release[0]();await flush()
    assert.match(api.el('homeState').textContent,/42\.00000/)
  },
  async 'radar buttons do not reach the dashboard click handler'(){
    const api=app({reply:radar({areas:[area('a')]})})
    await api.open()
    for(const dataset of [{radarKey:'ble/a'},{radarKind:'ble'},{radarPage:'placed:1'}]){
      await api.click(dataset)
      assert(api.stopped,'click was passed on after its button was rebuilt')
    }
  },
  async 'a tiny radius is never shown as a pinpoint'(){
    const api=app({reply:radar({areas:[area('a',{radiusM:.2})]})})
    await api.open()
    await api.tap(W/2,H/2)
    assert(api.arcs().some(a=>a.full&&Math.abs(a.r-pixels(api,10,40))<1e-6))
    assert(text(api).some(t=>t.includes('±10 m')))
    assert(!api.el('sweepDetails').innerHTML.includes(' 0 m'))
  },
  async 'only the main button moves home, and an empty map lets the page scroll'(){
    const api=app()
    await api.open()
    api.el('sweepAerial').onclick();api.paint()
    api.el('sweepAdjust').onclick()
    const at={pointerId:1,button:2,clientX:10,clientY:10}
    api.el('sweepCanvas').onpointerdown(at);api.el('sweepCanvas').onpointerup(at);await flush()
    assert(!api.log.some(p=>'setHome' in p))
    const empty=app({reply:radar({home:null})})
    await empty.open()
    let blocked=false
    empty.el('sweepCanvas').onwheel({deltaY:1,clientX:0,clientY:0,preventDefault(){blocked=true}})
    assert.equal(blocked,false)
  },
  async 'selecting a circle on the map shows its details'(){
    const api=app({reply:radar({areas:[area('a',{radiusM:60})]})})
    await api.open()
    await api.tap(W/2,H/2)
    assert.match(api.el('sweepDetails').innerHTML,/synthetic a/)
    assert.match(api.el('sweepDetails').innerHTML,/Estimated area/)
  }
}

;(async()=>{
  const failed=[]
  for(const [name,test] of Object.entries(tests)){
    try{await test();console.log('ok - '+name)}
    catch(error){failed.push(name);console.log('not ok - '+name+'\n'+error.message)}
  }
  if(failed.length){console.log(failed.length+' radar cases failed');process.exit(1)}
  console.log(Object.keys(tests).length+' radar cases passed')
})()
