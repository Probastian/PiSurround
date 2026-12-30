"use strict";
/* Shared by all pages: texts, state, talking to the device, and the building blocks of the interface. */
const $=i=>document.getElementById(i),CH=["FL","FC","FR","RL","RR","LFE"];
/* Texts come from /lang/<code>.json, the same files the display uses. tr("key",{name:value}) */
let L={},EN={},LC="",chosen=null;
const tr=(k,p)=>(L[k]??EN[k]??k).replace(/\{(\w+)\}/g,(m,x)=>p&&x in p?p[x]:m);
// like tr, but the placeholders may be elements
const rich=(k,p)=>(L[k]??EN[k]??k).split(/(\{\w+\})/).map(x=>{const m=/^\{(\w+)\}$/.exec(x);return m&&m[1]in p?p[m[1]]:x});
const N=k=>tr("speaker."+k),KINDS=["tv","airplay","spotify","bluetooth","media"],S=k=>tr("source."+k),opts=(l,f)=>Object.fromEntries(l.map(k=>[k,f(k)]));
const BUILTIN=["movie","gaming","music","party","night"],PN=k=>BUILTIN.includes(k)?tr("profile."+k):k,profiles=()=>opts(Object.keys(st.config.profiles),PN);
const PI=k=>BUILTIN.includes(k)?k:"star";
/* Sources: st.sources is the list of the device, Bluetooth devices come and go. SK id=>kind (icon), SN id=>what it is called */
const SK=k=>k.startsWith("bt_")?"bluetooth":k,SN=k=>{const s=st.sources.find(s=>s.id===k);if(!s||!s.name)return S(SK(k));const same=st.sources.filter(x=>x.name===s.name).length>1;return same?`${s.name} (${k.slice(-4)})`:s.name};
const F=k=>k&&(EN["format."+k]?tr("format."+k):undefined);
let st=null,busy={},view=null;
const num=(n,d=1)=>Number(n).toLocaleString(LC||"en",{maximumFractionDigits:d}),sg=(n,d=1)=>(n>0?"+":n<0?"−":"")+num(Math.abs(n),d),pct=n=>tr("ui.percent",{n});
function h(t,p,...c){const e=document.createElement(t);for(const k in p||{}){const v=p[k];if(v==null)continue;if(k.startsWith("on"))e[k]=v;else if(k in e&&k!=="style")e[k]=v;else e.setAttribute(k,v)}e.append(...c.flat().filter(x=>x!=null&&x!==false));return e}
document.querySelectorAll("svg.i").forEach(s=>{s.setAttribute("viewBox","0 0 24 24");s.setAttribute("aria-hidden","true")});
let tt;function toast(m){$("toast").textContent=m;$("toast").hidden=false;clearTimeout(tt);tt=setTimeout(()=>$("toast").hidden=true,4500)}
async function post(u,b){try{const r=await fetch(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});if(!r.ok)throw Error((await r.json().catch(()=>({}))).error||tr("ui.http_error",{status:r.status}));return true}catch(e){toast(e instanceof TypeError?tr("ui.no_answer"):tr("ui.rejected",{error:e.message}));refresh();return false}}
const set=b=>post("/api/set",b),act=a=>post("/api/action",{action:a});
async function refresh(){try{const m=await(await fetch("/api/state")).json();busy={};await full(m)}catch(e){}}
// while dragging, send at most every 90 ms; the last value always goes out
const thr={};function send(k,f){busy[k]=Date.now();const t=thr[k]||(thr[k]={});t.f=f;if(t.w)return;t.w=setTimeout(function go(){t.w=0;if(t.f){const g=t.f;t.f=null;g();t.w=setTimeout(go,90)}},0)}
const free=k=>Date.now()-(busy[k]||0)>900,P=()=>st.config.profiles[st.config.profile];
function ask({title,text,field,ok,bad,only}){return new Promise(res=>{const i=field&&h("input",{type:"text",maxLength:30,required:true,autocomplete:"off"}),d=$("dlg");
d.replaceChildren(h("form",{onsubmit:e=>{e.preventDefault();d.close("ok")}},h("h2",{id:"dt",textContent:title}),text&&h("p",{textContent:text}),i&&h("label",{className:"f"},h("span",{textContent:field}),i),h("div",{className:"row"},only?null:h("button",{type:"button",className:"btn",textContent:tr("ui.cancel"),onclick:()=>d.close("")}),h("button",{className:"btn "+(bad?"bad":"main"),textContent:ok}))));
d.setAttribute("aria-labelledby","dt");d.returnValue="";d.onclose=()=>res(d.returnValue==="ok"?(i?i.value.trim():true):null);d.showModal();if(i)i.focus()})}

/* A button that is only an icon. The label is spoken and shown on hover, never written next to it. */
const ib=(n,label,onclick,cls="")=>h("button",{type:"button",className:"ib "+cls,title:label,"aria-label":label,onclick},icon(n));
/* Page title. Whatever needs explaining is behind the question mark. */
const help=(t,text)=>ib("help",tr("ui.help"),()=>ask({title:t,text,ok:tr("ui.ok"),only:true}),"plain");
function head(t,lead){return[h("div",{className:"top"},h("a",{className:"ib plain",href:"#settings","aria-label":tr("ui.settings")},icon("back")),h("h2",{textContent:t,tabIndex:-1}),lead?help(t,lead):null)]}
/* Icon, one word, value, and the slider below. The icon says what it is, the word confirms it. */
function slider(l,min,max,step,get,put,fmt,ic){const o=h("output"),i=h("input",{type:"range",min,max,step}),k="s"+l;i.oninput=()=>{o.textContent=fmt(+i.value);send(k,()=>put(+i.value))};return{el:h("label",{className:"sl"+(ic?" si":"")},ic&&icon(ic),h("span",{},l,o),i),update(){if(!free(k))return;i.value=get();o.textContent=fmt(get());i.setAttribute("aria-valuetext",fmt(get()))}}}
/* A switch */
function check(l,get,put,ic){const c=h("input",{type:"checkbox",role:"switch"});c.onchange=()=>put(c.checked);return{el:h("label",{className:"sw"},ic&&icon(ic),h("span",{textContent:l}),c,h("i")),update(){c.checked=get()}}}
const snd=(l,k,a,b,s,f,ic)=>slider(l,a,b,s,()=>P()[k],v=>set({sound:{[k]:v}}),f,ic),dB=v=>sg(v,0)+" dB";
/* A choice. opts {key:label}, ic key=>icon name. With icons, only the chosen one also shows its word (class "words" on the box: all of them do). lit: keys that are active right now */
function pick(box,opts,cur,f,ic,lit=[]){const sig=JSON.stringify(opts);if(box.dataset.s!==sig){box.dataset.s=sig;box.replaceChildren(...Object.entries(opts).map(([k,v])=>h("button",{type:"button",onclick:()=>f(k),"data-k":k,title:v,"aria-label":v},ic&&icon(ic(k)),h("span",{textContent:v}))))}for(const b of box.children){b.setAttribute("aria-pressed",b.dataset.k===cur);b.classList.toggle("live",lit.includes(b.dataset.k))}}
/* How a speaker or the seat looks in the room plan */
const mark=k=>h("b",{},k==="me"?icon("sofa"):box(k,28));
const V={};
