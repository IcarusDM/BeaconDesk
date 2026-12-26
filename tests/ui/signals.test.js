// Synthetic data only. Runs the real signals.js outside a browser.
const assert=require('assert/strict')
const fs=require('fs')
const path=require('path')
const vm=require('vm')

// check.py copies signals.js beside this file. From the repository it is two levels up.
const beside=path.join(__dirname,'signals.js')
const source=fs.readFileSync(fs.existsSync(beside)?beside:path.join(__dirname,'..','..','signals.js'),'utf8')

function load(){
  const nodes={}
  const context={el:id=>nodes[id]||(nodes[id]={textContent:'',disabled:false}),data:{radios:{motion:'Still'}}}
  vm.createContext(context)
  vm.runInContext(source,context)
  return {context,nodes}
}

// Every drawn mark as [x,y] pairs, in document order. points are [stamp,x,abs_y].
function marks(points){
  const svg=load().context.pathLayer({points},100,10)
  return [...svg.matchAll(/<polyline[^>]* points="([^"]*)"|<circle[^>]* cx="([^"]*)" cy="([^"]*)"/g)]
    .map(m=>m[1]!==undefined?m[1].split(' ').map(p=>p.split(',').map(Number)):[[+m[2],+m[3]]])
}

const tests={
  'continuous live readings draw one line on each side'(){
    assert.deepEqual(marks([[10,1,1],[12,2,2],[18,3,3]]),[
      [[110,110],[120,100],[130,90]],
      [[110,130],[120,140],[130,150]]])
  },
  'live mirrored paths split at gaps and keep a lone reading'(){
    // Over six seconds, a repeated stamp and a backwards clock each end a line.
    const drawn=marks([[10,1,1],[12,2,2],[18.5,3,3],[30,4,4],[32,5,5],[32,6,6],[34,7,7],[20,8,8],[22,9,9]])
    const above=[[[110,110],[120,100]],[[130,90]],[[140,80],[150,70]],[[160,60],[170,50]],[[180,40],[190,30]]]
    assert.deepEqual(drawn,[...above,...above.map(run=>run.map(([x,y])=>[x,240-y]))])
  },
  'no live readings draw nothing'(){
    assert.equal(load().context.pathLayer({points:[]},100,10),'')
    assert.equal(load().context.pathLayer(undefined,100,10),'')
  },
  'the bearing hint shows only state and quality the server sends'(){
    const {context,nodes}=load()
    context.anchorView({target:'synthetic',connected:true,remaining:0,
      position:{fixed:true,state:'Two possible paths',quality:'Low',pace:3}})
    assert.equal(nodes.bearingHint.textContent,'Two possible paths · Geometry quality Low')
  }
}

const failed=[]
for(const [name,test] of Object.entries(tests)){
  try{test();console.log('ok - '+name)}
  catch(error){failed.push(name);console.log('not ok - '+name+'\n'+error.message)}
}
if(failed.length){console.log(failed.length+' signal cases failed');process.exit(1)}
console.log(Object.keys(tests).length+' signal cases passed')
