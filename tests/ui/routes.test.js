// Synthetic data only. Runs the real routes.js against a fake DOM and a fake archive.
const assert=require('assert/strict')
const fs=require('fs')
const path=require('path')
const vm=require('vm')

// check.py copies routes.js beside this file. From the repository it is two levels up.
const beside=path.join(__dirname,'routes.js')
const source=fs.readFileSync(fs.existsSync(beside)?beside:path.join(__dirname,'..','..','routes.js'),'utf8')

const flush=async()=>{for(let i=0;i<20;i++)await new Promise(setImmediate)}
const copy=v=>v===undefined?v:JSON.parse(JSON.stringify(v))

function element(id,ops){
  let value='', max='100', items=null, text=''
  const clamp=v=>String(Math.max(0,Math.min(+max,Math.round(+v))))
  const range=['routeCursor','cursor','sampleStep','localStep'].includes(id)
  const node={
    id,hidden:false,disabled:false,texts:[],clientWidth:400,clientHeight:300,
    get value(){return value},
    set value(v){
      if(items)value=items.some(o=>o.value===String(v))?String(v):''
      else value=range?clamp(v):String(v)
    },
    get max(){return max},
    set max(v){max=String(v);if(range&&value!=='')value=clamp(value)},
    get textContent(){return text},
    set textContent(v){text=String(v);node.texts.push(text)},
    replaceChildren(...next){items=next;value=next[0]?.value??''},
    stepUp(){node.value=+value+1},
    getContext(){
      return new Proxy({},{
        get:(o,k)=>k in o?o[k]:(...args)=>{ops.push([id,k,...args])},
        set:(o,k,v)=>{o[k]=v;return true}
      })
    }
  }
  if(range)value='0'
  return node
}

// Mirrors the library.py query contract with a two-row page to force pagination.
function archive(db){
  const page=2
  return payload=>{
    if(payload.savedTiles)return []
    if(payload.library)return {
      routes:Object.entries(db.trips).map(([id,rows])=>
        [id,'synthetic',rows[0][1],rows.at(-1)[1],rows.length,Math.max(...rows.map(r=>r[0]))]),
      sessions:db.sessions,backup:1,failed:false,
      devices:Object.keys(db.readings).map(id=>[id,db.readings[id].length,1])}
    if('trip' in payload)return db.trips[payload.trip]
      .filter(r=>r[0]>payload.after&&r[0]<=payload.until).slice(0,page)
    if('geometry' in payload)return db.estimates[payload.geometry+'/'+payload.placementRun]
      .filter(r=>r[4]>payload.after).slice(0,page)
    if('historyFor' in payload){
      const runs=new Map()
      for(const [seq,t,,session] of db.readings[payload.historyFor]){
        const r=runs.get(session)||[session,t,t,0,seq]
        r[2]=t;r[3]++;r[4]=seq
        runs.set(session,r)
      }
      return [...runs.values()].sort((a,b)=>b[4]-a[4])
    }
    const rows=db.readings[payload.observations].filter(r=>
      r[0]>(payload.after??0)&&r[0]<=payload.until&&(!('session' in payload)||r[3]===payload.session))
    return 'readingIndex' in payload?rows.slice(payload.readingIndex,payload.readingIndex+1):rows.slice(0,page)
  }
}

async function start(db,known={}){
  const nodes={}, ops=[], log=[], downloads=[], holds=[], tiles=[]
  const el=id=>nodes[id]||(nodes[id]=element(id,ops))
  const answer=archive(db)
  let timer, painter
  const context={
    el,data:{known},stamp:t=>'t'+t,token:'synthetic',
    fetch:(url,options)=>{tiles.push(JSON.parse(options.body));return Promise.reject(Error('offline'))},
    request(payload){
      const sent=copy(payload)
      log.push(sent)
      const result=copy(answer(sent))
      const hold=holds.find(h=>!h.taken&&h.match(sent))
      if(!hold)return Promise.resolve(result)
      hold.taken=true
      return hold.gate.then(()=>result)
    },
    document:{activeElement:null,createElement:()=>{
      const link={click(){downloads.push({name:link.download,value:JSON.parse(context.blob)})}}
      return link
    }},
    window:{devicePixelRatio:1},devicePixelRatio:1,
    Option:function(label,value){return {label,value:String(value)}},
    ResizeObserver:class{observe(){}},
    Blob:class{constructor(parts){context.blob=parts.join('')}},
    URL:{createObjectURL:()=>'blob:synthetic',revokeObjectURL(){}},
    requestAnimationFrame:f=>{painter=f;return 1},cancelAnimationFrame(){painter=null},
    setInterval:f=>{timer=f;return 1},clearInterval(){},setTimeout(){}
  }
  vm.createContext(context)
  vm.runInContext(source,context)
  context.routeView('routes')
  await flush()
  return {
    el,ops,log,downloads,tiles,
    hold(match){
      let release
      const h={match,gate:new Promise(done=>release=done)}
      holds.push(h)
      return {get taken(){return h.taken},release}
    },
    tick:()=>timer(),
    paint(){const f=painter;painter=null;if(f)f()},
    async choose(id,value){
      el(id).value=value
      assert.equal(el(id).value,value,'option missing: '+id+' '+value)
      el(id).onchange()
      await flush()
    }
  }
}

