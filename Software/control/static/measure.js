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
