"use strict";
/* Spotify: needs a key that everybody gets from Spotify. It goes to the device once and never comes back, so the field is always empty. */
V.spotify={t:"spotify.title",build(){const S=()=>st.spotify||{},api=(op,b)=>net(op,b,"/api/spotify"),pic=h("div",{className:"dv-pic"}),say=h("strong",{role:"status"}),sub=h("p",{className:"soft small"}),again=h("button",{type:"button",className:"btn",onclick:()=>api("update")},icon("reload"),tr("spotify.retry")),
stop=h("button",{type:"button",className:"btn",textContent:tr("ui.cancel"),onclick:()=>{asked=false;api("cancel")}}),hero=h("div",{className:"dv-hero sp-hero"},pic,say,sub,again,stop),
s=secret(tr("spotify.key"),{required:true,minLength:8,maxLength:4096,autocomplete:"off"}),send=h("button",{className:"btn main",textContent:tr("spotify.set_up")}),
get=h("a",{className:"btn sp-get",href:"https://developer.spotify.com/dashboard/soloist",target:"_blank",rel:"noopener noreferrer"},icon("link"),tr("spotify.get_key")),
form=h("form",{className:"card view",onsubmit:async e=>{e.preventDefault();const a=await api("setup",{key:s.i.value.trim()});if(!a)return;s.i.value="";asked=!a.done;V.spotify.shown=false;view.update()}},get,s.el,send),
bin=ib("trash",tr("spotify.remove"),async()=>{if(await ask({title:tr("spotify.remove_title"),text:tr("spotify.remove_text"),ok:tr("spotify.remove"),bad:true}))api("remove")},"bad"),
change=h("button",{type:"button",className:"btn",onclick:()=>{V.spotify.shown=!V.spotify.shown;view.update()}},icon("edit"),tr("spotify.change")),own=h("div",{className:"row sp-own"},change,bin);let asked=false,face="",code=null;V.spotify.shown=false;
return{el:[...head(tr("spotify.title"),tr("spotify.lead")),hero,form,own],update(){const x=S(),load=x.phase==="loading";if(asked&&!x.confirm){asked=false;if(!x.set)toast(tr("spotify.declined"))}
const k=x.confirm?"confirm":load&&!x.up?"installing":x.error&&!x.up?"failed":!x.set?"plain":!x.up?"wait":x.linked?"good":"offer",g=JSON.stringify([k,x.confirm]);
if(g!==face){face=g;hero.dataset.k=k;pic.replaceChildren(k==="confirm"?knob(x.confirm):ring({plain:"spotify",wait:"reload",failed:"warn",good:"check",offer:"spotify",installing:""}[k]))}
if(k==="installing"){const p=x.percent||0;pic.style.setProperty("--p",p);pic.querySelector("text").textContent=pct(p)}
if(x.confirm&&x.confirm!==code)hero.scrollIntoView({block:"nearest"});code=x.confirm;
say.textContent=k==="confirm"?tr("update.confirm",{code:x.confirm}):k==="installing"?tr("spotify.loading"):k==="failed"?tr("spotify.error."+x.error):k==="wait"?tr("spotify.starting"):k==="offer"?tr("spotify.pick",{name:st.config.name}):k==="good"?tr("spotify.ready"):"";say.hidden=!say.textContent;
sub.textContent=x.up&&x.until?tr("spotify.until",{date:new Date(x.until*1e3).toLocaleDateString(LC)}):"";sub.hidden=!sub.textContent;again.hidden=k!=="failed";stop.hidden=k!=="confirm";
form.hidden=!!x.confirm||!!x.set&&!V.spotify.shown;own.hidden=!x.set||!!x.confirm;change.setAttribute("aria-expanded",!form.hidden)}}}};
