"use strict";
/* Playing and recording the measuring signal. Used by the settings page and by the measuring page. */
const CAL={
/* 16 bit mono WAV from pieces of Float32Array */
wav(parts,rate){const n=parts.reduce((a,p)=>a+p.length,0),b=new DataView(new ArrayBuffer(44+n*2)),t=(o,s)=>{for(let i=0;i<4;i++)b.setUint8(o+i,s.charCodeAt(i))};
t(0,"RIFF");b.setUint32(4,36+n*2,true);t(8,"WAVE");t(12,"fmt ");b.setUint32(16,16,true);b.setUint16(20,1,true);b.setUint16(22,1,true);b.setUint32(24,rate,true);b.setUint32(28,rate*2,true);b.setUint16(32,2,true);b.setUint16(34,16,true);t(36,"data");b.setUint32(40,n*2,true);
let o=44;for(const p of parts)for(let i=0;i<p.length;i++,o+=2)b.setInt16(o,Math.max(-1,Math.min(1,p[i]))*32767,true);return new Blob([b],{type:"audio/wav"})},
/* The browser understands whatever the phone's recorder app writes. Only the first microphone counts, mixing two would falsify the times. */
async decode(file){const C=window.OfflineAudioContext||window.webkitOfflineAudioContext,c=new C(1,1,48000),d=await file.arrayBuffer(),a=await new Promise((ok,no)=>{const p=c.decodeAudioData(d,ok,no);if(p&&p.catch)p.catch(no)});return CAL.wav([a.getChannelData(0).subarray(0,48000*75)],a.sampleRate)},
async json(u,b){const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b||{})}),a=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(a.error||"HTTP "+r.status),{code:a.code});return a},
/* The answer lasts as long as the sound. If this page disappears, the connection breaks and the speakers fall silent. */
async play(level,tell,signal){const r=await fetch("/api/measure/play",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({level}),signal});if(!r.ok){const a=await r.json().catch(()=>({}));throw Object.assign(Error(a.error||"HTTP "+r.status),{code:a.code})}
const rd=r.body.getReader(),dec=new TextDecoder();let s="",end=null;for(;;){const{done,value}=await rd.read();if(done)break;s+=dec.decode(value,{stream:true});const l=s.split("\n");s=l.pop();for(const x of l){const a=JSON.parse(x);if(a.done||a.error)end=a;else tell(a)}}
if(!end)throw Error("");if(end.error)throw Object.assign(Error(end.error),{code:end.code})},
async upload(blob,more,processed){const r=await fetch(`/api/measure/recording?place=${more?"more":"seat"}&processed=${processed?1:0}`,{method:"POST",headers:{"Content-Type":"audio/wav"},body:blob}),a=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(a.error||"HTTP "+r.status),{code:a.code});return a},
/* Raw microphone sound: no echo cancelling, no noise filter, no automatic level */
async mic(){const s=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false,channelCount:1}}),tr=s.getAudioTracks()[0];
try{await tr.applyConstraints({echoCancellation:false,noiseSuppression:false,autoGainControl:false})}catch(e){}
const set=tr.getSettings?tr.getSettings():{},A=window.AudioContext||window.webkitAudioContext;let c;try{c=new A({sampleRate:48000});c.createMediaStreamSource(s)}catch(e){if(c)c.close();c=new A()}
await c.resume();const src=c.createMediaStreamSource(s),parts=[];let node,broken=false,peak=0;const take=d=>{parts.push(d);for(let i=0;i<d.length;i+=8){const v=Math.abs(d[i]);if(v>peak)peak=v}};
if(c.audioWorklet){const u=URL.createObjectURL(new Blob(["registerProcessor('tap',class extends AudioWorkletProcessor{constructor(){super();this.b=new Float32Array(4096);this.n=0}process(i){const x=i[0][0];if(x)for(let k=0;k<x.length;k++){this.b[this.n++]=x[k];if(this.n===4096){this.port.postMessage(this.b);this.b=new Float32Array(4096);this.n=0}}return true}})"],{type:"text/javascript"}));await c.audioWorklet.addModule(u);URL.revokeObjectURL(u);node=new AudioWorkletNode(c,"tap",{numberOfOutputs:1});node.port.onmessage=e=>take(e.data)}
else{node=c.createScriptProcessor(4096,1,1);node.onaudioprocess=e=>take(new Float32Array(e.inputBuffer.getChannelData(0)))}
src.connect(node);node.connect(c.destination);tr.onended=tr.onmute=()=>broken=true;const t0=performance.now();
return{processed:!!(set.echoCancellation||set.noiseSuppression||set.autoGainControl),peak(){const p=peak;peak=0;return p},
stop(){node.disconnect();src.disconnect();s.getTracks().forEach(t=>t.stop());const rate=c.sampleRate,n=parts.reduce((a,p)=>a+p.length,0),gap=(performance.now()-t0)/1000-n/rate;c.close();return{blob:()=>CAL.wav(parts,rate),broken:broken||gap>1.5}}}}
};