// [seq,stamp,lat,lon,accuracy,speed,heading,elapsed]
const fix=(seq,stamp,lat=1,accuracy=5)=>[seq,stamp,lat+seq/1e5,2,accuracy,1,90,stamp]
// [seq,stamp,reading,session,sample_id]
const reading=(seq,session,device)=>[seq,seq,JSON.stringify({source:'synthetic',owner:device}),session,device+seq]
const world=()=>({
  trips:{
    // Phone order with a missing seq, a long pause and one unreliable fix.
    tripA:[fix(1,1000),fix(2,2000),fix(4,3000),fix(5,4000),fix(6,30000),fix(7,31000),fix(8,32000,1,80),fix(9,33000)],
    tripB:[fix(1,1000,50),fix(2,2000,50),fix(3,3000,50)]
  },
  readings:{
    'dev-a':[reading(1,null,'dev-a'),reading(2,null,'dev-a'),reading(3,'run-one','dev-a'),reading(5,'run-one','dev-a'),reading(7,'run-one','dev-a')],
    'dev-b':[reading(4,'run-two','dev-b'),reading(6,'run-two','dev-b'),reading(8,'run-two','dev-b')]
  },
  sessions:[],estimates:{}
})

const seqs=geo=>geo.features.filter(f=>f.geometry.type==='Point').map(f=>f.properties.seq)
const tripPage=(trip,after)=>p=>p.trip===trip&&p.after===after

