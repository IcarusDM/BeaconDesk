"use strict";
// The map script against a stand-in page. Positions are made up.
const assert=require("node:assert");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");

function element() {
  const listeners={};
  return {
    hidden:false, value:"", checked:false, innerHTML:"", textContent:"", children:[], style:{}, dataset:{},
    clientWidth:800, clientHeight:600, scrollTop:0,
    classList:{add(){},remove(){}},
    addEventListener(type,fn){(listeners[type]||=[]).push(fn);},
    fire(type,event){for(const fn of listeners[type]||[])fn(event);},
    setAttribute(){}, querySelectorAll(){return [];}, append(){}, setPointerCapture(){},
    getBoundingClientRect(){return {left:0,top:0};}
  };
}

async function page(anchor) {
  const elements={}, sent=[];
  const $=id=>elements[id]||=element();
  const model={
    anchor, receiver:{lat:40,lon:-88,accuracy:8,time:100}, route:[[40,-88,100,"a"]], radios:{}, coarse:{},
    companions:[], zones:[], links:[], fixes:1, usable:1, latest:100, compared:0, limited:false
  };
  const window={addEventListener(){},location:{hash:""}};
  const context={
    window, $, data:{groups:[]}, esc:String, date:String, get:async()=>model,
    ResizeObserver:class{observe(){}},
    fetch:async(url,options)=>{sent.push({url,body:JSON.parse(options.body)});return {ok:true};}
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"atlas.js"),"utf8"),context);
  $("surveyDays").value="7";
  await window.atlasView.update(true);
  return {
    $, sent,
    // Arm the button, then click the middle of the map.
    async place() {
      $("placePc").onclick();
      const hint=$("geoNotice").innerHTML;
      $("geo").fire("pointerdown",{button:0,clientX:400,clientY:300,target:{closest:()=>null}});
      await new Promise(setImmediate);
      return {hint,...sent.at(-1)};
    }
  };
}

const metersPerPixel=(lat,zoom)=>40075016.7*Math.cos(lat*Math.PI/180)/(256*2**zoom);

(async()=>{
  // A click is only as precise as the zoom it was made at.
  const map=await page(null);
  // The one made-up fix frames at level 18, where the 4 m floor applies.
  const close=await map.place();
  assert.strictEqual(close.url,"/api/anchor");
  assert.strictEqual(close.body.accuracy,4);
  for(let i=0;i<4;i++)map.$("wider").onclick();
  const far=await map.place();
  const expected=Math.ceil(8*metersPerPixel(far.body.lat,14));
  assert.ok(expected>35);
  assert.strictEqual(far.body.accuracy,expected);
  assert.ok(far.hint.includes("±"+expected+" m"),"the hint says how good a click is now");

  // A point somebody placed can be dropped in favour of the automatic one.
  for(const placed of [{lat:40,lon:-88},{lat:40,lon:-88,accuracy:12},{lat:40,lon:-88,accuracy:60,clicked:true}]) {
    const own=await page(placed);
    assert.strictEqual(own.$("autoPc").hidden,false);
    own.$("autoPc").onclick();
    await new Promise(setImmediate);
    assert.strictEqual(JSON.stringify(own.sent),JSON.stringify([{url:"/api/anchor",body:{clear:true}}]));
  }
  for(const anchor of [null,{lat:40,lon:-88,accuracy:20,auto:true}])
    assert.strictEqual((await page(anchor)).$("autoPc").hidden,true);

  // A rough hand-placed point is not blamed on Windows.
  const rough=await page({lat:40,lon:-88,accuracy:60,clicked:true});
  assert.ok(!rough.$("surveyNotes").innerHTML.includes("Windows"));
  assert.ok(rough.$("surveyNotes").innerHTML.includes("±60 m"));
  const windows=await page({lat:40,lon:-88,accuracy:60,auto:true});
  assert.ok(windows.$("surveyNotes").innerHTML.includes("Windows"));
  console.log("atlas.js: PC position checks passed");
})().catch(error=>{console.error(error);process.exit(1);});
