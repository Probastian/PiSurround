"use strict";
/* Home page: room, what is playing, source, sound profile, volume. And the overview of the settings. */
/* Room plan: the home page shows live which speaker is playing. The plan under "Room" that can be edited is in room.js. */
function plan(){const box=h("div",{className:"room hm-plan"},h("div",{className:"tv"})),dots={};
for(const k of[...CH,"me"]){const e=h("div",{className:k==="me"?"me":"spk","data-k":k},mark(k));dots[k]=e;box.append(e)}
return{el:box,update(){const room=st.config.room;for(const k in dots){const[x,y]=k==="me"?room.listener:room.speakers[k],e=dots[k];e.style.left=x/room.width*100+"%";e.style.top=y/room.depth*100+"%"}box.style.setProperty("--w",room.width/room.depth)},
levels(){glow(dots)}}}
function glow(dots){const s=st.status,m=st.measure,on=st.online&&s.active&&!st.config.mute;for(const k of CH){const l=m&&m.channel===k?.8:(st.test?st.test===k:on)?Math.max(0,Math.min(1,((s.peaks||{})[k]-s.volume_db+42)/42)):0;dots[k].style.setProperty("--l",(l||0).toFixed(2))}}
const live=plan();$("open").append(icon("settings"));live.el.setAttribute("role","img");live.el.dataset.a="home.plan";$("live").append(live.el);

/* Volume: dragging is relative. An accidental tap never makes it loud. */
let vol=0,vd=null;const fa=$("fader");
function showVol(){const n=Math.round(vol);$("fill").style.transform=`scaleX(${n/100})`;$("v1").textContent=$("v2").textContent=n;$("v2").style.clipPath=`inset(0 ${100-n}% 0 0)`;fa.setAttribute("aria-valuenow",n)}
function setVol(v){vol=Math.max(0,Math.min(100,v));showVol();send("vol",()=>set({volume:Math.round(vol)}))}
fa.onpointerdown=e=>{vd={x:e.clientX,v:vol,id:e.pointerId,on:false}};
fa.onpointermove=e=>{if(!vd)return;if(!vd.on){if(Math.abs(e.clientX-vd.x)<6)return;vd.on=true;vd.x=e.clientX;fa.setPointerCapture(vd.id);return}setVol(vd.v+(e.clientX-vd.x)/fa.clientWidth*100)};
fa.onpointerup=fa.onpointercancel=fa.onpointerleave=()=>vd=null;fa.onkeydown=e=>{const d={ArrowRight:2,ArrowUp:2,ArrowLeft:-2,ArrowDown:-2,PageUp:10,PageDown:-10,Home:-100}[e.key];if(d){e.preventDefault();setVol(vol+d)}};
$("up").onclick=()=>setVol(vol+2);$("down").onclick=()=>setVol(vol-2);$("mute").onclick=()=>set({mute:!st.config.mute});$("open").onclick=()=>location.hash="#settings";

/* What is playing: an icon says where from, or what is wrong. Problems come with one short line about what to do. */
function now(){const s=st.status,c=st.config,bad=["unsupported","suspect"].includes(s.tv_format)&&s.source==="tv"&&s.tv_format;let n,l,a,b;
if(!st.online)[n,a,b]=["warn",tr("home.engine_down"),tr("home.engine_down_text")];else if(!s.out_open)[n,a,b]=["warn",tr("home.no_card"),tr("home.no_card_text")];else if(bad)[n,a,b]=["warn",tr(`home.tv_${bad}`),tr(`home.tv_${bad}_text`)];
else if(s.active){const t=st.track;n=s.source;l=S(n);a=t?t.title:l;b=t?t.artist:n==="tv"?F(s.tv_format):null;if(c.mute){n="mute";l=tr("home.mute")}}else{n=c.source;l=S(n);a=tr("home.idle")}
const g=[n,l,a,b].join("|"),e=$("now");if(e.dataset.g!==g){e.dataset.g=g;const i=h("i",{className:"hm-ic",title:l});if(l){i.setAttribute("role","img");i.setAttribute("aria-label",l)}i.append(icon(n==="auto"?"quiet":n));e.replaceChildren(h("div",{className:"hm-now"+(n==="warn"?" warn":s.active?"":" idle")},i,h("div",{},h("strong",{textContent:a}),b?h("span",{className:"soft small",textContent:b}):null)))}
pick($("src"),opts(SRC,S),c.source,v=>set({source:v}),k=>k,s.active?s.source:null)}
/* Overview of the settings: [page, prefix of its title, icon], grouped into sound, device and the wizard */
const TILES=[[["room","room","room"],["calibration","measure","mic"],["speakers","speakers","speaker"],["sound","sound","sound"],["equalizer","eq","eq"],["sources","sources","sources"]],[["remote","remote","remote"],["display","display","display"],["homeassistant","ha","ha"],["network","network","wifi"],["updates","update","update"],["device","device","device"]],[["wizard","wizard","wizard"]]];
V.settings={t:"ui.settings",build(){let up;const tile=([k,t,i])=>{const a=h("a",{href:"#"+k},icon(i),h("span",{textContent:tr(t+".title")}));if(k==="updates")up=a;return h("li",{},a)};
return{el:[h("div",{className:"top"},h("a",{className:"ib plain only-phone",href:"#","aria-label":tr("ui.back"),title:tr("ui.back")},icon("back")),h("h2",{textContent:tr("ui.settings"),tabIndex:-1})),...TILES.map(g=>h("ul",{className:"tiles hm-tiles"},g.filter(([k])=>st.net||k!=="network").map(tile)))],
update(){const o=st.update&&st.update.offer,l=tr("update.title")+(o?", "+tr("update.available",{version:o.version}):"");up.classList.toggle("hm-dot",!!o);up.title=l;up.setAttribute("aria-label",l)}}}};