const tests={
  async 'delayed A page is dropped after A, B, A and the export is only A'(){
    const app=await start(world())
    await app.choose('routeList','tripB')
    const slow=app.hold(tripPage('tripA',2))
    await app.choose('routeList','tripA')
    assert(slow.taken)
    app.paint()
    assert.equal(app.el('downloadGeo').disabled,true)
    app.el('downloadGeo').onclick()
    assert.equal(app.downloads.length,0,'incomplete trip must not export')
    await app.choose('routeList','tripB')
    await app.choose('routeList','tripA')
    slow.release()
    await flush()
    app.el('downloadGeo').onclick()
    const [{name,value}]=app.downloads
    assert.equal(name,'tripA.geojson')
    assert.deepEqual(seqs(value),[1,2,4,5,6,7,8,9])
    assert(value.features.every(f=>f.properties.trip==='tripA'))
    assert.deepEqual(value.features.filter(f=>f.geometry.type==='Point').map(f=>f.properties.section),[1,1,2,2,3,3,4,5])
    assert.deepEqual(value.features.filter(f=>f.geometry.type==='LineString').map(f=>f.geometry.coordinates.length),[2,2,2])
  },
  async 'trip pages stop at the snapshot and a late fix behind the tail rebuilds in order'(){
    const db=world(), app=await start(db)
    db.trips.tripA.splice(2,1)
    await app.choose('routeList','tripB')
    const slow=app.hold(tripPage('tripA',2))
    app.log.length=0
    await app.choose('routeList','tripA')
    db.trips.tripA.push(fix(10,34000))
    slow.release()
    await flush()
    assert(app.log.filter(p=>p.trip==='tripA').every(p=>p.until===9))
    app.el('downloadGeo').onclick()
    assert.deepEqual(seqs(app.downloads.at(-1).value),[1,2,5,6,7,8,9])
    db.trips.tripA.splice(2,0,fix(4,3000))
    app.tick()
    await flush()
    app.el('downloadGeo').onclick()
    assert.deepEqual(seqs(app.downloads.at(-1).value),[1,2,4,5,6,7,8,9,10])
  },
  async 'a fix selected while a page is in flight stays selected'(){
    const db=world(), app=await start(db)
    await app.choose('routeList','tripA')
    assert.equal(app.el('cursor').value,'7')
    db.trips.tripA.push(fix(10,34000))
    const slow=app.hold(tripPage('tripA',9))
    app.tick()
    await flush()
    assert(slow.taken)
    app.el('cursor').value=2
    slow.release()
    await flush()
    assert.equal(app.el('cursor').max,'8')
    assert.equal(app.el('cursor').value,'2')
  },
  async 'device export keeps its own name, session and rows across A, B, A'(){
    const app=await start(world())
    await app.choose('recordedDevice','dev-a')
    for(const [run,expected,session] of [['run-one',[3,5,7],'run-one'],['legacy',[1,2],null],['',[1,2,3,5,7],undefined]]){
      app.el('recordingRun').value=run
      app.log.length=0
      const slow=app.hold(p=>p.observations==='dev-a'&&p.after===0&&!('readingIndex' in p))
      const saving=app.el('saveReadings').onclick()
      await app.choose('recordedDevice','dev-b')
      await app.choose('recordedDevice','dev-a')
      await app.choose('recordedDevice','dev-b')
      slow.release()
      await saving
      const {name,value}=app.downloads.at(-1)
      assert.equal(name,'device-dev-a-'+(run||'all')+'.json')
      assert.equal(value.device,'dev-a')
      assert.equal(value.throughSequence,expected.at(-1))
      assert.deepEqual(value.rows.map(r=>r.seq),expected)
      assert(value.rows.every(r=>r.owner==='dev-a'&&r.sampleId==='dev-a'+r.seq))
      const pages=app.log.filter(p=>p.observations==='dev-a'&&!('readingIndex' in p))
      assert(pages.every(p=>p.session===session&&('session' in p)===(session!==undefined)))
      await app.choose('recordedDevice','dev-a')
    }
  },
  async 'a device switched by the name filter cannot use the previous device snapshot'(){
    const known={'dev-a':'porch'}, app=await start(world(),known)
    app.el('findDevice').value='porch'
    app.el('findDevice').oninput()
    await flush()
    assert.equal(app.el('recordedDevice').value,'dev-a')
    assert.equal(app.el('saveReadings').disabled,false)
    delete known['dev-a']
    known['dev-b']='porch'
    const slow=app.hold(p=>p.historyFor==='dev-b')
    app.tick()
    await flush()
    assert(slow.taken)
    assert.equal(app.el('recordedDevice').value,'dev-b')
    assert.equal(app.el('saveReadings').disabled,true)
    app.log.length=0
    await app.el('saveReadings').onclick()
    assert.equal(app.log.length,0,'export used the previous device snapshot')
    slow.release()
    await flush()
    await app.el('saveReadings').onclick()
    assert.equal(app.downloads.at(-1).value.device,'dev-b')
    assert.deepEqual(app.downloads.at(-1).value.rows.map(r=>r.seq),[4,6,8])
  },
  async 'delayed history for device A is not applied after selecting B'(){
    const app=await start(world())
    const slowA=app.hold(p=>p.historyFor==='dev-a')
    app.tick()
    await flush()
    assert(slowA.taken)
    await app.choose('recordedDevice','dev-b')
    const slowB=app.hold(p=>p.historyFor==='dev-b')
    slowA.release()
    await flush()
    assert(slowB.taken)
    assert.equal(app.el('saveReadings').disabled,true)
    app.log.length=0
    await app.el('saveReadings').onclick()
    assert.equal(app.log.length,0,'export used the previous device history')
    slowB.release()
    await flush()
    await app.el('saveReadings').onclick()
    assert.deepEqual(app.downloads.at(-1).value.rows.map(r=>r.seq),[4,6,8])
  },
  async 'a later late fix cannot stand in for a missing one and enable a short export'(){
    const db=world()
    db.trips.tripA.splice(2,1)
    const app=await start(db)
    await app.choose('routeList','tripA')
    // Seq 4 lands behind the tail before the snapshot. Seq 10 lands after it, ahead of the tail read.
    db.trips.tripA.splice(2,0,fix(4,3000))
    db.trips.tripA.push(fix(11,35000))
    const slow=app.hold(p=>p.library)
    app.tick()
    await flush()
    assert(slow.taken)
    db.trips.tripA.splice(db.trips.tripA.length-1,0,fix(10,34000))
    slow.release()
    await flush()
    app.paint()
    app.el('downloadGeo').onclick()
    assert.deepEqual(app.downloads.map(d=>seqs(d.value)),[],'short trip exported as complete')
    assert.equal(app.el('downloadGeo').disabled,true)
    app.tick()
    await flush()
    app.el('downloadGeo').onclick()
    assert.deepEqual(seqs(app.downloads.at(-1).value),[1,2,4,5,6,7,8,9,10,11])
  },
  async 'an appended tail stays unexportable until its count is confirmed for the same trip'(){
    const db=world(), app=await start(db)
    await app.choose('routeList','tripA')
    db.trips.tripA.push(fix(10,34000))
    let confirm
    const page=app.hold(p=>{
      if(p.trip!=='tripA'||p.after!==9)return false
      confirm=app.hold(q=>q.library)
      return true
    })
    app.tick()
    await flush()
    page.release()
    await flush()
    assert(confirm.taken,'appended tail was not confirmed')
    app.el('downloadGeo').onclick()
    assert.equal(app.downloads.length,0,'unconfirmed trip must not export')
    await app.choose('routeList','tripB')
    confirm.release()
    await flush()
    app.el('downloadGeo').onclick()
    assert.deepEqual(app.downloads.map(d=>[d.name,seqs(d.value)]),[['tripB.geojson',[1,2,3]]])
  },
  async 'route map tiles are requested only while imagery is loaded'(){
    const app=await start(world())
    await app.choose('routeList','tripA')
    app.paint()
    assert.equal(app.tiles.length,0)
    app.el('aerial').onclick();app.paint();await flush()
    const loaded=app.tiles.length
    assert(loaded>0&&app.log.some(p=>p.savedTiles))
    app.el('aerial').onclick();app.paint();await flush()
    assert.equal(app.tiles.length,loaded)
  },
  async 'both mirrored BLE paths are drawn and split at gaps'(){
    const db=world()
    db.sessions=[['dev-a',100,3,'run-one']]
    // [stamp,x,abs_y,gap,seq]
    db.estimates={'dev-a/run-one':[[101,1,3,10,1],[102,2,4,10,2],[120,3,5,10,3]]}
    const app=await start(db)
    app.ops.length=0
    app.tick()
    await flush()
    app.el('localStep').oninput()
    app.ops.length=0
    app.el('localStep').oninput()
    const path=app.ops.filter(([id,k])=>id==='localCanvas'&&(k==='moveTo'||k==='lineTo')).slice(2)
    assert.deepEqual(path.map(o=>o[1]),['moveTo','lineTo','moveTo','moveTo','lineTo','moveTo'])
    for(let i=0;i<3;i++){
      assert.equal(path[i][2],path[i+3][2])
      assert.equal(path[i][3]+path[i+3][3],300,'paths mirror about the receiver line')
      assert(path[i][3]<150&&path[i+3][3]>150)
    }
  },
  async 'a delayed estimate page is dropped after placement A, B, A'(){
    const db=world()
    const app=await start(db)
    db.sessions.push(['dev-a',100,4,'run-one'],['dev-a',200,1,'run-two'])
    db.estimates['dev-a/run-one']=[1,2,3,4].map(n=>[100+n,n,1,10,n])
    db.estimates['dev-a/run-two']=[[201,9,1,10,9]]
    const slow=app.hold(p=>p.geometry&&p.after===2)
    app.tick()
    await flush()
    assert(slow.taken)
    app.log.length=0
    app.el('localReading').texts.length=0
    await app.choose('localSession','run-two/200')
    await app.choose('localSession','run-one/100')
    slow.release()
    await flush()
    const shown=app.el('localReading').texts.filter(Boolean)
    assert(!shown.some(t=>t.includes(' 2 / 2 ')&&t.includes('X 4.0 ft')),'tail page shown as the whole path: '+shown)
    assert(shown.at(-1).includes(' 4 / 4 '),'full path not restored: '+shown)
  }
}

;(async()=>{
  const failed=[]
  for(const [name,test] of Object.entries(tests)){
    try{await test();console.log('ok - '+name)}
    catch(error){failed.push(name);console.log('not ok - '+name+'\n'+error.message)}
  }
  if(failed.length){console.log(failed.length+' UI cases failed');process.exit(1)}
  console.log(Object.keys(tests).length+' UI cases passed')
})()