/* Pictures for the room, the speakers and the measuring page. Only needs icons.js, because the measuring page has nothing else. */
const RM={
mk(t,p,...c){const e=document.createElement(t);for(const k in p||{}){if(k.startsWith("on"))e[k]=p[k];else e.setAttribute(k,p[k])}e.append(...c);return e},
/* The room from above. make(channel) returns the element that stands there. lit(channel): this one plays, the ones before it are done (steps), until reset(). */
plan(make=()=>RM.mk("div")){const el=RM.mk("div",{class:"room"},RM.mk("div",{class:"tv"})),dots={},done=new Set();let now=null;
for(const k of["FL","FC","FR","RL","RR","LFE","me"]){const e=k==="me"?RM.mk("div"):make(k);e.classList.add(k==="me"?"me":"spk");e.append(RM.mk("b",{},k==="me"?icon("sofa"):box(k,28)));dots[k]=e;el.append(e)}
return{el,dots,place(r,max){for(const k in dots){const[x,y]=k==="me"?r.listener:r.speakers[k];dots[k].style.left=x/r.width*100+"%";dots[k].style.top=y/r.depth*100+"%"}el.style.aspectRatio=r.width+"/"+r.depth;el.style.maxWidth=max*r.width/r.depth+"px"},
lit(k,steps){if(k!==now){if(steps&&now)done.add(now);now=k}for(const c in dots){dots[c].classList.toggle("rm-on",c===k);dots[c].classList.toggle("rm-done",!!steps&&done.has(c)&&c!==k)}},reset(){done.clear();now=null}}},
/* Progress around the stop button. set(0..1), set(null): nobody knows how long */
ring(label,stop){const c=svgEl("circle",{class:"p",cx:60,cy:60,r:55,pathLength:100}),s=svgEl("svg",{viewBox:"0 0 120 120",role:"progressbar","aria-valuemin":0,"aria-valuemax":100},svgEl("circle",{cx:60,cy:60,r:55}),c),btn=RM.mk("button",{type:"button",class:"ib big bad",title:label,"aria-label":label,onclick:stop},icon("stop")),el=RM.mk("div",{class:"rm-ring"},s,btn);
return{el,btn,name(t){s.setAttribute("aria-label",t)},set(f){el.classList.toggle("rm-wait",f===null);btn.hidden=f===null;const v=f===null?25:Math.round(f*100);c.setAttribute("stroke-dasharray",v+" 100");if(f===null)s.removeAttribute("aria-valuenow");else s.setAttribute("aria-valuenow",v)}}},
/* Somebody on the sofa with the phone at the ear, sound arriving from both sides */
scene(){const p=(d,c)=>svgEl("path",c?{d,class:c}:{d}),r=(x,y,w,hh,rx,c)=>svgEl("rect",{x,y,width:w,height:hh,rx,class:c||""}),o=(cx,cy,rr,c)=>svgEl("circle",{cx,cy,r:rr,class:c||""}),spk=x=>[r(x,52,38,64,6,"f"),o(x+19,70,5),o(x+19,95,11)];
return svgEl("svg",{class:"rm-scene",viewBox:"0 0 320 176","aria-hidden":"true"},...spk(8),...spk(274),
p("M60 66a26 26 0 0 1 0 36","w w1"),p("M73 56a42 42 0 0 1 0 56","w w2"),p("M86 46a58 58 0 0 1 0 76","w w3"),p("M260 66a26 26 0 0 0 0 36","w w1"),p("M247 56a42 42 0 0 0 0 56","w w2"),p("M234 46a58 58 0 0 0 0 76","w w3"),
r(108,84,104,56,14,"f"),p("M134 136v-22a26 26 0 0 1 52 0v22","s"),o(160,62,17,"s"),r(98,104,24,48,11,"f"),r(198,104,24,48,11,"f"),r(118,130,84,22,7,"f"),p("M112 152v10M208 152v10"),p("M184 112l10-12-6-22","arm"),r(180,46,15,30,4,"ph"),o(187.500,71,1.500))},
/* The room in the address of the measuring page, because that page gets nothing else from the device */
pack:r=>[r.width,r.depth,...r.listener,...["FL","FC","FR","RL","RR","LFE"].flatMap(k=>r.speakers[k])].map(v=>+(+v).toFixed(2)).join("_"),
unpack(s){const v=String(s||"").split("_").map(Number);if(v.length!==16||v.some(x=>!isFinite(x)||x<0)||!v[0]||!v[1])return{width:4.5,depth:4,listener:[2.25,2.6],speakers:{FL:[1,.4],FC:[2.25,.35],FR:[3.5,.4],RL:[.8,3.6],RR:[3.7,3.6],LFE:[.5,1]}};
const at=i=>[Math.min(v[0],v[i]),Math.min(v[1],v[i+1])];return{width:v[0],depth:v[1],listener:at(2),speakers:Object.fromEntries(["FL","FC","FR","RL","RR","LFE"].map((k,i)=>[k,at(4+i*2)]))}}
};
