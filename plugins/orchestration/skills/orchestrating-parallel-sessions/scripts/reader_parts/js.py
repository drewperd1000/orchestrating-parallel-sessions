# render_orchdoc_reader part "js": lines moved unchanged from render_orchdoc_reader.py, run there by _include("js"); not importable alone.


PERF_WORKER_SRC = r"""
var origin="", hb=Date.now(), T9900=Date.now(), stack=[], done=[], info=null, view={}, hidden=false, stall=null;
function post(rec){
  try{
    rec.doc=view.doc||""; rec.entry=view.id||""; rec.hidden=hidden;
    rec.storage=info; rec.open_s=Math.round((Date.now()-T9900)/1000);
    fetch(origin+"/client-perf",{method:"POST",body:JSON.stringify(rec),keepalive:true}).catch(function(){});
  }catch(x){}
}
onmessage=function(ev){
  var m=ev.data||{};
  if(m.init!==undefined){ origin=m.init; return; }
  if(m.view){ view=m.view; return; }
  if(m.info){ info=m.info; return; }
  if(m.hidden!==undefined){ hidden=!!m.hidden; hb=Date.now(); return; }
  if(m.jump){ var j=m.jump; j.last_ended=done.slice(); post(j); return; }
  if(m.start){ stack.push(m.start); if(stack.length>50){ stack.shift(); } return; }
  if(m.end){
    var i=stack.lastIndexOf(m.end); if(i>=0){ stack.splice(i,1); }
    done.push(m.end+":"+m.ms); if(done.length>10){ done.shift(); }
    return;
  }
  if(m.hb){
    var now=Date.now();
    if(stall){
      post({kind:"stall-end",total_ms:now-stall.t0,last_ended:done.slice()});
      stall=null;
    }
    hb=now;
  }
};
setInterval(function(){
  var now=Date.now(), gap=now-hb;
  if(gap>=3000&&!stall&&!hidden){
    stall={t0:hb};
    post({kind:"stall",ms_since_heartbeat:gap,open_stack:stack.slice(),last_ended:done.slice()});
  }
},500);
"""

PERF_JS_TEMPLATE = r"""
(function(){
try{
if(window.__perf){ return; }
var P=window.__perf={calls:[],depth:0,lastPost:0,pending:null,timer:null,t0:performance.now()};
var LIMIT=1000, KEEP=300;

var WK=null;
function W(m){ try{ if(WK){ WK.postMessage(m); } }catch(x){} }
function storeSum(st){
  var o={keys:0,chars:0,prefixes:{},largest:[]};
  try{
    var n=st.length, all=[];
    for(var i=0;i<n;i++){
      var k=st.key(i)||"", v=st.getItem(k), len=v?v.length:0;
      o.keys++; o.chars+=len;
      var pre=k.split(/[|:]/)[0].replace(/[-_]?[0-9a-fA-F]{8,}.*$/,"").slice(0,60)||"(none)";
      var q=o.prefixes[pre]||(o.prefixes[pre]={count:0,chars:0});
      q.count++; q.chars+=len;
      all.push([k.slice(0,60),len]);
    }
    all.sort(function(a,b){ return b[1]-a[1]; });
    o.largest=all.slice(0,5).map(function(a){ return {key:a[0],len:a[1]}; });
    var ps=Object.keys(o.prefixes);
    if(ps.length>40){ ps.sort(function(a,b){ return o.prefixes[b].chars-o.prefixes[a].chars; });
      var keep={}; ps.slice(0,40).forEach(function(k){ keep[k]=o.prefixes[k]; }); o.prefixes=keep; }
  }catch(x){ o.error=String(x).slice(0,80); }
  return o;
}
function summary(){
  var r={local:storeSum(window.localStorage),session:null,hash:(location.hash||"").slice(0,80)};
  try{ r.session=storeSum(window.sessionStorage); }catch(x){}
  try{ if(window.__perf&&typeof window.__perf.state==="function"){ r.state=window.__perf.state(); } }catch(x){}
  return r;
}
P.summary=summary;
function sendInfo(){ try{ W({info:summary()}); }catch(x){} }
P.sendInfo=sendInfo;
function view0(){
  var h=(location.hash||"").replace(/^#/,"").split("/");
  return {doc:(h[0]||"").slice(0,40), id:(h[1]||"").slice(0,40)};
}
var WSRC=__WORKER_SRC__;
try{
  if(typeof Worker==="function"&&typeof Blob==="function"&&window.URL&&URL.createObjectURL){
    WK=new Worker(URL.createObjectURL(new Blob([WSRC],{type:"text/javascript"})));
    WK.postMessage({init:location.origin});
    W({view:view0()});
    sendInfo();
    setInterval(function(){ W({hb:1}); },250);
    setInterval(sendInfo,30000);
    setTimeout(sendInfo,5000);
    window.addEventListener("hashchange",function(){ W({view:view0()}); });
    document.addEventListener("visibilitychange",function(){ W({hidden:!!document.hidden}); });
    W({hidden:!!document.hidden});
  }
}catch(x){ WK=null; }
P.wrap=function(name,f){
  if(typeof f!=="function"){ return f; }
  return function(){
    var t=performance.now(), d=P.depth++;
    W({start:name});
    try{ return f.apply(this,arguments); }
    finally{
      P.depth=d;
      try{
        var e=performance.now();
        W({end:name,ms:Math.round(e-t)});
        if(e-t>=20){ P.calls.push({n:name,s:t,e:e,d:d}); if(P.calls.length>KEEP){ P.calls.splice(0,KEEP/2); } }
      }catch(x){}
    }
  };
};
function view(){
  var h=(location.hash||"").replace(/^#/,"").split("/");
  return {doc:(h[0]||"").slice(0,40), id:(h[1]||"").slice(0,40)};
}
function names(s,e){
  var hit=[];
  for(var i=0;i<P.calls.length;i++){ var c=P.calls[i];
    if(c.e>=s&&c.s<=e){ hit.push({name:c.n,ms:Math.round(c.e-c.s),depth:c.d}); } }
  hit.sort(function(a,b){ return b.ms-a.ms; });
  return hit;
}
function activity(hit,dur){
  /* The innermost call that still covers half the task, else the longest call. */
  var best=null;
  for(var i=0;i<hit.length;i++){ if(hit[i].ms>=dur*0.5&&(!best||hit[i].depth>best.depth)){ best=hit[i]; } }
  return best?best.name:(hit.length?hit[0].name:"");
}
function build(kind,en){
  var dur=Math.round(en.duration), s=en.startTime, e=s+en.duration;
  var hit=names(s-50,e+50), v=view(), r;
  r={kind:kind,duration_ms:dur,start_ms:Math.round(s),end_ms:Math.round(e),
     doc:v.doc,entry:v.id,hidden:!!document.hidden,
     open_s:Math.round(performance.now()/1000),
     activity:activity(hit,dur),activities:hit.slice(0,6).map(function(h){ return h.name+":"+h.ms; })};
  try{ r.entries=document.querySelectorAll("article.entry").length; r.elements=document.getElementsByTagName("*").length; }catch(x){}
  try{ if(performance.memory){ r.heap_bytes=performance.memory.usedJSHeapSize; } }catch(x){}
  
  if(kind==="loaf"){
    try{
      var sl=en.styleAndLayoutStart?Math.max(0,e-en.styleAndLayoutStart):0;
      var rs=en.renderStart?Math.max(0,e-en.renderStart):0;
      var scr=0; (en.scripts||[]).forEach(function(sc){ scr+=sc.duration||0; });
      r.script_ms=Math.round(scr); r.style_layout_ms=Math.round(sl);
      r.render_ms=Math.round(rs); r.blocking_ms=Math.round(en.blockingDuration||0);
    }catch(x){}
  }
  if(en.scripts&&en.scripts.length){
    r.scripts=en.scripts.slice().sort(function(a,b){ return (b.duration||0)-(a.duration||0); })
      .slice(0,5).map(function(sc){
      return {invoker:String(sc.invoker||"").slice(0,120),fn:String(sc.sourceFunctionName||"").slice(0,80),
              type:String(sc.invokerType||"").slice(0,30),ms:Math.round(sc.duration||0),
              forced_layout_ms:Math.round(sc.forcedStyleAndLayoutDuration||0),
              src:scriptSrc(sc.sourceURL),at:(scriptSrc(sc.sourceURL)==="page"?(sc.sourceCharPosition|0):-1)}; });
  }
  return r;
}
function scriptSrc(u){
  u=String(u||"");
  if(!u){ return ""; }
  if(u.indexOf(location.origin+"/")===0||u===location.origin){ return "page"; }
  var m=/^(chrome|moz|edge|safari-web)-extension:\/\/([^\/]+)/.exec(u);
  if(m){ return "ext:"+m[2].slice(0,40); }
  var o=/^([a-z-]+:\/\/[^\/]+)/i.exec(u);
  return o?o[1].slice(0,60):u.slice(0,20);
}
function overlaps(a,b){ return a.start_ms<=b.end_ms+100&&b.start_ms<=a.end_ms+100; }
function send(){
  P.timer=null;
  var rec=P.pending; if(!rec){ return; }
  var wait=5000-(Date.now()-P.lastPost);
  if(wait>0){ P.timer=setTimeout(send,wait+20); return; }
  P.pending=null; P.lastPost=Date.now();
  try{
    
    sendInfo();
    try{ rec.storage=summary(); }catch(x){}
    navigator.sendBeacon("/client-perf",JSON.stringify(rec));
  }catch(x){}
}
function note(rec){
  if(P.pending&&overlaps(P.pending,rec)){
    /* The longtask and the long-animation-frame of one stall: one record with both. */
    var p=P.pending;
    if(rec.scripts&&!p.scripts){ p.scripts=rec.scripts; }
    ["script_ms","style_layout_ms","render_ms","blocking_ms"].forEach(function(k){
      if(rec[k]!==undefined&&p[k]===undefined){ p[k]=rec[k]; } });
    if(rec.duration_ms>p.duration_ms){ p.duration_ms=rec.duration_ms; }
    p.kind=p.kind===rec.kind?p.kind:"longtask+loaf";
  }else if(!P.pending||rec.duration_ms>=P.pending.duration_ms){ P.pending=rec; }
  if(!P.timer){ P.timer=setTimeout(send,1500); }
}
function watch(type,kind){
  try{
    var o=new PerformanceObserver(function(list){
      list.getEntries().forEach(function(en){
        try{ if(en.duration>LIMIT){ note(build(kind,en)); } }catch(x){}
      });
    });
    o.observe({type:type,buffered:true});
  }catch(x){}
}
watch("longtask","longtask");
watch("long-animation-frame","loaf");

var lastInput=0, lastJump=0, tops=typeof WeakMap==="function"?new WeakMap():null;
["wheel","keydown","pointerdown","touchstart"].forEach(function(ev){
  window.addEventListener(ev,function(){ lastInput=performance.now(); },{passive:true,capture:true}); });
document.addEventListener("scroll",function(ev){
  try{
    var t=ev.target, el=(t===document||!t||!t.nodeType||t.nodeType===9)?document.scrollingElement:t;
    if(!el||!tops){ return; }
    var now=performance.now(), top=el.scrollTop, was=tops.get(el);
    tops.set(el,top);
    if(was===undefined){ return; }
    var far=Math.max(2*(el.clientHeight||0),1500);
    if(Math.abs(top-was)<far||now-lastInput<1000||now-lastJump<3000){ return; }
    
    var own=P.own; P.own=null;
    if(own&&own.id===el.id&&Math.abs(top-own.top)<2&&now-own.t<5000){ return; }
    lastJump=now;
    var v=view(), hit=names(now-1500,now);
    var rec={kind:"scrolljump",scroller:String(el.id||el.tagName||"").slice(0,40),
             from:Math.round(was),to:Math.round(top),height:Math.round(el.scrollHeight||0),
             view_h:Math.round(el.clientHeight||0),input_age_ms:Math.round(now-lastInput),
             doc:v.doc,entry:v.id,hidden:!!document.hidden,open_s:Math.round(now/1000),
             activities:hit.slice(0,8).map(function(h){ return h.name+":"+h.ms; })};
    /* Through the worker, which adds the last ten Reader functions that ended (any length). */
    if(WK){ W({jump:rec}); } else { navigator.sendBeacon("/client-perf",JSON.stringify(rec)); }
  }catch(x){}
},{passive:true,capture:true});
}catch(x){}
})();
"""

PERF_JS = PERF_JS_TEMPLATE.replace("__WORKER_SRC__", json.dumps(PERF_WORKER_SRC))

SUB_APPROVE_SHARED_JS = r"""function subKey(t){ return String(t||"").replace(/\s+/g," ").trim(); }
function subIsTodo(ent){ return /^T\d/.test((ent&&ent.getAttribute("data-id"))||""); }
function subPrefix(ent){ return subIsTodo(ent)?"DONE: ":"APPROVED: "; }
function subApproveMarks(ent,skip){
  var marks=[], seen={}, nth={};
  ent.querySelectorAll(subIsTodo(ent)?".subap[data-sub],.subdo[data-sub]":".subap[data-sub]").forEach(function(m){
    if(skip&&skip(m)){return;}
    var k=subKey(m.getAttribute("data-sub")); seen[k]=(seen[k]||0)+1; marks.push(m); });
  return marks.map(function(m){
    var raw=m.getAttribute("data-sub"), k=subKey(raw), txt=raw;
    nth[k]=(nth[k]||0)+1;
    if(seen[k]>1){ txt=raw+" (copy "+nth[k]+" of "+seen[k]+" of this sub-item)"; }
    return {m:m, raw:raw, txt:txt};
  });
}
function subApproveBtn(m,txt,on){
  var todo=subIsTodo(m.closest("article.entry,.entry"));
  m.setAttribute("data-send",(todo?"DONE: ":"APPROVED: ")+txt);
  var btn=m.querySelector("button[data-approve-sub]");
  if(!btn){
    btn=document.createElement("button"); btn.type="button";
    btn.className="nbtn act sub-approve"+(todo?" sub-done":""); btn.setAttribute("data-approve-sub","1");
    m.appendChild(btn);
    
    var ib=document.createElement("button"); ib.type="button"; ib.className="nbtn sub-instruct";
    ib.setAttribute("data-box-instruct","1"); ib.textContent="Instruct";
    ib.setAttribute("aria-label","Instruct on this box: "+boxPlain(txt));
    m.appendChild(ib);
  }
  btn.disabled=on;
  if(todo){ btn.textContent=on?"Done \u2713":"Done";
    btn.setAttribute("aria-label",(on?"Marked done: ":"Mark done: ")+txt); }
  else{ btn.textContent=on?"Approved \u2713":"Approve";
    btn.setAttribute("aria-label",(on?"Approved: ":"Approve: ")+txt); }
  return btn;
}

function subMasterDone(ent,open){
  if(!subIsTodo(ent)){return;}
  ent.querySelectorAll('.mk-btn[data-mark="done"]').forEach(function(b){
    if(open>0){ b.classList.add("mk-wait");
      b.title=open+" box"+(open===1?" is":"es are")+" still open. Click to close it anyway."; }
    else{ b.classList.remove("mk-wait");
      b.title=b.getAttribute("data-title-on")||b.title; } });
}"""

JS = r"""
(function(){
var cache={}, view="__plate__", cur=null, obs=null, spyHash=null;

var PW=window.__perf?window.__perf.wrap:function(n,f){return f;};
load=PW("load",load); route=PW("route",route); noteReload=PW("noteReload",noteReload);
entryPatch=PW("entryPatch",entryPatch); entryInsert=PW("entryInsert",entryInsert);
revCheck=PW("revCheck",revCheck); apply=PW("apply",apply); obShowAll=PW("obShowAll",obShowAll);
nsPaint=PW("nsPaint",nsPaint); markPaint=PW("markPaint",markPaint); mark=PW("mark",mark);
spy=PW("spy",spy); draftRestore=PW("draftRestore",draftRestore); starPaint=PW("starPaint",starPaint);
todayRefresh=PW("todayRefresh",todayRefresh); noteWire=PW("noteWire",noteWire);
obShow=PW("obShow",obShow); obSend=PW("obSend",obSend); obDone=PW("obDone",obDone);
obPut=PW("obPut",obPut); todayBadge=PW("todayBadge",todayBadge); nsTag=PW("nsTag",nsTag);
entrySettled=PW("entrySettled",entrySettled); tailAdd=PW("tailAdd",tailAdd);
var railE=document.getElementById("rail-entries"),
    pane=document.getElementById("pane"),
    railD=document.getElementById("rail-docs"),
    q=document.getElementById("q"),
    scopeAll=document.getElementById("scope-all"),
    prioSel=document.getElementById("prio"),
    countEl=document.getElementById("count");
var filt="all";

function setCol(c){ if(window.matchMedia("(max-width:820px)").matches){
  document.body.setAttribute("data-col",c);} }

window.readerSetCol=setCol;
window.readerForget=function(v){ forget(v); };

/* ---- scrollspy: the rail highlights whatever is being read ---- */
function spy(){
  if(obs){obs.disconnect();}
  var seen={};
  obs=new IntersectionObserver(function(es){
    es.forEach(function(e){ seen[e.target.id]=e.isIntersecting?e.intersectionRatio:-1; });
    if(pin){return;}   /* a jump is settling - see jump() */
    var best=null,bv=-1;
    Object.keys(seen).forEach(function(k){ if(seen[k]>bv){bv=seen[k];best=k;} });
    if(best&&bv>0){mark(best);}
  },{root:pane,rootMargin:"-8% 0px -70% 0px",threshold:[0,.01,.25,1]});
  pane.querySelectorAll(".entry").forEach(function(n){obs.observe(n);});
}
function mark(dom){
  if(cur===dom){return;} cur=dom;
  railE.querySelectorAll(".ebtn.cur").forEach(function(b){b.classList.remove("cur");});
  var b=railE.querySelector('[data-goto="'+CSS.escape(dom)+'"]');
  if(b){ b.classList.add("cur");
    var br=b.getBoundingClientRect(), rr=railE.getBoundingClientRect();
    if(br.top<rr.top+30||br.bottom>rr.bottom-10){
      b.scrollIntoView({block:"center"});}
  }
  
  var e=document.getElementById(dom);
  if(e){ var d=e.getAttribute("data-doc"), i=e.getAttribute("data-id");
    hashOwe("#"+d+"/"+i); savePlace(); }
}

var HASH_OWED=null;
function hashOwe(h){
  spyHash=h;
  HASH_OWED=(location.hash===h)?null:h;
  try{ tabTitle(); }catch(x){}
}
function hashFlush(){
  var h=HASH_OWED; HASH_OWED=null;
  if(h&&h!==location.hash){ history.replaceState(null,"",h); spyHash=location.hash; }
}
document.addEventListener("visibilitychange",function(){ if(document.hidden){ hashFlush(); } });
window.addEventListener("blur",hashFlush);
window.addEventListener("pagehide",hashFlush);
window.addEventListener("beforeunload",hashFlush);

function noteWire(root){
  if(!NOTE_TOKEN){return;}
  root.querySelectorAll(".notes").forEach(function(sec){
    if(sec.getAttribute("data-wired")){return;}
    sec.setAttribute("data-wired","1");
    sec.classList.add("live");
    sec.querySelectorAll(".note").forEach(noteActs);
    var row=document.createElement("div"); row.className="note-acts";
    row.setAttribute("data-note-tools","1");
    var add=document.createElement("button");
    add.type="button"; add.className="nbtn"; add.setAttribute("data-note-add","1");
    add.textContent=sec.querySelector(".note")?"Add another note":"Add a note";
    row.appendChild(add);
    
    var ins=document.createElement("button");
    ins.type="button"; ins.className="nbtn act"; ins.setAttribute("data-instruct-add","1");
    
    ins.textContent="Instruct "+sec.getAttribute("data-notes-doc");
    row.appendChild(ins);
    
    var apa=document.createElement("button");
    apa.type="button"; apa.className="nbtn act"; apa.setAttribute("data-approve-all","1");
    apa.textContent="Approve all recommendations";
    row.appendChild(apa);
    
    var ent=sec.closest(".entry");
    if(docInsItem(ent)){
      var live=sec.querySelector('.note[data-kind="instruction"]');
      var wd=document.createElement("button"); wd.type="button";
      wd.className="nbtn danger";
      wd.setAttribute("data-docins-del",live?live.getAttribute("data-nid"):"");
      wd.textContent="Delete this instruction";
      row.appendChild(wd);
    }
    sec.appendChild(row);
    subPaint(sec.closest(".entry"));
  });
}

__SUB_APPROVE_SHARED__
function subPaint(ent){
  if(!ent||!NOTE_TOKEN){return;}
  var sec=ent.querySelector(".notes[data-wired]");
  if(!sec){return;}
  
  var apall=sec.querySelector("[data-approve-all]");
  
  if(apall){ apall.style.display=(!subIsTodo(ent)&&ent.querySelector(".subap[data-sub]:not(.notes .subap)"))?"":"none"; }
  var done={};
  sec.querySelectorAll('.note[data-kind="instruction"] .note-b').forEach(function(b){
    var k=subKey(b.getAttribute("data-raw")||b.textContent); done[k]=1;
    
    if(k.indexOf("Approve: ")===0){ done["APPROVED: "+k.slice(9)]=1; } });
  
  var pre=subPrefix(ent), open=0;
  
  var ticking={}, eDoc=ent.getAttribute("data-doc")||"", eId=ent.getAttribute("data-id")||"";
  if(subIsTodo(ent)){ obAll().forEach(function(r){
    if(r.path==="/today"&&r.act==="tick"&&r.doc===eDoc&&r.id===eId){ ticking[subKey(r.box)]=1; } }); }
  subApproveMarks(ent,function(m){ return !!m.closest(".notes"); }).forEach(function(x){
    var on=!!done[subKey(pre+x.txt)];
    if(!on){ open++; }
    var b=subApproveBtn(x.m,x.txt,on);
    if(!on&&ticking[subKey(x.m.getAttribute("data-sub"))]){ b.disabled=true; b.textContent="Saving..."; }
  });
  subMasterDone(ent,open);
}
function subPaintAll(){
  pane.querySelectorAll("article.entry").forEach(subPaint);
}

function approveSend(sec,text){
  var box=document.createElement("div"); box.className="note-edit instruct";
  box.setAttribute("data-nid",""); box._initial="";
  obSave(box,sec,"/instruct",text);
  subPaint(sec.closest(".entry"));
}
function noteSection(el){ return el.closest?el.closest(".notes"):null; }
/* One note's own buttons. A note still in the outbox (data-ob, no id yet) gets none. */
function noteActs(n){
  if(!n.getAttribute("data-nid")){return;}
  var a=document.createElement("div"); a.className="note-acts";
  a.innerHTML='<button type="button" class="nbtn" data-note-edit>Edit</button>'+
    '<button type="button" class="nbtn danger" data-note-del>Delete</button>';
  // A seen note is collapsed to its header; its Edit/Delete belong inside the fold.
  (n.querySelector("details.note-fold")||n).appendChild(a);
  
  n.querySelectorAll(".note-img").forEach(function(im){
    var x=document.createElement("button"); x.type="button";
    x.className="nbtn danger"; x.setAttribute("data-img-del","1");
    x.textContent="Remove image"; im.insertAdjacentElement("afterend",x);
  });
}

function docInsItem(ent){
  return !!ent&&ent.getAttribute("data-ins-item")==="1";
}

function docInsConfirm(doc,n){
  if(n>1){
    return "Delete this instruction item and all "+n+" instructions on it? They are kept for "+
      "the record, each marked deleted, with a note saying so, and the W item moves to §99 as "+
      "\"Deleted with no action\". If "+doc+" has already been shown them, they may be acting "+
      "on them now - deleting them does not tell them to stop.";
  }
  return "Delete this instruction? It is kept for the record, marked deleted with a note "+
    "saying so, and its W item moves to §99 as \"Deleted with no action\". If "+doc+
    " has already been shown it, they may be acting on it now - deleting it does not tell "+
    "them to stop.";
}

function docInsWhy(why){
  return /(^|[\s(`])--[a-z]/.test(why||"")
    ? "the server would not delete this item as it now stands. Reload the page to see it as it is"
    : why;
}

var DK="claude-orchdoc-reader-draft|", orphans={};
function draftKey(kind,forId,nid){ return DK+kind+"|"+forId+"|"+(nid||""); }
function boxKind(b){ return b.classList.contains("instruct")?"instruct":"note"; }

function boxInsSec(box){
  var ent=box._box!=null&&box.closest?box.closest(".entry"):null;
  return ent?ent.querySelector(".notes[data-wired]")||ent.querySelector(".notes[data-notes-for]"):null;
}
function draftMeta(box){
  var isBox=box._box!=null, sec=isBox?boxInsSec(box):noteSection(box);
  if(!sec){return null;}
  return {kind:isBox?"boxins":boxKind(box),forId:sec.getAttribute("data-notes-for")||"",
          doc:sec.getAttribute("data-notes-doc")||"",id:sec.getAttribute("data-notes-id")||"",
          nid:isBox?box._box:(box.getAttribute("data-nid")||"")};
}
/* The marker of the open box whose text is `raw`, in the entry that holds `sec`, or null. */
function boxMarkFor(sec,raw){
  var ent=sec&&sec.closest(".entry"), hit=null;
  if(!ent){return null;}
  [].slice.call(ent.querySelectorAll(".subap[data-sub],.subdo[data-sub]")).some(function(x){
    if(x.getAttribute("data-sub")===raw&&!x.closest(".notes")){ hit=x; return true; } return false; });
  return hit;
}
function draftAll(){
  var out=[];
  try{ var ls=window.localStorage;
    for(var i=0;i<ls.length;i++){ var k=ls.key(i);
      if(k&&k.indexOf(DK)===0){
        try{ var v=JSON.parse(ls.getItem(k)); if(v&&v.text){ v.key=k; out.push(v); } }
        catch(e){} } }
  }catch(e){}
  return out.sort(function(a,b){ return (a.t||0)-(b.t||0); });
}
function draftGet(k){
  try{ var v=JSON.parse(window.localStorage.getItem(k)||"null"); if(v){v.key=k;} return v; }
  catch(e){ return null; }
}
function unsaved(box){
  var ta=box.querySelector("textarea");
  return !!ta&&!!ta.value.trim()&&ta.value!==(box._initial||"");
}
/* False only when the browser refused to store it. `pending` marks a save or send in flight,
   so a reset during it restores the text with a warning that it may already be in the entry. */
function draftPut(box,pending){
  var m=draftMeta(box), ta=box.querySelector("textarea"), ok=true;
  if(!m||!ta){return false;}
  var k=draftKey(m.kind,m.forId,m.nid), init=box._initial||"";
  try{
    if(!unsaved(box)){ window.localStorage.removeItem(k); }
    else{ m.text=ta.value; m.initial=init; m.t=Date.now(); m.pending=!!pending;
          
          m.cid=box._cid||""; m.cidText=box._cidText==null?"":box._cidText;
          window.localStorage.setItem(k,JSON.stringify(m)); }
  }catch(e){ ok=false; }
  draftBar();
  return ok;
}
function draftDel(box){
  var m=draftMeta(box);
  if(!m){return;}
  try{ window.localStorage.removeItem(draftKey(m.kind,m.forId,m.nid)); }catch(e){}
  draftBar();
}
function findBox(sec,kind,nid){
  if(kind==="boxins"){ var mk=boxMarkFor(sec,nid||"");
    return mk&&mk._boxEd&&mk._boxEd.parentNode?mk._boxEd:null; }
  var bs=sec.querySelectorAll(".note-edit");
  for(var i=0;i<bs.length;i++){
    if(bs[i].querySelector("textarea")&&boxKind(bs[i])===kind&&
       (bs[i].getAttribute("data-nid")||"")===(nid||"")){ return bs[i]; } }
  return null;
}
function secFor(root,forId){
  if(root===pane){ tailNeedDom(forId); }
  var all=root.querySelectorAll(".notes[data-notes-for]");
  for(var i=0;i<all.length;i++){
    if(all[i].getAttribute("data-notes-for")===forId){ return all[i]; } }
  return null;
}

function dropReceipts(sec){
  sec.querySelectorAll(".note-edit").forEach(function(b){
    if(!b.querySelector("textarea")){ b.parentNode.removeChild(b); } });
}
function draftRestore(root){
  if(!NOTE_TOKEN){return;}
  draftAll().forEach(function(d){
    var sec=secFor(root,d.forId);
    if(!sec||!sec.getAttribute("data-wired")){return;}
    var isBox=d.kind==="boxins", bmk=isBox?boxMarkFor(sec,d.nid||""):null;
    if(isBox&&!bmk){  /* the box is gone: the draft bar lists it, with its text */
      orphans[d.key]="That box is not on "+d.id+" now. Copy your text from here, then Discard, "+
        "or send it with the entry's own Instruct."; return; }
    var box=findBox(sec,d.kind,d.nid)||(isBox?boxEditor(bmk,true):d.kind==="instruct"?instructEditor(sec,true)
                                       :noteEditor(sec,d.nid,d.initial,true));
    var ta=box.querySelector("textarea");
    ta.value=d.text; box._initial=d.initial||"";
    if(d.cid){ box._cid=d.cid; box._cidText=d.cidText; }
    var act=d.kind==="instruct"||isBox?"sent":"saved";
    var msg=(!isBox&&d.nid&&!sec.querySelector('.note[data-nid="'+d.nid+'"]'))
      ? "Restored from this browser. The note you were editing is no longer on this entry, "+
        "so saving it will fail: copy your text, then Cancel."
      : d.pending
      ? "Restored from this browser. The page was reset while this was being "+act+", so it "+
        "may already be in the entry. Check the notes above before you "+
        (act==="sent"?"send":"save")+" it again."
      : "Restored from this browser: you typed this before the page was reset. It is not "+
        act+" yet.";
    var r=box.querySelector(".note-restored");
    if(!r){ r=document.createElement("div"); r.className="note-restored";
            box.insertBefore(r,ta); }
    r.textContent=msg;
    
    if(!isBox&&d.pending&&d.cid&&!(d.nid&&!sec.querySelector('.note[data-nid="'+d.nid+'"]'))){
      r.textContent="Restored from this browser. The page was reset while this was being "+act+
        "; checking whether it arrived...";
      nsCheckRestored(d);
    }
  });
  draftBar();
}
function draftLabel(d){
  if(d.kind==="boxins"){ return "Instruction to "+d.doc+" on a box of "+d.id+": "+boxPlain(d.nid).slice(0,60); }
  return d.kind==="instruct"?"Instruction to "+d.doc+" on "+d.id
    : d.nid?"Edit of note "+d.nid+" on "+d.doc+" "+d.id : "Note on "+d.doc+" "+d.id;
}
function draftBar(){
  var bar=document.getElementById("draft-bar");
  if(!bar){ bar=document.createElement("div"); bar.id="draft-bar"; bar.hidden=true;
            document.body.appendChild(bar); }
  var away=NOTE_TOKEN?draftAll().filter(function(d){
    var s=secFor(pane,d.forId); return !(s&&findBox(s,d.kind,d.nid)); }):[];
  var h="";
  if(away.length){
    h='<div class="dh">Typed here, not saved or sent yet</div>';
    away.forEach(function(d){
      var k=esc(d.key).replace(/"/g,"&quot;"), when="";
      try{ when=new Date(d.t||0).toLocaleString([],{month:"short",day:"numeric",
             hour:"numeric",minute:"2-digit"}); }catch(e){}
      h+='<div class="di"><span class="dl">'+esc(draftLabel(d))+
         ' <span class="dt">'+esc(when)+'</span></span>'+
         '<button type="button" class="nbtn primary" data-draft-open="'+k+'">Open</button>'+
         '<button type="button" class="nbtn" data-draft-drop="'+k+'">Discard</button>'+
         (orphans[d.key]?'<div class="dg">'+esc(orphans[d.key])+'</div>'+
           '<textarea readonly>'+esc(d.text)+'</textarea>':'')+'</div>';
    });
  }
  if(bar._h===h){return;}
  bar._h=h; bar.innerHTML=h; bar.hidden=!h;
}

function draftOpen(k){
  var d=draftGet(k);
  if(!d){ draftBar(); return; }
  load(d.doc,function(){
    var sec=secFor(pane,d.forId);
    if(!sec){
      orphans[k]=d.id+" is not in the "+d.doc+" document any more, so there is nowhere to "+
        "put this. Copy your text from here, then Discard.";
      barReset(); return; }
    delete orphans[k];
    jump(d.forId,0);
    window.setTimeout(function(){
      var box=findBox(sec,d.kind,d.nid), e=document.getElementById(d.forId);
      if(!box||!e){return;}
      jump(d.forId,Math.max(0,box.getBoundingClientRect().top-e.getBoundingClientRect().top-120));
      var ta=box.querySelector("textarea");
      try{ ta.focus({preventScroll:true}); }catch(x){ ta.focus(); }
    },150);
  },true);
}
function barReset(){ var b=document.getElementById("draft-bar"); if(b){b._h=null;} draftBar(); }
function draftDrop(k){
  var d=draftGet(k);
  if(!d){ barReset(); return; }
  var peek=d.text.length>160?d.text.slice(0,160)+"...":d.text;
  if(!window.confirm("Discard this text? It was never saved or sent, and it cannot be "+
                     "brought back.\n\n"+peek)){return;}
  try{ window.localStorage.removeItem(k); }catch(e){}
  delete orphans[k];
  var s=secFor(pane,d.forId), b=s&&findBox(s,d.kind,d.nid);
  if(b){ b.parentNode.removeChild(b); }
  barReset();
}

function noteEditor(sec,nid,initial,quiet){
  var had=findBox(sec,"note",nid);
  if(had){ if(!quiet){ had.querySelector("textarea").focus(); } return had; }
  dropReceipts(sec);
  var box=document.createElement("div");
  box.className="note-edit"; box.setAttribute("data-nid",nid||"");
  box._initial=initial||"";
  box.innerHTML=(nid?'<div class="ehead">Editing '+esc(nid)+'</div>':'')+
    '<textarea></textarea><div class="note-acts">'+
    '<button type="button" class="nbtn primary" data-note-save>Save</button>'+
    '<button type="button" class="nbtn" data-note-cancel>Cancel</button></div>'+
    '<div class="note-hint">Saved into the OrchDoc itself, so the orchestrator who owns '+
    'this entry sees it. Paragraphs, line breaks, lists and indentation are kept as you type them.</div>';
  var ta=box.querySelector("textarea");
  ta.value=initial||"";
  sec.insertBefore(box,sec.querySelector("[data-note-tools]"));
  if(!quiet){ ta.focus(); ta.setSelectionRange(ta.value.length,ta.value.length); }
  return box;
}

function instructEditor(sec,quiet){
  var had=findBox(sec,"instruct","");
  if(had){ if(!quiet){ had.querySelector("textarea").focus(); } return had; }
  dropReceipts(sec);
  var who=sec.getAttribute("data-notes-doc"), id=sec.getAttribute("data-notes-id");
  var box=document.createElement("div");
  box.className="note-edit instruct"; box.setAttribute("data-nid",""); box._initial="";
  box.innerHTML='<div class="ihead">Instruction to '+who+' on '+id+'</div>'+
    '<textarea></textarea><div class="note-acts">'+
    '<button type="button" class="nbtn act" data-instruct-save>Send the instruction'+
    '</button>'+
    '<button type="button" class="nbtn" data-note-cancel>Cancel</button></div>'+
    '<div class="note-hint">This does two things. It writes the instruction into this '+
    'entry, the same way a note is written, so it survives whether or not anything is '+
    'running. And '+who+'\u2019s session cannot finish a round without being shown it \u2014 '+
    'the Stop hook that runs at every turn boundary blocks them until they acknowledge it. '+
    'Nothing is sent anywhere. One instruction is one line \u2014 line breaks become '+
    'spaces.</div>';
  var ta=box.querySelector("textarea");
  sec.insertBefore(box,sec.querySelector("[data-note-tools]"));
  if(!quiet){ ta.focus(); }
  return box;
}

function boxFull(r){ return r.box?"Instruction on box: "+String(r.box).replace(/\s+/g," ").trim()+"\n"+r.text:r.text; }

function boxPlain(s){
  return String(s||"").replace(/\[([^\]]*)\]\([^)]*\)/g,"$1").replace(/\*\*|__|~~|`/g,"")
    .replace(/(^|[^\w*])\*(?=\S)([^*]*?\S)\*(?![\w*])/g,"$1$2")
    .replace(/(^|[^\w])_(?=\S)([^_]*?\S)_(?!\w)/g,"$1$2").replace(/\s+/g," ").trim();
}
function boxEditor(m,quiet){
  var had=m._boxEd;
  if(had&&had.parentNode){ if(!quiet){ had.querySelector("textarea").focus(); } return had; }
  var raw=m.getAttribute("data-sub")||"", box=document.createElement("div");
  box.className="note-edit instruct box-ins"; box.setAttribute("data-nid",""); box._initial="";
  box._box=raw; box._mark=m;
  var h=document.createElement("div"); h.className="ihead";
  h.textContent="Instruction on box: "+boxPlain(raw); box.appendChild(h);
  box.appendChild(document.createElement("textarea"));
  var acts=document.createElement("div"); acts.className="note-acts";
  acts.innerHTML='<button type="button" class="nbtn act" data-boxins-send>Send the instruction</button>'+
    '<button type="button" class="nbtn" data-boxins-cancel>Cancel</button>';
  box.appendChild(acts);
  var host=m.closest("li")||m.parentNode; host.appendChild(box);
  m._boxEd=box;
  if(!quiet){ box.querySelector("textarea").focus(); }
  return box;
}

function instructDone(box,j,forId){
  if(box&&box.parentNode){ box.parentNode.removeChild(box); }
  noteLandingWarnings(forId,(j&&j.nid)||"",j,"Sent");
}
function esc(t){ var d=document.createElement("div"); d.textContent=t==null?"":t;
  return d.innerHTML; }
function noteSay(box,cls,msg){
  var old=box.querySelector(".note-err,.note-ok");
  if(old){old.parentNode.removeChild(old);}
  var d=document.createElement("div"); d.className=cls; d.textContent=msg;
  box.appendChild(d); return d;
}

function noteLandingWarnings(forId,nid,j,verb){
  if(!j){return;}
  var stuck=j.stuck||[];
  if(j.landed!==false&&!stuck.length){return;}
  var sec=document.querySelector('[data-notes-for="'+forId+'"]');
  if(!sec){return;}
  var tools=sec.querySelector("[data-note-tools]");
  function place(d){ if(tools){ sec.insertBefore(d,tools); } else { sec.appendChild(d); } }
  if(j.landed===false){
    var d=document.createElement("div"); d.className="note-err note-unlanded";
    d.textContent=verb+" on this computer but NOT on main: "+
      (j.land_detail||"no reason was given")+
      "  A session working from main will not see it until it lands.";
    var n=nid?sec.querySelector('.note[data-nid="'+nid+'"]'):null;
    if(n){ n.appendChild(d); } else { place(d); }
  }
  if(stuck.length){
    var s=document.createElement("div"); s.className="note-err note-stuck";
    s.textContent="Still on this computer only, NOT on main: "+
      stuck.map(function(x){ return (x.nid||"?")+" ("+(x.why||"no reason given")+")"; })
        .join("; ")+"  A session working from main will not see "+
      (stuck.length>1?"these":"this")+".";
    place(s);
  }
}

__TOKEN_REFRESH_SHARED__
function refreshToken(stale,ok,bad){
  refreshTokenFrom(typeof NOTE_TOKEN==="string"?NOTE_TOKEN:"",
    function(){ return fetchWithin("/",{cache:"no-store"},FETCH_LOAD_MS,function(r){ return r.text(); }); },
    stale,ok,bad);
}
window.__refreshToken=refreshToken;

function notePost(body,onOk,onErr,path,onWait){
  var p=path||"/note", cid=null, settled=false;
  if(CID_ROUTES[p]){ body=Object.assign({},body); if(!body.cid){ body.cid=newCid(); }
    cid=body.cid; }
  function ok(j){ if(settled){return;} settled=true;
    /* A save queued for GitHub: the indicator at the bottom left and the note's tag follow it. */
    noteStateSaved(body,p,j);
    if(j&&j.queued&&window.landingPoke){window.landingPoke();}
    onOk(j); }
  function err(why,j){ if(settled){return;} settled=true; onErr(why,j); }
  
  function send(b,retried){
    fetchWithin(p,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(b)},cid?FETCH_SAVE_MS:FETCH_WRITE_MS,
      function(r){return r.json().then(function(j){return {s:r.status,j:j};});})
      .then(function(x){
        if(x.s===403&&!retried&&typeof b.token==="string"
           &&/bad or missing token/.test((x.j&&x.j.error)||"")){
          refreshToken(b.token,function(t){ NOTE_TOKEN=t;
            send(Object.assign({},b,{token:t}),true); },
            function(){ err((x.j&&x.j.error)||"refused: bad or missing token"); });
          return; }
        if(x.j&&x.j.pending&&cid){ if(onWait){onWait();} sentWait(cid,ok,err); return; }
        if(x.j&&x.j.ok){ok(x.j);}
        else{err((x.j&&x.j.error)||("the server refused it ("+x.s+")"),x.j);}})
      .catch(function(e){
        if(settled){ if(window.console){console.error(e);} return; }
        /* The answer was lost, which says nothing about the save: ask what became of it. */
        if(cid){ if(onWait){onWait();}
          sentWait(cid,ok,err,"could not reach the reader's server: "+e); }
        else{ err("could not reach the reader's server: "+e); } });
  }
  send(body,false);
}

function noteReload(dom,then){
  delete cache[view]; delete asking[view];   /* what forget() does: read it again from disk */
  var v=view, off=offIn(dom); view=null;
  load(v,function(){ if(dom){jump(dom,off);} if(then){then();} },true);
}

var OB="claude-orchdoc-reader-outbox|", OBM={}, OBBUSY={}, STALE={};
var OB_TITLE="On its way to the OrchDoc on this computer. You can keep working: this tag "+
  "reads saved once it is written there, and landed once it is on GitHub.";
var OB_WHO={"/note":"Note from the human","/instruct":"Instruction from the human"};
function obPut(r){ OBM[r.cid]=r;
  try{ window.localStorage.setItem(OB+r.cid,JSON.stringify(r)); }catch(e){} }
/* Stored again, then read back: false when the browser holds no copy of this save, so that
   leaving the page would lose it. */
function obKept(r){ obPut(r);
  try{ return window.localStorage.getItem(OB+r.cid)!==null; }catch(e){ return false; } }
function obDel(cid){ delete OBM[cid];
  try{ window.localStorage.removeItem(OB+cid); }catch(e){} }
function obAll(){
  var out={}, k, i;
  for(k in OBM){ out[k]=OBM[k]; }
  try{ var ls=window.localStorage;
    for(i=0;i<ls.length;i++){ k=ls.key(i);
      if(k&&k.indexOf(OB)===0){
        try{ var v=JSON.parse(ls.getItem(k)); if(v&&v.cid&&!out[v.cid]){ out[v.cid]=v; } }
        catch(e){} } } }catch(e){}
  return Object.keys(out).map(function(c){ return out[c]; })
    .sort(function(a,b){ return (a.t||0)-(b.t||0); });
}
function obEntrySel(slug,id){
  tailNeed(slug,id);   
  return 'article.entry[data-doc="'+CSS.escape(slug||"")+'"][data-id="'+CSS.escape(id||"")+'"]';
}
/* The change on screen, in its entry, with where it is. */
function obShow(r,state,text,title){
  state=state||"sending"; text=text||(r.tries?"sending (trying again)":"sending");
  title=title||OB_TITLE;
  if(r.path==="/today"){
    var e=r.id&&pane.querySelector(obEntrySel(r.doc,r.id));
    if(e){ nsTag(e,state,text,title); }
    return; }
  if(r.path==="/instruct-doc"){
    var say=document.querySelector("#docins .docins-say");
    if(say&&view===r.doc){ say.innerHTML='<span class="note-state" data-state="'+esc(state)+
      '">'+esc(text)+'</span> Instruction for '+esc(r.doc)+': '+esc(nsClip(r.text,80))+
      ' - you can keep working.'; }
    return; }
  var sec=secFor(pane,r.forId);
  if(!sec){return;}
  var n=r.nid?sec.querySelector('.note[data-nid="'+CSS.escape(r.nid)+'"]')
             :sec.querySelector('.note[data-ob="'+CSS.escape(r.cid)+'"]');
  if(!n&&r.nid){return;}
  if(!n){
    n=document.createElement("div");
    n.className="note ob-note"+(r.path==="/instruct"?" instruct":"");
    n.setAttribute("data-ob",r.cid);
    n.setAttribute("data-kind",r.path==="/instruct"?"instruction":"note");
    n.innerHTML='<div class="note-h"><span class="note-who">'+esc(OB_WHO[r.path]||"the human")+
      '</span></div><div class="note-b"></div>';
    var all=sec.querySelectorAll(".note"), last=all.length?all[all.length-1]:null;
    sec.insertBefore(n,last?last.nextSibling:sec.firstChild);
    sec.classList.remove("empty");
  } else { n.setAttribute("data-ob",r.cid); }
  var b=n.querySelector(".note-b"), shown=boxFull(r);
  if(b&&b.textContent!==shown){ b.textContent=shown; b.setAttribute("data-raw",shown); }
  nsTag(n,state,text,title);
  obDedupe();
}

function obDedupe(){
  /* The TYPED text (data-raw), not textContent: a saved body draws a link as its label and a
     picture as no text at all, so the two textContents differ. Line ends and outer space are
     what the server may change. */
  function typed(n){ var b=n.querySelector(".note-b");
    return b?String(b.getAttribute("data-raw")||b.textContent).replace(/\r\n?/g,"\n").trim():""; }
  [].slice.call(pane.querySelectorAll(".note[data-ob]:not([data-nid])")).forEach(function(p){
    var sec=p.parentNode, t=typed(p), dup=false;
    if(sec&&t){ [].slice.call(sec.querySelectorAll(".note[data-nid]")).forEach(function(n){
      if(typed(n)===t){ dup=true; } }); }
    if(dup){ p.setAttribute("data-dup","1"); } else { p.removeAttribute("data-dup"); }
  });
}
function obShowAll(){ obAll().forEach(function(r){ obShow(r); }); obDedupe(); subPaintAll(); }
/* Into the outbox, the editor closed, the change on screen, and on its way. */
function obSave(box,sec,path,txt){
  var r={cid:boxCid(box,txt),path:path,doc:sec.getAttribute("data-notes-doc")||"",
         id:sec.getAttribute("data-notes-id")||"",forId:sec.getAttribute("data-notes-for")||"",
         nid:path==="/note"?(box.getAttribute("data-nid")||""):"",text:txt,
         initial:box._initial||"",t:Date.now()};
  if(box._box&&path==="/instruct"){ r.box=box._box; }  
  obPut(r); draftDel(box);
  if(box.parentNode){ box.parentNode.removeChild(box); }
  obShow(r); obSend(r);
}
function obSend(r){
  if(OBBUSY[r.cid]){return;}
  OBBUSY[r.cid]=1;
  var body={token:NOTE_TOKEN,doc:r.doc,cid:r.cid,bg:1};
  if(r.path==="/today"){ body.act=r.act;
    if(r.id){ body.id=r.id; }
    if(r.act==="add"){ body.text=r.text; body.repeat=r.repeat; }
    if(r.act==="priority"){ body.choice=r.choice; }
    if(r.act==="status"){ body.choice=r.choice; body.reason=r.reason||"";
      if(r.close){ body.close=r.close; } }
    if(r.act==="unstatus"){ body.undo=r.undo; }
    if(r.act==="tick"){ body.box=r.box; } }
  else { body.text=r.text;
    if(r.box){ body.box=r.box; }
    if(r.path!=="/instruct-doc"){ body.id=r.id; }
    if(r.path==="/note"){ body.nid=r.nid||""; } }
  notePost(body,function(j){ delete OBBUSY[r.cid]; obDel(r.cid); obDone(r,j); },
    function(why,j){ delete OBBUSY[r.cid];
      /* Not refused, only not delivered: it stays in the outbox and goes again. */
      if(/could not reach|never reached the writer/.test(why||"")){
        r.tries=(r.tries||0)+1; obPut(r);
        obShow(r,"sending","sending (trying again)",OB_TITLE+" The last try did not reach "+
          "the server: "+why);
        setTimeout(function(){ if(OBM[r.cid]){ obSend(r); } },
                   Math.min(30000,2000*Math.pow(2,Math.min(r.tries,4))));
        return; }
      obDel(r.cid); obRefused(r,why,j); subPaintAll(); },r.path);
}

function obStale(){
  Object.keys(cache).forEach(function(k){ if(k===view){ STALE[k]=1; } else { forget(k); } });
}
/* After a write: the entry drawn again, or, when it is on screen and that failed, the view. */
function afterWrite(slug,id,forId,then){
  obStale();
  if(!pane.querySelector(obEntrySel(slug,id))){ if(then){then();} return; }
  entryPatch(slug,id,function(ok){
    if(ok){ if(then){then();} return; }
    delete STALE[view]; noteReload(forId,then); });
}

function obAnswered(r,j){
  if(!j||r.path==="/instruct-doc"||(r.path==="/today"&&(r.act==="status"||r.act==="unstatus"))){
    return; }
  var st=j.queued?"saved":j.landed===true?"landed":j.landed===false?"failing":"saved";
  obShow(r,st,st==="failing"?"saved, not landed":st,
    st==="landed"?"Committed and pushed to GitHub main.":SAVED_TITLE+(st==="failing"?
      "Not on GitHub: "+(j.land_detail||""):"Being committed and pushed to GitHub."));
}
function obDone(r,j){
  obAnswered(r,j);
  if(r.path==="/today"&&(r.act==="status"||r.act==="unstatus")){
    
    var mk=r.doc+"|"+r.id;
    if(r.act==="status"){ MARKED[mk]={label:r.choice,undo:(j&&j.undo)||null}; }
    else { delete MARKED[mk]; }
    obStale();
    entryPatch(r.doc,r.id,function(ok){ if(!ok){ todayRefresh(); return; } todayBadge();
      nsPaint(); });
    return; }
  if(r.path==="/today"&&r.act==="tick"){
    
    obStale();
    entryPatch(r.doc,r.id,function(ok){ if(!ok){ todayRefresh(); return; } subPaintAll(); nsPaint(); });
    return; }
  if(r.path==="/today"){
    obStale();
    
    if(view===TODAY||r.act==="add"||r.tgt||(r.choice&&/^Don/.test(r.choice))||
       (r.act!=="priority"&&pane.querySelector(".today-strip"))||!pane.querySelector(obEntrySel(r.doc,r.id))){
      todayRefresh(); return; }
    entryPatch(r.doc,r.id,function(ok){ if(!ok){ todayRefresh(); return; } todayBadge();
      nsPaint(); });
    return; }
  if(r.path==="/instruct-doc"){
    obStale();
    var id=j.id||"", where=j.landed===false
      ? " It is on this computer only, NOT on main: "+(j.land_detail||"no reason given")+"."
      : j.queued ? " It reads saved now, and landed once it is on main." : "";
    var s2=document.querySelector("#docins .docins-say");
    if(s2&&view===r.doc){ s2.innerHTML='Sent to '+esc(r.doc)+' as <a href="#'+esc(r.doc)+'/'+
      esc(id)+'">'+esc(id)+'</a>.'+esc(where);
      docinsH(document.getElementById("docins").offsetHeight); }
    
    entryInsert(r.doc,id);
    return; }
  afterWrite(r.doc,r.id,r.forId,function(){
    if(r.path==="/instruct"){ var s=secFor(pane,r.forId);
      if(s){ instructDone(null,j,r.forId); } }
    else { noteLandingWarnings(r.forId,(j&&j.nid)||"",j,"Saved"); }
    obShowAll(); nsPaint(); });
}
function obRefused(r,why,j){
  if(r.path==="/today"&&r.tgt){ todayRefresh(); window.alert("Not changed: "+why); return; }
  if(r.path==="/today"){
    var f=pane.querySelector("form.today-add");
    if(r.act==="add"&&f){ if(!f.text.value){ f.text.value=r.text||""; }
      var fs=f.querySelector(".today-say"); if(fs){ fs.textContent="NOT ADDED \u2014 "+why; }
      return; }
    var e=r.id&&pane.querySelector(obEntrySel(r.doc,r.id));
    if(e){ nsTag(e,"failing","not changed: "+nsClip(why,90),"Not changed: "+why);
      
      if(r.act==="status"&&!r.close&&j&&j.can_override){ mkOverride(e,r,why,j); } }
    else { window.alert("Not changed: "+why); }
    return; }
  if(r.path==="/instruct-doc"){
    try{ if(!window.localStorage.getItem(DIK+r.doc)){
      window.localStorage.setItem(DIK+r.doc,r.text); }
      /* Sent again with the same text, it carries the same id (a repeat writes nothing). */
      window.localStorage.setItem(DIK+r.doc+"|cid",JSON.stringify({cid:r.cid,text:r.text}));
    }catch(e){}
    var w=document.getElementById("docins");
    if(w&&view===r.doc){ var ta=w.querySelector("textarea");
      if(!ta.value){ ta.value=r.text; w.classList.add("open"); }
      w.querySelector(".docins-say").textContent="NOT SENT \u2014 "+why+"  Your text is back "+
        "in the box, and this browser keeps a copy until it is sent."; }
    else { window.alert("The instruction for "+r.doc+" was NOT sent: "+why+
      "\n\nYour text is kept in its box: open "+r.doc+" to send it again."); }
    return; }
  var kind=r.path==="/instruct"?"instruct":"note";
  var msg=(kind==="instruct"?"NOT SENT \u2014 ":"NOT SAVED \u2014 ")+why+
    "  Your text is still here, back in this box, and this browser keeps a copy until it is "+
    (kind==="instruct"?"sent.":"saved.");
  var sec=secFor(pane,r.forId);
  if(!sec||!sec.getAttribute("data-wired")){
    var k=draftKey(kind,r.forId,r.nid);
    try{ window.localStorage.setItem(k,JSON.stringify({kind:kind,forId:r.forId,doc:r.doc,
      id:r.id,nid:r.nid||"",text:boxFull(r),initial:r.initial||"",t:Date.now(),pending:false})); }
    catch(e){}
    orphans[k]=msg; barReset(); return; }
  var ph=sec.querySelector('.note[data-ob="'+CSS.escape(r.cid)+'"]');
  if(ph&&!r.nid){ ph.parentNode.removeChild(ph); }
  function reopen(){
    var s=secFor(pane,r.forId); if(!s){ return; }
    var box, bmk=null, bent=s.closest(".entry");
    if(r.box&&bent){ [].slice.call(bent.querySelectorAll(".subap[data-sub],.subdo[data-sub]")).some(function(x){
      if(x.getAttribute("data-sub")===r.box&&!x.closest(".notes")){ bmk=x; return true; } return false; }); }
    
    box=bmk?boxEditor(bmk,true):kind==="instruct"?instructEditor(s,true):noteEditor(s,r.nid,r.initial,true);
    var ta=box.querySelector("textarea"); ta.value=(r.box&&!bmk)?boxFull(r):r.text; box._initial=r.initial||"";
    /* The same id: if the write did happen after all, Save again is answered as a repeat
       instead of writing it twice. */
    box._cid=r.cid; box._cidText=r.text;
    draftPut(box); noteSay(box,"note-err",msg);
  }
  /* An edit already showed its new text in the note: the entry is drawn again first. */
  if(r.nid){ entryPatch(r.doc,r.id,reopen); } else { reopen(); }
}

/* The entry's row in the list takes the level of the entry just drawn: the attribute the priority
   menu reads, and the small chip. */
function prioRow(slug,id,nav){
  if(!nav){ return; }
  var t=document.createElement("template"); t.innerHTML=String(nav).trim();
  var nw=t.content.querySelector(".ebtn"); if(!nw){ return; }
  
  IDX.forEach(function(r){ if(r.d===slug&&r.i===id){
    r.c=nw.getAttribute("data-sclass"); r.p=nw.getAttribute("data-plate")==="1"?1:0;
    r.df=nw.getAttribute("data-deferred")==="1"?1:0; } });
  var row=railE.querySelector('.ebtn[data-doc="'+CSS.escape(slug)+'"][data-id="'+CSS.escape(id)+'"]');
  if(!row){ return; }
  ["data-status","data-sclass","data-plate","data-deferred"].forEach(function(a){
    var v=nw.getAttribute(a);
    if(v===null){ row.removeAttribute(a); } else { row.setAttribute(a,v); } });
  var dot=row.querySelector(".dot"), ndot=nw.querySelector(".dot");
  if(dot&&ndot){ dot.className=ndot.className; }
  var pin=row.querySelector(".pin"), npin=nw.querySelector(".pin");
  if(pin&&!npin){ pin.parentNode.removeChild(pin); }
  if(!pin&&npin){ row.appendChild(npin); }
  var lv=nw.getAttribute("data-prio");
  if(lv===null){ row.removeAttribute("data-prio"); } else { row.setAttribute("data-prio",lv); }
  var was=row.querySelector(".plv"), now=nw.querySelector(".plv");
  if(was){ was.parentNode.removeChild(was); }
  if(now){ row.insertBefore(now,row.querySelector(".pin")); }
}
function entryPatch(slug,id,cb0){
  
  var called=false;
  function cb(ok,partial,h){ if(called){ return; } called=true; cb0(ok,partial,h); }
  var was=pane.querySelector(obEntrySel(slug,id));
  if(!was){ cb(false); return; }
  
  var asStub=view===slug&&lzIs(was);
  fetchWithin("/entry/"+encodeURIComponent(slug)+"/"+encodeURIComponent(id)+
    (view===slug?(asStub?"?stub=1":""):"?show_doc=1"),{cache:"no-store"},FETCH_LOAD_MS)
  .then(PW("entryPatch.then",function(j){ try{ (function(){
    var old=pane.querySelector(obEntrySel(slug,id));
    if(!old||!j||!j.ok||!j.html){ cb(false); return; }
    /* Filled by a click or a jump while the stub was asked for: the whole entry is drawn. */
    if(j.stub&&!lzIs(old)){ entryPatch(slug,id,cb); return; }
    var t=document.createElement("template"); t.innerHTML=String(j.html).trim();
    var fresh=t.content.querySelector("article.entry");
    if(!fresh){ cb(false); return; }
    
    var boxOpen=!!old.querySelector(".note-edit textarea");
    
    var unsent=[].slice.call(old.querySelectorAll(".note[data-ob]")), pend={};
    obAll().forEach(function(r){ pend[r.cid]=1; });
    var stale=unsent.filter(function(n){
      return !n.getAttribute("data-nid")&&!pend[n.getAttribute("data-ob")]; });
    if(j.h&&stale.length===unsent.length&&(old.getAttribute("data-eh")===j.h||
       (boxOpen&&old.getAttribute("data-ehn")===j.h))){
      stale.forEach(function(n){ var s=n.parentNode; s.removeChild(n);
        s.classList.toggle("empty",!s.querySelector(".note")); });
      entrySettled(old); cb(true,old.getAttribute("data-eh")!==j.h,j.h); return; }
    if(j.h){ fresh.setAttribute("data-eh",j.h); }
    var pr=pane.getBoundingClientRect(), r0=old.getBoundingClientRect(), h0=old.offsetHeight;
    var oa=pane.style.overflowAnchor; pane.style.overflowAnchor="none";
    if(boxOpen){
      old.removeAttribute("data-eh");
      if(j.h){ old.setAttribute("data-ehn",j.h); }
      var os=old.querySelector(".notes"), fsec=fresh.querySelector(".notes");
      if(!os||!fsec){ pane.style.overflowAnchor=oa; cb(false); return; }
      [].slice.call(os.querySelectorAll(":scope > .note")).forEach(function(n){
        n.parentNode.removeChild(n); });
      var at=os.firstChild;
      [].slice.call(fsec.querySelectorAll(":scope > .note")).forEach(function(n){
        os.insertBefore(n,at); if(os.getAttribute("data-wired")){ noteActs(n); } });
      os.classList.toggle("empty",!os.querySelector(".note"));
    } else {
      if(lzIs(fresh)&&old.classList.contains("hid")){ fresh.classList.add("hid"); }
      old.parentNode.replaceChild(fresh,old);
      prioRow(slug,id,j.nav);
      if(obs){ try{ obs.unobserve(old); obs.observe(fresh); }catch(e){} }
      if(LZ.obs){ try{ LZ.obs.unobserve(old); if(lzIs(fresh)){ LZ.obs.observe(fresh); } }catch(e){} }
      delete bodyCache[fresh.id];
      noteWire(fresh); draftRestore(fresh);
      if(cur===fresh.id){ cur=null; mark(fresh.id); }
    }
    
    if(r0.bottom<=pr.top){ pane.scrollTop+=(pane.querySelector(obEntrySel(slug,id)).offsetHeight-h0); }
    pane.style.overflowAnchor=oa;
    entrySettled(boxOpen?old:fresh); cb(true,boxOpen,j.h);
  })(); }catch(e){ if(called){ throw e; } cb(false); } }),function(){ cb(false); });
}

function entryInsert(slug,id,cb0){
  var cb=cb0||function(){};
  function there(){ return !!pane.querySelector(obEntrySel(slug,id)); }
  if(!slug||!id||view!==slug||there()){ cb(view===slug&&there()); return; }
  
  fetchWithin("/entry/"+encodeURIComponent(slug)+"/"+encodeURIComponent(id)+"?stub=1",{cache:"no-store"},
    FETCH_LOAD_MS).then(function(j){
    if(view!==slug||there()){ cb(view===slug); return; }
    if(!j||!j.ok||!j.html){ cb(false); return; }
    var t=document.createElement("template"); t.innerHTML=String(j.html).trim();
    var fresh=t.content.querySelector("article.entry");
    if(!fresh){ cb(false); return; }
    var prev=j.after?pane.querySelector(obEntrySel(slug,j.after)):null;
    if(!prev){ tailAll(); var all=pane.querySelectorAll("article.entry"); prev=all.length?all[all.length-1]:null; }
    if(prev){ prev.parentNode.insertBefore(fresh,prev.nextSibling); } else { pane.appendChild(fresh); }
    if(j.nav&&!railE.querySelector('.ebtn[data-id="'+CSS.escape(id)+'"]')){
      var nt=document.createElement("template"); nt.innerHTML=String(j.nav).trim();
      var nb=nt.content.firstChild, pb=j.after?railE.querySelector('.ebtn[data-id="'+
        CSS.escape(j.after)+'"]'):null;
      if(nb){ if(pb){ pb.parentNode.insertBefore(nb,pb.nextSibling); } else { railE.appendChild(nb); } }
    }
    if(obs){ try{ obs.observe(fresh); }catch(e){} }
    if(LZ.obs&&lzIs(fresh)){ try{ LZ.obs.observe(fresh); }catch(e){} }
    noteWire(fresh); draftRestore(fresh); apply(); obShowAll(); nsPaint();
    cb(true);
  },function(){ cb(false); });
}
/* A landing put a note under another id: the note says so, without re-reading the view. False
   when that is not enough (a new entry renamed), and the view is read again. */
function nsRenumber(n,d){
  if(!n||(d.entry_final&&d.entry_final!==d.entry)||!d.nid_final){ return false; }
  var was=n.getAttribute("data-nid");
  n.setAttribute("data-nid",d.nid_final);
  var l=n.querySelector(".note-id"); if(l){ l.textContent=d.nid_final; }
  var sec=noteSection(n);
  if(sec&&was){ sec.querySelectorAll('[data-docins-del="'+CSS.escape(was)+'"]').forEach(
    function(b){ b.setAttribute("data-docins-del",d.nid_final); }); }
  return true;
}

var CID_ROUTES={"/note":1,"/instruct":1,"/instruct-doc":1,"/today":1};
var NS={last:null,mine:{},landed:{},refused:{},renumbered:{},checking:{},reload:null};
function newCid(){
  var a=new Uint8Array(12), s="", i;
  try{ window.crypto.getRandomValues(a); }
  catch(e){ for(i=0;i<a.length;i++){ a[i]=Math.floor(Math.random()*256); } }
  for(i=0;i<a.length;i++){ s+=("0"+a[i].toString(16)).slice(-2); }
  return s;
}
/* The id for what `box` holds now: the same id for as long as the text is the same. */
function boxCid(box,txt){
  if(!box._cid||box._cidText!==txt){ box._cid=newCid(); box._cidText=txt; }
  return box._cid;
}
/* Ask what became of save `cid` until it is on disk (`ok`) or refused (`err`). */
function sentWait(cid,ok,err,why){
  var miss=0, gone=0;
  function step(){
    
    fetchWithin("/landing?cid="+encodeURIComponent(cid),{cache:"no-store"},FETCH_POLL_MS)
      .then(function(s){
        var c=(s&&s.cids&&s.cids[cid])||{state:"unknown"};
        if(c.state==="done"||c.state==="saved"){ var j=c.reply||{};
          if(j.ok){ ok(j); } else { err(j.error||"the writer refused it",j); } return; }
        if(c.state==="sending"){ miss=0; setTimeout(step,1000); return; }
        /* No writer has seen this id. Asked a few times: a request can still be on its way
           in when the first answer is read. */
        if(++miss>=5){ err(why||"it never reached the writer on this computer"); return; }
        setTimeout(step,1000); })
      .catch(function(){
        if(++gone>=60){ err(why||"could not reach the reader's server"); return; }
        setTimeout(step,2000); });
  }
  step();
}
function nsKey(slug,entry,nid){ return slug+"|"+(entry||"")+"|"+nid; }
function nsClip(s,n){ s=String(s==null?"":s); return s.length>n?s.slice(0,n-3)+"...":s; }
/* What the page saved itself, so its note is tagged before the next status poll comes in. */
function noteStateSaved(body,p,j){
  if(!j||body.del){return;}
  
  if(p==="/today"){ if(j.id){ NS.mine[nsKey(body.doc,j.id,"")]={job:j.queued||"",
      state:j.queued?"saved":j.landed===true?"landed":j.landed===false?"failing":"saved",
      why:j.landed===false?(j.land_detail||""):""}; }
    return; }
  if(!j.nid){return;}
  var entry=p==="/instruct-doc"?(j.id||""):(body.id||j.id||"");
  NS.mine[nsKey(body.doc,entry,j.nid)]={job:j.queued||"",
    state:j.queued?"saved":j.landed===true?"landed":j.landed===false?"failing":"saved",
    why:j.landed===false?(j.land_detail||""):""};
}
function nsNote(slug,entry,nid){
  if(!slug||!nid){return null;}
  tailNeed(slug,entry);
  return pane.querySelector('.notes[data-notes-doc="'+CSS.escape(slug)+'"]'+
    (entry?'[data-notes-id="'+CSS.escape(entry)+'"]':"")+
    ' .note[data-nid="'+CSS.escape(nid)+'"]');
}

function nsFind(slug,entry,nid){
  if(nid){ return nsNote(slug,entry,nid); }
  if(!slug||!entry){return null;}
  tailNeed(slug,entry);
  return pane.querySelector('article.entry[data-doc="'+CSS.escape(slug)+'"][data-id="'+
    CSS.escape(entry)+'"]');
}
function nsTag(n,state,text,title){
  var h=n.classList.contains("entry")?n.querySelector(":scope > h2.et"):n.querySelector(".note-h");
  if(!h){return;}
  var t=h.querySelector(".note-state");
  if(!t){ t=document.createElement("span"); t.className="note-state";
    h.insertBefore(t,h.querySelector(".note-caret")); }
  if(t.getAttribute("data-state")!==state){ t.setAttribute("data-state",state); }
  if(t.textContent!==text){ t.textContent=text; }
  if(t.title!==title){ t.title=title; }
}
/* "sending" on a box whose save is on its way, with what is happening in words. */
function nsSending(box,msg){
  var d=noteSay(box,"note-ok",msg), t=document.createElement("span");
  t.className="note-state"; t.setAttribute("data-state","sending"); t.textContent="sending";
  t.title="On its way to the OrchDoc on this computer.";
  d.insertBefore(document.createTextNode(" "),d.firstChild); d.insertBefore(t,d.firstChild);
  return d;
}

function nsReload(){
  var a=document.activeElement;
  if(!NS.reload||(a&&a.tagName==="TEXTAREA"&&pane.contains(a))){return;}
  NS.reload=null; noteReload(cur);
}
var SAVED_TITLE="Saved in the OrchDoc on this computer. ";
function nsPaint(){
  var s=NS.last, have={};
  ((s&&s.jobs)||[]).forEach(function(j){
    var today=j.op==="today", nid=today?"":j.nid;
    if(!j.slug||(!nid&&!today)||j.op==="delete"||j.op==="withdraw"||j.op==="retire"){return;}
    /* Known by the ids it was saved under; a landing that renamed it gives the new ones, which
       a re-read page shows. */
    var k=nsKey(j.slug,j.entry,nid), n=nsFind(j.slug,j.entry,nid)||
      ((j.entry_final||j.nid_final)?nsFind(j.slug,j.entry_final||j.entry,
                                           today?"":(j.nid_final||nid)):null);
    have[k]=1; delete NS.landed[k];
    if(!n){return;}
    if(j.state==="failing"||j.state==="parked"||j.state==="unreadable"){
      nsTag(n,"failing","saved, not landed yet: "+nsClip(j.why,90)+" - retrying"+
        (j.next_try_in?" in "+j.next_try_in+" s":""),
        SAVED_TITLE+"Not on GitHub yet: "+j.why+(j.attempts?" (tried "+j.attempts+" times)":"")+
        ". It is tried again by itself.");
    } else {
      nsTag(n,"saved","saved",SAVED_TITLE+(j.running?"Being committed and pushed to GitHub now."
        :"Committed and pushed to GitHub after the changes saved before it."));
    }
  });
  ((s&&s.done)||[]).forEach(function(d){
    if(d.restored){
      if(!NS.refused[d.job]){ NS.refused[d.job]=d;
        /* The entry is drawn again, not the view; the view only if it cannot be. */
        if(d.entry&&pane.querySelector(obEntrySel(d.slug,d.entry))){
          entryPatch(d.slug,d.entry,function(ok){ if(!ok){ NS.reload=true; nsReload(); } });
        } else if(d.slug===view){ NS.reload=true; } }
      return; }
    var today=d.op==="today", nid=today?"":(d.nid_final||d.nid);
    if(!d.slug||(!nid&&!today)||d.op==="delete"||d.op==="withdraw"||d.op==="retire"){return;}
    var k=nsKey(d.slug,d.entry_final||d.entry,nid);
    if(!have[k]){ NS.landed[k]=d.detail||""; }
    /* Landed under another id: this page still shows the old one until it is re-read. */
    if(((d.nid_final&&d.nid_final!==d.nid)||(d.entry_final&&d.entry_final!==d.entry))&&
       !NS.renumbered[d.job]){
      NS.renumbered[d.job]=1;
      var rn=nsFind(d.slug,d.entry,today?"":d.nid);
      if(rn&&(today||!nsRenumber(rn,d))){ NS.reload=true; } }
  });
  Object.keys(NS.landed).forEach(function(k){
    if(have[k]){return;} have[k]=1;
    var p=k.split("|"), n=nsFind(p[0],p[1],p[2]);
    if(n){ nsTag(n,"landed","landed","Committed and pushed to GitHub main"+
      (NS.landed[k]?" ("+NS.landed[k]+")":"")+"."); }
  });
  Object.keys(NS.mine).forEach(function(k){
    if(have[k]){return;}
    var m=NS.mine[k], p=k.split("|"), n=nsFind(p[0],p[1],p[2]);
    if(!n){return;}
    if(s&&s.enabled===false){
      nsTag(n,"off","saved (landing off)",SAVED_TITLE+"This reader was started with --no-land, "+
        "so nothing is committed or pushed.");
    } else if(m.state==="landed"){
      nsTag(n,"landed","landed","Committed and pushed to GitHub main.");
    } else if(m.state==="failing"){
      nsTag(n,"failing","saved, not landed: "+nsClip(m.why,90),SAVED_TITLE+"Not on GitHub: "+m.why);
    } else {
      nsTag(n,"saved","saved",SAVED_TITLE+"Being committed and pushed to GitHub.");
    }
  });
  Object.keys(NS.refused).forEach(function(job){
    var d=NS.refused[job];
    tailNeed(d.slug,d.entry);
    var sec=pane.querySelector('.notes[data-notes-doc="'+CSS.escape(d.slug||"")+'"]'+
      '[data-notes-id="'+CSS.escape(d.entry||"")+'"]');
    if(!sec||sec.querySelector('[data-refused="'+CSS.escape(job)+'"]')){return;}
    var e=document.createElement("div"); e.className="note-err"; e.setAttribute("data-refused",job);
    e.textContent="Not deleted: "+(d.error||d.detail||"main refused it");
    sec.insertBefore(e,sec.querySelector("[data-note-tools]"));
  });
  /* Not from inside a paint: the view is re-read after this one has finished. */
  if(NS.reload){ setTimeout(nsReload,0); }
  markPaint();
}

window.noteStatesApply=function(s){ if(s&&s.ok===true){ NS.last=s; revDrop(s.revs);
    if(!document.hidden){ revCheck(s.revs); } }
  if(!document.hidden){ nsPaint(); } };

var CREV={};
function revDrop(revs){
  if(!revs){ return; }
  Object.keys(cache).forEach(function(k){
    if(k===view||revs[k]===undefined){ return; }
    if(CREV[k]!==revs[k]){ forget(k); delete CREV[k]; } });
  /* A doc with no view held is current as of this answer, so the view fetched next is current as
     of it. The one on screen keeps the value from before its fetch: revCheck mends the page, not
     the held view, so on leaving it the view is dropped and read again. */
  Object.keys(revs).forEach(function(k){ if(!cache[k]){ CREV[k]=revs[k]; } });
}

var REVS={}, REVH={}, REVN={}, REVBUSY=false, REVPEND={}, REV_TRIES=5;
function revRetry(slug){
  var p=REVPEND[slug];
  return !!p&&Object.keys(p).some(function(id){
    if(p[id]>=REV_TRIES){ return false; }
    var e=pane.querySelector(obEntrySel(slug,id));
    return !!e&&!e.querySelector(".note-edit textarea"); });
}

var REVMISS={}, REVMT=null, REVMN=0;
function revBase(slug,d){
  var r=d&&d.revs;
  if(!r||!r.ids){ return; }
  var h={}; Object.keys(r.ids).forEach(function(k){ h[k]=r.ids[k]; });
  REVH[slug]=h; REVN[slug]=r.ids; REVS[slug]=r.rev; delete REVPEND[slug];
  REVMISS[slug]=(r.miss||[]).length; REVMN=0;
  if(!REVMT){ REVMT=setInterval(revMissTick,REV_MISS_MS); }
}
var REV_MISS_MS=window.__REV_MISS_MS||15000;
function revMissTick(){
  var s=view;
  if(!s||!REVMISS[s]||document.hidden||REVBUSY||REVRUN||!REVS[s]){ return; }
  REVMN++;
  if(REVMN>40&&REVMN%4){ return; }          /* ten minutes in: once a minute instead */
  var o={}; o[s]=REVS[s]; revCheck(o,true);
}
function revCheck(revs,force){
  var slug=view;
  if(!revs||!slug||!revs[slug]||REVBUSY||REVRUN){ return; }
  var same=REVS[slug]===revs[slug];
  if(same&&!force&&!revRetry(slug)){ return; }
  REVBUSY=true;
  fetchWithin("/revs/"+encodeURIComponent(slug),{cache:"no-store"},FETCH_LOAD_MS)
  .then(function(j){
    REVBUSY=false;
    if(!j||!j.ok||view!==slug){ return; }
    REVMISS[slug]=(j.miss||[]).length;
    var old=REVH[slug], moved=REVS[slug]!==j.rev; REVS[slug]=j.rev;
    if(!old){ REVH[slug]=j.ids; REVN[slug]=j.ids; return; }
    var next={}, changed=[], owed=[], added=[], p=REVPEND[slug];
    /* A new change on disk gives a failed entry its tries back. */
    if(p&&moved){ Object.keys(p).forEach(function(id){ p[id]=0; }); }
    if(p){ Object.keys(p).forEach(function(id){ if(j.ids[id]===undefined){ delete p[id]; } }); }
    Object.keys(j.ids).forEach(function(id){
      if(old[id]===undefined){ added.push(id); }
      else if(p&&p[id]!==undefined){ next[id]=old[id]; owed.push(id); }
      else if(old[id]!==j.ids[id]){ next[id]=old[id]; changed.push(id); }
      else { next[id]=old[id]; }
    });
    REVH[slug]=next; REVN[slug]=j.ids;
    added.forEach(function(id){ entryInsert(slug,id,function(ok){
      if(ok&&REVH[slug]){ REVH[slug][id]=j.ids[id]; } }); });
    revQueue(slug,changed.concat(owed));
  },function(){ REVBUSY=false; });
}
/* One entry's draw is over. Only a full draw records its hash. */
function revDone(slug,id,ok,partial,h){
  var cur=REVH[slug]; if(!cur){ return; }
  var p=REVPEND[slug]||(REVPEND[slug]={});
  if(ok&&!partial){ if(h){ cur[id]=h; } else if(REVN[slug]&&REVN[slug][id]!==undefined){
      cur[id]=REVN[slug][id]; }
    delete p[id]; return; }
  if(view===slug&&!pane.querySelector(obEntrySel(slug,id))){
    /* Not on the page any more (removed): nothing to draw. */
    if(REVN[slug]&&REVN[slug][id]!==undefined){ cur[id]=REVN[slug][id]; }
    delete p[id]; return; }
  p[id]=(p[id]||0)+(ok?0:1);
}

var REVQ=[], REVQS={}, REVRUN=false, REVSLUG="", REVWALK=false;
function revQueue(slug,ids){
  if(REVSLUG!==slug){ REVQ=[]; REVQS={}; REVSLUG=slug; }
  ids.forEach(function(id){ if(!REVQS[id]){ REVQS[id]=1; REVQ.push(id); } });
  if(!REVRUN&&REVQ.length){ REVRUN=true; revNext(); }
}
function revNext(){
  if(!REVQ.length||view!==REVSLUG){
    
    if(REVQ.length){ var lp=REVPEND[REVSLUG]||(REVPEND[REVSLUG]={});
      REVQ.forEach(function(q){ lp[q]=lp[q]||0; }); }
    REVQ=[]; REVQS={}; REVRUN=false;
    
    if(REVWALK){ REVWALK=false; apply(); obShowAll(); nsPaint(); }
    return; }
  
  if(document.hidden){
    document.addEventListener("visibilitychange",function back(){
      if(document.hidden){ return; }
      document.removeEventListener("visibilitychange",back); revNext(); });
    return; }
  var id=REVQ.shift(), slug=REVSLUG, went=false;
  delete REVQS[id];
  /* The timer is for an answer that never comes; a draw that throws is answered cb(false). */
  function go(ok,partial,h){ if(went){ return; } went=true; revDone(slug,id,ok,partial,h);
    setTimeout(revNext,0); }
  setTimeout(go,FETCH_LOAD_MS+1000);
  entryPatch(slug,id,go);
}

function entrySettled(el){
  if(REVRUN&&REVQ.length){ REVWALK=true;
    if(el&&el.isConnected){ el.classList.toggle("hid",!applyTest(el)); }
    obShowAll(); nsPaint(); return; }
  REVWALK=false; apply(); obShowAll(); nsPaint(); }
/* A draft put back by a page reset while it was being sent: ask whether it arrived. */
function nsCheckRestored(d){
  if(NS.checking[d.cid]){return;}
  NS.checking[d.cid]=1;
  var act=d.kind==="instruct"?"sent":"saved";
  function here(){ var sec=secFor(pane,d.forId);
    return {sec:sec,box:sec&&findBox(sec,d.kind,d.nid)}; }
  sentWait(d.cid,function(j){
    delete NS.checking[d.cid];
    try{ window.localStorage.removeItem(d.key); }catch(e){}
    var h=here();
    if(h.box){ h.box.parentNode.removeChild(h.box); }
    noteStateSaved({doc:d.doc,id:d.id},d.kind==="instruct"?"/instruct":"/note",j);
    if(j.queued&&window.landingPoke){ window.landingPoke(); }
    barReset();
    if(h.sec){ noteSay(h.sec,"note-ok","Your "+(d.kind==="instruct"?"instruction":"note")+
      " was "+act+(j.nid?", as "+j.nid:"")+"."); }
    if(h.sec&&j.nid&&!h.sec.querySelector('.note[data-nid="'+CSS.escape(j.nid)+'"]')){
      NS.reload=true; }
    nsPaint();
  },function(){
    delete NS.checking[d.cid];
    try{ var v=JSON.parse(window.localStorage.getItem(d.key)||"null");
      if(v){ v.pending=false; window.localStorage.setItem(d.key,JSON.stringify(v)); } }catch(e){}
    var h=here(), r=h.box&&h.box.querySelector(".note-restored");
    if(r){ r.textContent="Restored from this browser. The page was reset while this was being "+
      act+", and it did not arrive. It is not "+act+" yet."; }
  });
}

var STARK="claude-orchdoc-reader-stars";
function starSet(){ try{ return JSON.parse(window.localStorage.getItem(STARK)||"[]")||[]; }
  catch(e){ return []; } }
function starOn(d,i){ return starSet().indexOf(d+"/"+i)>=0; }
function starToggle(d,i){
  var s=starSet(), k=d+"/"+i, at=s.indexOf(k);
  if(at>=0){s.splice(at,1);}else{s.push(k);}
  try{ window.localStorage.setItem(STARK,JSON.stringify(s)); }catch(e){}
  return at<0;
}
function starMark(el,on){ el.classList.toggle("on",on); el.textContent=on?"\u2605":"\u2606";
  el.setAttribute("aria-pressed",on?"true":"false");
  el.title=on?"Unstar":"Star this item"; }
function starPaint(root){
  if(!root){return;}
  
  var kept={}, one=document.createElement("span");
  starSet().forEach(function(k){ kept["="+k]=1; });
  one.className="star"; one.setAttribute("role","button"); one.setAttribute("tabindex","0");
  one.setAttribute("data-star",""); starMark(one,false);
  root.querySelectorAll(".ebtn").forEach(function(b){
    var d=b.getAttribute("data-doc"), i=b.getAttribute("data-id"), j=b.getAttribute("data-jump");
    if(!d&&j){ var p=j.split("/"); d=p[0]; i=p[1]; }
    if(!d||!i||b.querySelector(".star")){return;}
    var s=one.cloneNode(true); s.setAttribute("data-star",d+"/"+i);
    if(kept["="+d+"/"+i]){ starMark(s,true); } b.appendChild(s);
  });
}
function starClick(ev){
  var s=ev.target.closest&&ev.target.closest("[data-star]");
  if(!s){return;}
  if(ev.type==="keydown"&&ev.key!=="Enter"&&ev.key!==" "){return;}
  ev.preventDefault(); ev.stopPropagation();
  var k=s.getAttribute("data-star"), cut=k.indexOf("/");
  var on=starToggle(k.slice(0,cut),k.slice(cut+1));
  document.querySelectorAll('[data-star="'+CSS.escape(k)+'"]').forEach(function(x){
    starMark(x,on);});
  if(filt==="starred"){apply();}
}
document.addEventListener("click",starClick,true);
document.addEventListener("keydown",starClick,true);
/* The body search runs on the server (the page holds only titles for other docs). Its hits
   replace the title-only list when they arrive, unless the term has changed since. */
var crossSeq=0;
function crossFull(term,titleHits){
  var my=++crossSeq;
  setTimeout(function(){ if(my===crossSeq){ crossFetch(term,my); } },200);
}
/* ONE request per term: the entries box and the scripts/rules box both read it. */
var searchHeld={term:null,p:null};
function searchGet(term){
  if(searchHeld.term===term&&searchHeld.p){return searchHeld.p;}
  var p=fetch("/search?q="+encodeURIComponent(term)).then(function(r){return r.json();});
  searchHeld={term:term,p:p};
  p.catch(function(){ if(searchHeld.p===p){searchHeld={term:null,p:null};} });
  return p;
}

var MARK_ON=new RegExp(String.fromCharCode(1),"g"), MARK_OFF=new RegExp(String.fromCharCode(2),"g");
function snipHtml(x){
  return String(x==null?"":x).replace(/[&<>"]/g,function(c){
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];})
    .replace(MARK_ON,"<mark>").replace(MARK_OFF,"</mark>");
}
function crossFetch(term,my){
  searchGet(term)
    .then(function(j){
      if(my!==crossSeq||!crossBox||crossBox.classList.contains("hid")){return;}
      var hits=(j&&j.hits)||[];
      var esc=function(x){return String(x).replace(/[&<>"]/g,function(c){
        return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});};
      crossBox.innerHTML='<div class="sec">All docs &middot; '+hits.length+' match'+
        (hits.length===1?"":"es")+(hits.length>=200?" (first 200)":"")+'</div>'+
        exactRows(hits,function(r){
          return '<button type="button" class="ebtn" data-jump="'+esc(r.d)+'/'+esc(r.i)+'">'+
            '<span class="dot '+esc(r.c)+'"></span><span class="eid">'+esc(r.d)+' '+esc(r.i)+
            '</span><span class="etitle">'+esc(r.t)+'<span class="snip">'+snipHtml(r.s)+
            '</span></span>'+(r.p?'<span class="pin">YOU</span>':"")+'</button>';});
      starPaint(crossBox);
    }).catch(function(){});
}

/* Starred items in OTHER docs, under the rail, while the Starred filter is on. */
function crossStarred(){
  var s=starSet();
  crossList("Starred in other docs",
            IDX.filter(function(r){ return r.d!==view&&s.indexOf(r.d+"/"+r.i)>=0; }));
}

function crossDeferred(){
  crossList("Deferred in other docs",IDX.filter(function(r){ return r.d!==view&&r.df; }));
}
function crossList(label,hits){
  if(!hits.length){hideCross();return;}
  if(!crossBox){ crossBox=document.createElement("div");
    crossBox.id="cross"; railE.parentNode.insertBefore(crossBox,railE);}
  crossBox.classList.remove("hid");
  crossBox.innerHTML='<div class="sec">'+label+' &middot; '+hits.length+'</div>'+
    hits.map(function(r){
      return '<button type="button" class="ebtn" data-jump="'+r.d+'/'+r.i+'">'+
        '<span class="dot '+r.c+'"></span><span class="eid">'+r.d+' '+r.i+'</span>'+
        '<span class="etitle">'+r.t+'</span>'+(r.p?'<span class="pin">YOU</span>':"")+
        '</button>';}).join("");
  starPaint(crossBox);
}

var DIK="claude-orchdoc-reader-docins|";

var DOCINS_H=".entry,.notes.live>[data-note-tools],.notes.live>.note-edit", docinsHNow=null;
function docinsH(px){
  if(px===docinsHNow){ return; }
  docinsHNow=px;
  var st=document.getElementById("docins-h");
  if(!st){ st=document.createElement("style"); st.id="docins-h"; document.head.appendChild(st); }
  st.textContent=px===null?"":DOCINS_H+"{--docins-h:"+px+"px}";
}
function docInsWire(){
  var old=document.getElementById("docins"); if(old){old.remove();}
  docinsH(null);
  if(!NOTE_TOKEN||!view||view===PLATE||view===PLATEPRIO||view===SCRIPTS||view===TODAY||view==="rule"){return;}
  var d=view, w=document.createElement("div"); w.id="docins"; w.className="docins";
  w.innerHTML='<div class="docins-row"><textarea rows="1" '+
    'placeholder="Instruction for '+d+' - not about any one item"></textarea>'+
    '<button type="button" class="nbtn act">Instruct '+d+'</button></div>'+
    '<div class="docins-say" aria-live="polite"></div>';
  pane.insertBefore(w,pane.firstChild);
  docinsH(w.offsetHeight);
  
  if(window.ResizeObserver){ try{ new ResizeObserver(function(){
    if(w.isConnected&&w.offsetHeight){ docinsH(w.offsetHeight); }
  }).observe(w); }catch(e){} }
  var ta=w.querySelector("textarea"), btn=w.querySelector("button"),
      say=w.querySelector(".docins-say");
  try{ ta.value=window.localStorage.getItem(DIK+d)||""; }catch(e){}
  if(ta.value){ w.classList.add("open"); }
  ta.addEventListener("focus",function(){ w.classList.add("open"); });
  ta.addEventListener("blur",function(){ if(!ta.value.trim()){ w.classList.remove("open"); } });
  ta.addEventListener("input",function(){
    try{ if(ta.value){window.localStorage.setItem(DIK+d,ta.value);}
         else{window.localStorage.removeItem(DIK+d);} }catch(e){} });
  btn.addEventListener("click",function(){
    var txt=ta.value.trim();
    if(!txt){ say.textContent="Type the instruction first."; ta.focus(); return; }
    
    var dk=DIK+d+"|cid", dm=null, dcid;
    try{ dm=JSON.parse(window.localStorage.getItem(dk)||"null"); }catch(e){ dm=null; }
    if(dm&&dm.cid&&dm.text===txt){ dcid=dm.cid; }
    else{ dcid=newCid();
      try{ window.localStorage.setItem(dk,JSON.stringify({cid:dcid,text:txt})); }catch(e){} }
    /* Into the outbox, the box emptied for the next one, and on its way. */
    var r={cid:dcid,path:"/instruct-doc",doc:d,text:txt,t:Date.now()};
    obPut(r);
    try{ window.localStorage.removeItem(DIK+d); window.localStorage.removeItem(dk); }catch(e){}
    ta.value=""; obShow(r); obSend(r);
  });
}

function boxDoc(ta){
  var sec=ta.closest(".notes"); if(sec){ return sec.getAttribute("data-notes-doc"); }
  return ta.closest("#docins")?view:null;
}
document.addEventListener("paste",function(ev){
  var ta=ev.target;
  if(!ta||ta.tagName!=="TEXTAREA"||!(ta.closest(".note-edit")||ta.closest("#docins"))){return;}
  var items=(ev.clipboardData&&ev.clipboardData.items)||[], file=null;
  for(var i=0;i<items.length;i++){
    if(items[i].kind==="file"&&/^image\//.test(items[i].type)){ file=items[i].getAsFile(); break; } }
  if(!file){return;}
  ev.preventDefault();
  var d=boxDoc(ta); if(!d||!NOTE_TOKEN){return;}
  var hold="[image: uploading...]", a=ta.selectionStart, b=ta.selectionEnd;
  ta.value=ta.value.slice(0,a)+hold+ta.value.slice(b);
  function put(txt){
    var at=ta.value.indexOf(hold);
    if(at<0){ ta.value+=txt; } else { ta.value=ta.value.slice(0,at)+txt+ta.value.slice(at+hold.length); }
    ta.dispatchEvent(new Event("input",{bubbles:true}));
  }
  var rd=new FileReader();
  rd.onload=function(){
    notePost({token:NOTE_TOKEN,doc:d,data:String(rd.result)},
      function(j){ put(" [image: "+j.path+"] "); },
      function(why){ put(""); window.alert("The image was NOT saved: "+why); },"/image");
  };
  rd.readAsDataURL(file);
});

var bodyCache={};
function bodyHay(n){
  var dom=n.classList.contains("entry")?n.id:n.getAttribute("data-goto");
  if(!dom){return "";}
  if(bodyCache[dom]===undefined){ var e=document.getElementById(dom);
    bodyCache[dom]=e?e.textContent.replace(/\s+/g," ").toLowerCase():""; }
  return bodyCache[dom];
}

var LZ={doc:"",want:{},tries:{},q:[],busy:0,obs:null};
var LZM={doc:"",term:"",ids:null,asked:"",timer:null};
function lzIs(e){ return !!(e&&e.hasAttribute&&e.hasAttribute("data-lazy")); }
function lzWire(){
  if(LZ.obs){ LZ.obs.disconnect(); LZ.obs=null; }
  /* `gen` changes on every paint: an answer for the pane before it is not put in this one. */
  LZ.doc=view; LZ.gen=(LZ.gen||0)+1; LZ.want={}; LZ.tries={}; LZ.q=[];
  if(LZM.timer){ clearTimeout(LZM.timer); }
  LZM={doc:view,term:"",ids:null,asked:"",timer:null};
  var stubs=pane.querySelectorAll("article.entry[data-lazy]");
  if((!stubs.length&&!TAIL)||!window.IntersectionObserver){ if(stubs.length){ lzFill(stubs); } return; }
  LZ.obs=new IntersectionObserver(function(es){
    
    var got=[]; es.forEach(function(e){ if(e.isIntersecting&&lzHit(e.target)){ got.push(e.target); } });
    if(got.length){ lzFill(got); }
  },{root:paneScrolls()?pane:null,rootMargin:"1600px 0px 1600px 0px"});
  stubs.forEach(function(n){ LZ.obs.observe(n); });
  
  var dr=[];
  try{ draftAll().forEach(function(d){ var e=pane.querySelector(obEntrySel(d.doc,d.id));
    if(lzIs(e)){ dr.push(e); } }); }catch(e){}
  if(dr.length){ lzFill(dr,true); }
}
/* Asks for the text of these stubs; `first` puts them ahead of the others (a jump). LZ.want[id]
   is set while one is queued or on its way, so it is asked for once. */
function lzFill(els,first){
  var ids=[];
  [].slice.call(els).forEach(function(e){
    if(!lzIs(e)||!e.isConnected||e.getAttribute("data-doc")!==view){ return; }
    var i=e.getAttribute("data-id"), k=LZ.q.indexOf(i);
    if(first&&k>=0){ LZ.q.splice(k,1); ids.push(i); }
    else if(!LZ.want[i]){ ids.push(i); }
    LZ.want[i]=1; });
  LZ.q=first?ids.concat(LZ.q):LZ.q.concat(ids);
  lzPump();
}
function lzPump(){
  while(LZ.busy<2&&LZ.q.length){
    var slug=view, ids=LZ.q.splice(0,12);
    LZ.busy++;
    (function(slug,ids){
      var gen=LZ.gen;
      function failed(){
        if(view!==slug||LZ.gen!==gen){ lzPump(); return; }
        /* Asked again in a few seconds, up to five times; then the note says it failed. */
        ids.forEach(function(i){ LZ.tries[i]=(LZ.tries[i]||0)+1; delete LZ.want[i];
          var e=pane.querySelector(obEntrySel(slug,i)), nt=e&&e.querySelector(".lazy-note");
          if(nt&&LZ.tries[i]>=5){ nt.textContent="The text of this entry did not load. "+
            "Reload the page to ask again."; } });
        var again=ids.filter(function(i){ return LZ.tries[i]<5; });
        setTimeout(function(){ if(view!==slug||LZ.gen!==gen){ return; }
          lzFill(again.map(function(i){ return pane.querySelector(obEntrySel(slug,i)); })
                      .filter(function(e){ return e; })); },3000);
        lzPump();
      }
      fetchWithin("/entries/"+encodeURIComponent(slug)+"?ids="+ids.map(encodeURIComponent).join(","),
                  {cache:"no-store"},FETCH_LOAD_MS)
      .then(function(j){ LZ.busy--;
        if(view!==slug||LZ.gen!==gen){ lzPump(); return; }
        if(!j||!j.ok){ failed(); return; }
        try{
          (j.items||[]).forEach(function(it){ lzPut(slug,it); });
          (j.missing||[]).forEach(function(i){ var e=pane.querySelector(obEntrySel(slug,i));
            if(lzIs(e)){ var nt=e.querySelector(".lazy-note");
              if(nt){ nt.textContent="This entry is no longer in the file."; } }
            delete LZ.want[i]; });
          lzAfter();
        }catch(e){}
        lzPump(); },
      function(){ LZ.busy--; failed(); });
    })(slug,ids);
  }
}

function lzPut(slug,it){
  var old=pane.querySelector(obEntrySel(slug,it.id));
  if(!lzIs(old)||!it.html){ return; }
  var t=document.createElement("template"); t.innerHTML=String(it.html).trim();
  var fresh=t.content.querySelector("article.entry");
  if(!fresh){ return; }
  if(it.h){ fresh.setAttribute("data-eh",it.h); }
  var pr=paneScrolls()?pane.getBoundingClientRect().top:0;
  var above=old.getBoundingClientRect().bottom<=pr, h0=old.offsetHeight;
  var oa=pane.style.overflowAnchor; pane.style.overflowAnchor="none";
  if(old.classList.contains("hid")){ fresh.classList.add("hid"); }
  old.parentNode.replaceChild(fresh,old);
  if(LZ.obs){ try{ LZ.obs.unobserve(old); }catch(e){} }
  if(obs){ try{ obs.unobserve(old); obs.observe(fresh); }catch(e){} }
  delete bodyCache[fresh.id]; delete LZ.want[it.id];
  noteWire(fresh); draftRestore(fresh);
  if(above&&!pin){ nudge(fresh.offsetHeight-h0); }
  pane.style.overflowAnchor=oa;
  fresh.classList.toggle("hid",!applyTest(fresh));
  if(cur===fresh.id){ cur=null; mark(fresh.id); }
}
function lzAfter(){ obShowAll(); nsPaint(); markPaint(); }
/* For the filter: false when stub `e` holds the term in its text, as far as the server says;
   true while the answer is on its way (apply() runs again when it comes). When /match failed
   (`LZM.failed`), every stub is SHOWN: a stub the page cannot judge is not hidden, so a failed
   answer never makes a §99 entry vanish from the filter. */
function lzMiss(e,term){
  if(LZM.doc!==view){ LZM={doc:view,term:"",ids:null,asked:"",timer:null,failed:false}; }
  if(LZM.term===term&&LZM.failed){ return false; }
  if(LZM.term===term&&LZM.ids){ return !LZM.ids[e.getAttribute("data-id")]; }
  if(LZM.asked!==term){
    LZM.asked=term; LZM.failed=false; var slug=view;
    if(LZM.timer){ clearTimeout(LZM.timer); }
    LZM.timer=setTimeout(function(){ LZM.timer=null;
      if(view!==slug||LZM.asked!==term){ return; }
      function again(){ if((q.value||"").trim().toLowerCase()===term){ apply(); } }
      function failed(){
        if(view!==slug||LZM.asked!==term){ return; }
        LZM.term=term; LZM.ids=null; LZM.failed=true; again(); }
      fetchWithin("/match/"+encodeURIComponent(slug)+"?q="+encodeURIComponent(term),
                  {cache:"no-store"},FETCH_LOAD_MS)
      .then(function(j){
        if(view!==slug||LZM.asked!==term){ return; }
        if(!j||!j.ok){ failed(); return; }
        var m={}; (j.ids||[]).forEach(function(i){ m[i]=1; });
        LZM.term=term; LZM.ids=m; LZM.failed=false; again(); },
      failed);
    },150);
  }
  return true;
}
/* bodyHay's test, for an entry or a rail row, with a stub asked of the server. */
function bodyMiss(n,term){
  var dom=n.classList.contains("entry")?n.id:n.getAttribute("data-goto");
  var e=dom&&document.getElementById(dom);
  if(lzIs(e)){ return lzMiss(e,term); }
  return bodyHay(n).indexOf(term)<0;
}

function lzHit(e){
  var term=(q.value||"").trim().toLowerCase();
  return !!(term&&LZM.doc===view&&LZM.term===term&&LZM.ids&&LZM.ids[e.getAttribute("data-id")]);
}
/* After a filter pass: the stubs that are search hits are observed afresh, so the observer
   reports the ones already near the screen (it reports only changes otherwise). */
function lzRewatch(){
  if(!LZ.obs||!LZM.ids){ return; }
  pane.querySelectorAll("article.entry[data-lazy]:not(.hid)").forEach(function(n){
    if(lzHit(n)){ LZ.obs.unobserve(n); LZ.obs.observe(n); } });
}
/* "Show the text" on a stub: its text and notes, drawn in place. */
document.addEventListener("click",function(ev){
  var b=ev.target.closest&&ev.target.closest("[data-lz-open]");
  if(!b){ return; }
  var e=b.closest("article.entry");
  if(!lzIs(e)){ return; }
  b.disabled=true; b.textContent="Loading the text...";
  lzFill([e],true);
});

function todayRefresh(){
  forget(TODAY); var v=view;
  if(v!==TODAY){ forget(v); delete STALE[v]; }
  view=null; load(v,null,true);
  if(v!==TODAY){ todayBadge(); }
}
function todayBadge(){
  fetch("/doc/"+TODAY).then(function(r){return r.json();}).then(function(d){
    cache[TODAY]=d; var tb=document.getElementById("today-badge");
    if(tb){ tb.textContent=d.count; tb.classList.toggle("zero",!d.count); } });
}
document.addEventListener("click",function(ev){
  var b=ev.target.closest&&ev.target.closest("[data-today-act]");
  if(!b){return;}
  var act=b.getAttribute("data-today-act");
  if(act==="stop"&&!window.confirm("Stop this routine? It moves to \u00a799, marked "+
      "Stopped, with the days it was done kept for the record.")){return;}
  /* Through the outbox: the item shows "sending" and the page goes on. A second click
     while the first is on its way does nothing. */
  var td=b.getAttribute("data-doc"), ti=b.getAttribute("data-id");
  if(obAll().some(function(x){ return x.path==="/today"&&x.doc===td&&x.id===ti; })){return;}
  var tr={cid:newCid(),path:"/today",doc:td,id:ti,act:act,t:Date.now()};
  obPut(tr); obShow(tr); obSend(tr);
});

document.addEventListener("click",function(ev){
  var b=ev.target.closest&&ev.target.closest("[data-dotag]");
  if(!b){return;}
  var d=b.getAttribute("data-doc"), id=b.getAttribute("data-id"),
      add=b.getAttribute("data-dotag")==="add",
      key=add?id:b.getAttribute("data-ntag");
  if(obAll().some(function(x){ return x.path==="/today"&&x.doc===d&&(x.tgt===id); })){return;}
  var tr=add?{cid:boxCid(b,d+"|"+id+"|dotag"),path:"/today",doc:d,act:"add",
        text:b.getAttribute("data-text"),repeat:"no",tgt:id,t:Date.now()}
      :{cid:newCid(),path:"/today",doc:d,id:key,act:"stop",tgt:id,t:Date.now()};
  obPut(tr); b.disabled=true; b.textContent=add?"Adding...":"Removing...";
  obSend(tr);
});
document.addEventListener("change",function(ev){
  var ps=ev.target.closest&&ev.target.closest("select.prio-sel");
  if(ps){
    if(!ps.value){return;}
    var pd=ps.getAttribute("data-doc"), pi=ps.getAttribute("data-id");
    var pr={cid:newCid(),path:"/today",doc:pd,id:pi,act:"priority",choice:ps.value,t:Date.now()};
    obPut(pr); obShow(pr); obSend(pr); return; }
  var tf=ev.target.closest&&ev.target.closest(".today-add");
  if(!tf||ev.target.name!=="repeat"){return;}
  var r=ev.target.value;
  tf.querySelector(".today-n").hidden=r!=="every";
  tf.querySelector(".today-wd").hidden=r!=="weekly on";
  tf.querySelector(".today-md").hidden=r!=="monthly on";
});
document.addEventListener("submit",function(ev){
  var f=ev.target; if(!f||!f.classList||!f.classList.contains("today-add")){return;}
  ev.preventDefault();
  var r=f.repeat.value, rep=r==="every"?"every "+f.n.value+" days":
      r==="weekly on"?"weekly on "+f.wd.value:r==="monthly on"?"monthly on "+f.md.value:r;
  var say=f.querySelector(".today-say"), btn=f.querySelector("button"), ttx=f.text.value.trim();
  var ar={cid:boxCid(f,f.doc.value+"|"+ttx+"|"+rep),path:"/today",doc:f.doc.value,act:"add",
          text:ttx,repeat:rep,t:Date.now()};
  obPut(ar); f.text.value="";
  say.innerHTML='<span class="note-state" data-state="sending">sending</span> Adding '+
    esc(nsClip(ttx,60))+' - you can keep working.';
  obSend(ar);
});

var MARKED={};
function mkWord(c){ return c==="done"?"Done":c==="defer"?"Deferred":c==="back"?"Open":"Superseded"; }
function mkClose(e){ var f=e&&e.querySelector(".mk-confirm"); if(f){ f.parentNode.removeChild(f); } }
function mkOpen(b){
  var d=b.getAttribute("data-doc"), id=b.getAttribute("data-id"), ch=b.getAttribute("data-mark");
  var e=pane.querySelector(obEntrySel(d,id)); if(!e){return;}
  if(obAll().some(function(x){ return x.path==="/today"&&x.doc===d&&x.id===id; })){return;}
  var old=e.querySelector(".mk-confirm");
  if(old){ var same=old.getAttribute("data-choice")===ch; mkClose(e); if(same){return;} }
  var f=document.createElement("form"); f.className="mk-confirm"; f.setAttribute("data-choice",ch);
  f.innerHTML='<span class="mk-q"></span><input type="text" name="reason" maxlength="200" '+
    'autocomplete="off"><button type="submit" class="nbtn primary">Confirm</button>'+
    '<button type="button" class="nbtn" data-mk-cancel="1">Cancel</button>';
  f.querySelector(".mk-q").textContent=ch==="defer"?"Defer "+id+"?":
    ch==="back"?"Bring "+id+" back?":"Mark "+id+" "+mkWord(ch)+"?";
  f.reason.setAttribute("aria-label",ch==="superseded"?"Superseded by (optional)":"Reason (optional)");
  f.reason.placeholder=ch==="superseded"?"Superseded by (optional)":"Reason (optional)";
  var m=e.querySelector(":scope > .meta");
  if(m&&m.nextSibling){ e.insertBefore(f,m.nextSibling); } else { e.appendChild(f); }
  f.reason.focus();
}
document.addEventListener("click",function(ev){
  var c=ev.target.closest&&ev.target.closest("[data-mk-cancel]");
  if(c){ mkClose(c.closest("article.entry")); return; }
  var u=ev.target.closest&&ev.target.closest("[data-mk-undo]");
  if(u){
    var ud=u.getAttribute("data-doc"), ui=u.getAttribute("data-id"), mk=MARKED[ud+"|"+ui];
    if(!mk||!mk.undo){return;}
    if(obAll().some(function(x){ return x.path==="/today"&&x.doc===ud&&x.id===ui; })){return;}
    var ur={cid:newCid(),path:"/today",doc:ud,id:ui,act:"unstatus",undo:mk.undo,t:Date.now()};
    var ub=u.closest(".mk-undo"); if(ub){ ub.parentNode.removeChild(ub); }
    obPut(ur); obShow(ur); obSend(ur); return; }
  var b=ev.target.closest&&ev.target.closest("[data-mark]");
  if(b){ mkOpen(b); }
});
document.addEventListener("submit",function(ev){
  var f=ev.target; if(!f||!f.classList||!f.classList.contains("mk-confirm")){return;}
  ev.preventDefault();
  var e=f.closest("article.entry"); if(!e){return;}
  var d=e.getAttribute("data-doc"), id=e.getAttribute("data-id"), ch=f.getAttribute("data-choice");
  var r={cid:newCid(),path:"/today",doc:d,id:id,act:"status",choice:ch,
         reason:f.reason.value.trim(),t:Date.now()};
  mkClose(e); mkOvClose(e); obPut(r); obShow(r); obSend(r);
});

var MKOV={};
function mkOvClose(e){ var f=e&&e.querySelector(".mk-override"); if(f){ f.parentNode.removeChild(f); } }
function mkOverride(e,r,why,j){
  mkOvClose(e);
  var k=r.doc+"|"+r.id; MKOV[k]={choice:r.choice,reason:r.reason||""};
  var boxes=(j.open_boxes||[]), n=boxes.length;
  var d=document.createElement("div"); d.className="mk-override";
  d.setAttribute("role","alertdialog"); d.setAttribute("data-doc",r.doc); d.setAttribute("data-id",r.id);
  var p=document.createElement("p"); p.className="mk-why"; p.textContent="Not changed: "+why; d.appendChild(p);
  if(j.can_finish){
    var r1=document.createElement("div"); r1.className="mk-row";
    var fb=document.createElement("button"); fb.type="button"; fb.className="nbtn primary";
    fb.setAttribute("data-mk-close","finish"); fb.textContent="Close all as finished";
    fb.title="Tick every open box, each marked as ticked by you at close with the time, and mark "+
      r.id+" Done.";
    r1.appendChild(fb); d.appendChild(r1); }
  var lb=document.createElement("label"); lb.className="mk-row";
  var cb=document.createElement("input"); cb.type="checkbox"; cb.className="mk-anyway";
  lb.appendChild(cb); lb.appendChild(document.createTextNode(" Close anyway, with "+
    (n===1?"this box":"these "+n+" boxes")+" still open:")); d.appendChild(lb);
  var ul=document.createElement("ul"); ul.className="mk-open";
  boxes.forEach(function(t){ var li=document.createElement("li"); li.textContent=t; ul.appendChild(li); });
  d.appendChild(ul);
  var r2=document.createElement("div"); r2.className="mk-row";
  var ob=document.createElement("button"); ob.type="button"; ob.className="nbtn";
  ob.setAttribute("data-mk-close","override"); ob.disabled=true; ob.textContent="Override & close";
  ob.title="Mark "+r.id+" "+mkWord(r.choice)+" with the boxes left open; an Override line names them.";
  var cn=document.createElement("button"); cn.type="button"; cn.className="nbtn";
  cn.setAttribute("data-mk-ovcancel","1"); cn.textContent="Cancel";
  r2.appendChild(ob); r2.appendChild(cn); d.appendChild(r2);
  cb.addEventListener("change",function(){ ob.disabled=!cb.checked; });
  var m=e.querySelector(":scope > .meta");
  if(m&&m.nextSibling){ e.insertBefore(d,m.nextSibling); } else { e.appendChild(d); }
}
document.addEventListener("click",function(ev){
  var x=ev.target.closest&&ev.target.closest("[data-mk-ovcancel]");
  if(x){ mkOvClose(x.closest("article.entry")); return; }
  var b=ev.target.closest&&ev.target.closest(".mk-override [data-mk-close]");
  if(!b||b.disabled){return;}
  var box=b.closest(".mk-override"), e=box.closest("article.entry"); if(!e){return;}
  var d=box.getAttribute("data-doc"), id=box.getAttribute("data-id"), how=b.getAttribute("data-mk-close");
  if(how==="override"&&!(box.querySelector(".mk-anyway")||{}).checked){return;}
  var mk=MKOV[d+"|"+id]; if(!mk){return;}
  if(obAll().some(function(y){ return y.path==="/today"&&y.doc===d&&y.id===id; })){return;}
  var r={cid:newCid(),path:"/today",doc:d,id:id,act:"status",choice:mk.choice,reason:mk.reason,
         close:how,t:Date.now()};
  mkOvClose(e); delete MKOV[d+"|"+id]; obPut(r); obShow(r); obSend(r);
});
document.addEventListener("keydown",function(ev){
  if(ev.key!=="Escape"){return;}
  var cf=ev.target.closest&&ev.target.closest(".mk-confirm");
  if(cf){ mkClose(cf.closest("article.entry")); }
});
/* The Undo line, in each entry marked since this page was loaded. */
function markPaint(){
  if(!MARKED){return;}
  Object.keys(MARKED).forEach(function(k){
    var p=k.split("|"), e=pane.querySelector(obEntrySel(p[0],p[1])), m=MARKED[k];
    if(!e||e.querySelector(".mk-undo")){return;}
    if(obAll().some(function(x){ return x.path==="/today"&&x.doc===p[0]&&x.id===p[1]; })){return;}
    var d=document.createElement("div"); d.className="mk-undo";
    d.appendChild(document.createTextNode(m.label==="defer"?"You deferred this.":
      m.label==="back"?"You brought this back.":"You marked this "+mkWord(m.label)+"."));
    if(m.undo){
      var u=document.createElement("button"); u.type="button"; u.className="nbtn";
      u.setAttribute("data-mk-undo","1"); u.setAttribute("data-doc",p[0]);
      u.setAttribute("data-id",p[1]); u.textContent="Undo";
      u.title="Put it back as it was. Available until this page is reloaded.";
      d.appendChild(u);
    } else {
      d.appendChild(document.createTextNode(" It cannot be undone from here (it was edited "+
        "in a way that cannot be reversed); ask a session to reopen it."));
    }
    var m2=e.querySelector(":scope > .meta");
    if(m2&&m2.nextSibling){ e.insertBefore(d,m2.nextSibling); } else { e.appendChild(d); }
  });
}

/* ---- filters HIDE. Nothing is ever removed from the DOM. ---- */
/* Whether one entry (or rail button) passes the filters now. */
function applyTest(n,term){
  if(term===undefined){ term=(q.value||"").trim().toLowerCase(); }
  {
    /* A script file is not an entry: it has no status, owner or plate, so only the search
       term applies to it. Without this, "Open" or "On your plate" hid the whole list. */
    if(n.hasAttribute("data-script")||n.hasAttribute("data-rule")){
      return !term||n.getAttribute("data-hay").indexOf(term)>=0; }
    var s=n.getAttribute("data-sclass"), p=n.getAttribute("data-plate")==="1",
        k=n.getAttribute("data-kind");
    if(filt==="plate"&&!p){return false;}
    if(filt==="deferred"&&n.getAttribute("data-deferred")!=="1"){return false;}
    if(filt==="open"&&s!=="open"){return false;}
    if(filt==="resolved"&&s!=="done"){return false;}
    if(filt==="findings"&&k!=="F"&&k!=="S"){return false;}
    if(filt==="today"&&n.getAttribute("data-today")!=="1"){return false;}
    if(filt==="starred"&&!starOn(n.getAttribute("data-doc"),n.getAttribute("data-id"))){
      return false;}
    if(prioSel.value&&prioSel.value.split("|").indexOf(n.getAttribute("data-prio")||"none")<0){
      return false;}
    if(term&&n.getAttribute("data-hay").indexOf(term)<0&&bodyMiss(n,term)){
      return false;}
    return true;
  }
}
function filtering(){ return filt!=="all"||!!prioSel.value||!!(q.value||"").trim(); }
function apply(){
  var term=(q.value||"").trim().toLowerCase();
  var all=scopeAll.getAttribute("aria-pressed")==="true";
  var shown=0,total=0;
  function test(n){ return applyTest(n,term); }
  if(term||prioSel.value){ drawAll(); }   
  if(filtering()){ tailAll(); }           
  railE.querySelectorAll(".ebtn").forEach(function(n){
    total++; var ok=test(n); n.classList.toggle("hid",!ok); if(ok){shown++;}});
  pane.querySelectorAll(".entry").forEach(function(n){
    n.classList.toggle("hid",!test(n));});
  if(term){ lzRewatch(); }
  railE.classList.toggle("tsearching",!!term);
  railE.querySelectorAll(".tdir").forEach(function(d){
    d.classList.toggle("hid",!d.querySelector(".ebtn:not(.hid)"));});
  /* a section header with nothing under it is noise */
  var secs=railE.querySelectorAll(".sec");
  secs.forEach(function(s){
    var n=s.nextElementSibling,any=false;
    while(n&&!n.classList.contains("sec")){
      if(n.classList.contains("ebtn")&&!n.classList.contains("hid")){any=true;break;}
      n=n.nextElementSibling;}
    s.classList.toggle("hid",!any);});
  pane.querySelectorAll(".grouphead").forEach(function(s){
    var n=s.nextElementSibling,any=false;
    while(n&&!n.classList.contains("grouphead")){
      if(n.classList.contains("entry")&&!n.classList.contains("hid")){any=true;break;}
      n=n.nextElementSibling;}
    /* §2.0 keeps its heading and add form even with nothing in it (class "keep"). */
    s.classList.toggle("hid",!any&&!s.classList.contains("keep"));});
  countEl.textContent=shown===total?(total+" shown"):(shown+" of "+total+" shown");
  
  var nm=document.getElementById("nonemsg");
  if(!nm){nm=document.createElement("div");nm.id="nonemsg";nm.className="empty";
    pane.appendChild(nm);}
  nm.textContent="Nothing here matches "+(term?('"'+term+'"'):"this filter")+
    (all||!term?".":" - try Search all docs.");
  nm.classList.toggle("hid",shown!==0);
  if(all&&term){crossSearch(term);}
  else if(filt==="starred"){crossStarred();}
  else if(filt==="deferred"){crossDeferred();}
  else{hideCross();}
  textSearch(term,all);
}

var tBox=null, tSeq=0, tTimer=null;
function hideT(){ tSeq++; if(tTimer){clearTimeout(tTimer);tTimer=null;} if(tBox){tBox.classList.add("hid");} }
function textSearch(term,all){
  if(!term||term.length<2){ hideT(); return; }
  var my=++tSeq;
  if(tTimer){clearTimeout(tTimer);}
  tTimer=setTimeout(function(){ tTimer=null; textFetch(term,all,my,0); },200);
}
/* Exact hits first, then one divider line, then the hits that only hold all the words. No
   divider when all are exact or all are loose; "No exact matches" when none is exact. */
function exactRows(list,fn){
  if(!list.length){return "";}
  var ex=list.filter(function(r){return r.ex;}), lo=list.filter(function(r){return !r.ex;});
  var h=ex.length?"":'<div class="xnone">No exact matches</div>';
  h+=ex.map(fn).join("");
  if(ex.length&&lo.length){ h+='<div class="xdiv">Contain all the words, not the exact phrase</div>'; }
  return h+lo.map(fn).join("");
}
function textFetch(term,all,my,tries){
  searchGet(term).then(function(j){
    if(my!==tSeq){return;}
    var entries=(!all&&(view===SCRIPTS||view==="rule"))?((j&&j.hits)||[]):[];
    var scr=(j&&j.scripts)||[], rules=(j&&j.rules)||[];
    if(!tBox){ tBox=document.createElement("div"); tBox.id="tbox";
      railE.parentNode.insertBefore(tBox,railE); }
    tBox.classList.remove("hid");
    var h="";
    if(entries.length){
      h+='<div class="sec">Entries &middot; '+entries.length+(entries.length>=200?" (first 200)":"")+'</div>'+
        exactRows(entries,function(r){
          return '<button type="button" class="ebtn" data-jump="'+snipHtml(r.d)+'/'+snipHtml(r.i)+'">'+
            '<span class="dot '+snipHtml(r.c)+'"></span><span class="eid">'+snipHtml(r.d)+' '+
            snipHtml(r.i)+'</span><span class="etitle">'+snipHtml(r.t)+'<span class="snip">'+
            snipHtml(r.s)+'</span></span></button>'; });
    }
    var tot=(j&&j.scripts_total)||scr.length;
    h+='<div class="sec">Scripts &middot; '+(scr.length?(tot>scr.length?"first "+scr.length+" of "+tot:tot):"0")+
      (j&&j.loading?" (still reading the script files)":"")+'</div>'+
      exactRows(scr,function(r){
        return '<button type="button" class="ebtn" data-search-script="'+snipHtml(r.rel)+'">'+
          '<span class="kb k-draft">S</span><span class="sp-col">'+
          '<span class="etitle">'+snipHtml(r.t)+'</span>'+
          '<span class="sidtag">'+snipHtml((r.id?r.id+"  ":"")+(r.v?r.v+"  ":"")+r.f)+'</span>'+
          '<span class="snip">'+snipHtml(r.s)+'</span></span></button>'; });
    if(rules.length){
      h+='<div class="sec">Rules &middot; '+rules.length+'</div>'+exactRows(rules,function(r){
        return '<button type="button" class="ebtn" data-search-rule="'+snipHtml(r.c)+'">'+
          '<span class="eid">'+snipHtml(r.c)+'</span><span class="etitle">'+snipHtml(r.t)+
          '<span class="snip">'+snipHtml(r.s)+'</span></span></button>'; });
    }
    tBox.innerHTML=h;
    /* The script files are read in the background after a restart; ask again shortly. */
    if(j&&j.loading&&tries<8){
      searchHeld={term:null,p:null};
      setTimeout(function(){ if(my===tSeq){ textFetch(term,all,my,tries+1); } },1500); }
  }).catch(function(){});
}
function openSearchScript(rel){
  var nh="#scripts/p/"+rel.split("/").map(encodeURIComponent).join("/");
  if(location.hash===nh){ route(); } else { location.hash=nh; }
}

/* ---- search across ALL docs, not just the open one ---- */
var crossBox=null;
function hideCross(){ if(crossBox){crossBox.classList.add("hid");} }
function crossSearch(term){
  if(!crossBox){ crossBox=document.createElement("div");
    crossBox.id="cross"; railE.parentNode.insertBefore(crossBox,railE);}
  crossBox.classList.remove("hid");
  var hits=IDX.filter(function(r){return r.h.indexOf(term)>=0;}).slice(0,300);
  crossFull(term,hits);
  crossBox.innerHTML='<div class="sec">All docs &middot; '+hits.length+' match'+
    (hits.length===1?"":"es")+'</div>'+hits.map(function(r){
      return '<button type="button" class="ebtn" data-jump="'+r.d+'/'+r.i+'">'+
        '<span class="dot '+r.c+'"></span><span class="eid">'+r.d+' '+r.i+'</span>'+
        '<span class="etitle">'+r.t+'</span>'+(r.p?'<span class="pin">YOU</span>':"")+
        '</button>';}).join("");
  starPaint(crossBox);
}


var pin=null;
function unpin(){ if(pin){ pin=null; pane.style.overflowAnchor=""; } }
["wheel","touchstart","pointerdown","keydown"].forEach(function(ev){
  window.addEventListener(ev,unpin,{passive:true,capture:true}); });

function paneScrolls(){ return !window.matchMedia("(max-width:820px)").matches; }
function nudge(d){ if(paneScrolls()){ pane.scrollTop+=d; } else { window.scrollBy(0,d); } }
function drift(e,off){
  var want=parseFloat(window.getComputedStyle(e).scrollMarginTop)||0;
  var base=paneScrolls()?pane.getBoundingClientRect().top:0;
  return (e.getBoundingClientRect().top-base)-(want-(off||0));
}
function jump(dom,off){
  /* A link to an entry the chosen priority level hides: the level is let go, or the link would
     land nowhere. */
  var hidE=byDom(dom);
  if(hidE&&prioSel.value&&hidE.classList.contains("hid")){ prioSel.value=""; apply(); }
  var e=document.getElementById(dom);
  if(!e){return false;}
  
  if(lzIs(e)){ lzFill([e],true); }
  drawThrough(e);   
  off=Math.max(0,off||0);
  if(!paneScrolls()){ setCol("read"); }   /* the pane is display:none in the other columns */
  nudge(drift(e,off));
  var p={t0:performance.now()}; pin=p;
  
  pane.style.overflowAnchor="none";
  (function tick(){
    if(pin!==p){ if(!pin){pane.style.overflowAnchor="";} return; }
    var el=document.getElementById(dom);
    if(!el){pin=null;pane.style.overflowAnchor="";return;}
    var now=performance.now(), d=drift(el,off);
    if(Math.abs(d)>1){ nudge(d); }
    if(now-p.t0>6000){ pin=null; pane.style.overflowAnchor=""; savePlace(); return; }
    window.setTimeout(tick,60);   
  })();
  mark(dom); setCol("read"); savePlace(); return true;
}

function offIn(dom){
  var e=dom&&document.getElementById(dom);
  return e?Math.max(0,Math.round(-drift(e,0))):0;
}

var SS="claude-orchdoc-reader-place";
function savePlace(){
  try{window.sessionStorage.setItem(SS,JSON.stringify(
    {doc:view,entry:cur,off:offIn(cur),scroll:pane.scrollTop}));}catch(e){}
}
function isReload(){
  try{ var n=performance.getEntriesByType("navigation")[0];
       return !!n&&(n.type==="reload"||n.type==="back_forward"); }catch(e){ return false; }
}
function readPlace(){
  try{var v=window.sessionStorage.getItem(SS);return v?JSON.parse(v):null;}
  catch(e){return null;}
}

var asking={}, loads=0;

var DRAW={gen:0,n:0}, DRAW_FIRST=4, DRAW_MS=25, RAIL_FIRST=60, RAIL_STEP=100;

var TAIL=null, TAIL_MIN=400000, TAIL_FIRST=60000, TAIL_MS=16, TAIL_CUT="</article>";
/* The first place at or after `from` where the HTML of a doc's view can be cut; its end if none. */
function tailCut(s,from){
  var k=from;
  while((k=s.indexOf(TAIL_CUT,k))>=0){ k+=TAIL_CUT.length;
    if(s.startsWith('<article class="entry',k)||s.startsWith('<h2 class="grouphead',k)){ return k; } }
  return s.length;
}
/* What of the view `d` goes into the pane now. `revs` comes with a doc's own view only, and names
   its entries. A view opened with a filter on is put in whole, as before. */
function tailStart(doc,d){
  TAIL=null;
  var s=d.body||"";
  if(!d.revs||!d.revs.ids||s.length<TAIL_MIN||filtering()){ return s; }
  var at=tailCut(s,TAIL_FIRST);
  if(at<s.length){ TAIL={doc:doc,s:s,at:at,n:100000,ids:d.revs.ids}; }
  return s.slice(0,at);
}
/* Puts in the part up to `end`, wired. */
function tailAdd(end){
  var T=TAIL, d=document.createElement("div"), f=document.createDocumentFragment(),
      nm=document.getElementById("nonemsg"), i, es, st;
  d.innerHTML=T.s.slice(T.at,end); T.at=end;
  if(end>=T.s.length){ TAIL=null; }
  for(i=0;i<d.children.length;i++){ d.children[i].classList.add("later"); }
  noteWire(d);
  es=[].slice.call(d.querySelectorAll(".entry")); st=es.filter(lzIs);
  while(d.firstChild){ f.appendChild(d.firstChild); }
  i=waiting(pane)||f.firstElementChild;
  pane.insertBefore(f,nm&&nm.parentNode===pane?nm:null);
  pane._drawnTo=i;   /* the part goes in before the last child, where waiting() may have ended */
  if(obs){ es.forEach(function(e){ obs.observe(e); }); }
  if(LZ.obs){ st.forEach(function(e){ LZ.obs.observe(e); }); } else if(st.length){ lzFill(st); }
}
function tailStep(){
  var t=performance.now(), T=TAIL; tailAdd(tailCut(T.s,T.at+T.n));
  T.n=Math.max(20000,Math.min(400000,Math.round(T.n*TAIL_MS/Math.max(1,performance.now()-t))));
}
function tailAll(){ if(TAIL){ tailAdd(TAIL.s.length); } }
function tailTo(mark){ var k=TAIL.s.indexOf(mark,TAIL.at); if(k>=0){ tailAdd(tailCut(TAIL.s,k)); } }
/* The entry `id` of doc `slug` (or, with no id, all of it) is about to be looked for. */
function tailNeed(slug,id){
  if(!TAIL||slug!==TAIL.doc){ return; }
  if(!id){ tailAll(); return; }
  if(TAIL.ids[id]!==undefined){ tailTo(' data-doc="'+slug+'" data-id="'+id+'" data-status="'); }
}
function tailNeedDom(dom){
  if(TAIL&&dom&&dom.indexOf("entry-"+TAIL.doc+"-")===0){ tailTo(' id="'+dom+'" data-doc="'); } }
function byDom(dom){ tailNeedDom(dom); return document.getElementById(dom); }
function drawing(){ return pane.hasAttribute("data-drawing"); }
/* Tells the scroll-jump record (PERF_JS) that the pane's next big move is the Reader's own. */
function markOwnScroll(top){
  if(window.__perf){ window.__perf.own={id:pane.id,top:top,t:performance.now()}; } }
function drawDone(){ DRAW.gen++; pane.removeAttribute("data-drawing"); }

function waiting(box){
  var e=box._drawnTo;
  if(!e||e.parentNode!==box){ e=box.firstElementChild; }
  while(e&&!e.classList.contains("later")&&e.nextElementSibling){ e=e.nextElementSibling; }
  box._drawnTo=e;
  return e&&e.classList.contains("later")?e:null;
}
function drawLater(){
  drawDone();
  var k=pane.children, r=railE.children, big=!!TAIL||k.length>60, longRail=r.length>RAIL_FIRST*2;
  if(!big&&!longRail){ return; }
  if(big){ for(var i=DRAW_FIRST;i<k.length;i++){ k[i].classList.add("later"); } }
  
  if(longRail){ for(var j=RAIL_FIRST;j<r.length;j++){ r[j].classList.add("later"); } }
  pane.setAttribute("data-drawing","1");
  var gen=DRAW.gen, started=false, turn=false; DRAW.n=4;
  function step(){
    if(gen!==DRAW.gen){ return; }
    if(document.hidden){ drawAll(); return; }
    
    if(asking[view]&&performance.now()-(asking[view].t0||0)<1000){ window.setTimeout(step,50); return; }
    /* a step of its own for each part put in, after the step that draws */
    turn=!turn;
    if(TAIL&&!turn){ tailStep(); window.setTimeout(step,0); return; }
    var t=performance.now();
    reveal(railE,RAIL_STEP);
    if(!drawSome(DRAW.n)){ return; }
    void pane.scrollHeight;   
    var ms=performance.now()-t;
    DRAW.n=ms>DRAW_MS?Math.max(1,Math.floor(DRAW.n*DRAW_MS/ms)):ms<DRAW_MS/2?Math.min(200,DRAW.n*2):DRAW.n;
    window.setTimeout(step,0);
  }
  /* the first step after the first frame, so the top of the view is on screen before it */
  function kick(){ if(!started){ started=true; step(); } }
  window.requestAnimationFrame(function(){ window.setTimeout(kick,0); });
  window.setTimeout(kick,200);   /* no animation frames in a tab opened behind this one */
}
/* Draws the next n children of `box` still waiting; returns whether any are left. */
function reveal(box,n){
  var e=waiting(box);
  while(e&&n>0){
    e.classList.remove("later"); n--;
    var nx=e.nextElementSibling;
    e=(nx&&nx.classList.contains("later"))?nx:waiting(box);
  }
  return !!e;
}
/* Draws the next n children of the pane; false once nothing is left to draw anywhere. */
function drawSome(n){
  var more=reveal(pane,n);
  if(!more&&TAIL){ tailStep(); reveal(pane,n); return true; }
  if(more||waiting(railE)){ return true; }
  drawDone(); return false;
}
function drawAll(){
  if(!drawing()){ return; }
  tailAll();
  [pane,railE].forEach(function(box){
    box.querySelectorAll(":scope>.later").forEach(function(e){ e.classList.remove("later"); }); });
  drawDone();
}
/* Draws everything above `el` and `el`, and a few after it, so it can be landed on; and the
   whole rail, whose row for it is scrolled to. */
function drawThrough(el){
  if(!drawing()){ return; }
  reveal(railE,1e9);
  while(el&&el.parentNode!==pane){ el=el.parentNode; }
  if(!el){ return; }
  var e=waiting(pane);
  if(e&&(e===el||(e.compareDocumentPosition(el)&4))){
    while(e){ e.classList.remove("later"); if(e===el){ break; } e=e.nextElementSibling; } }
  drawSome(16);
}
/* Draws until the view is tall enough to stand at scrollTop `px`. */
function drawTo(px){
  var n=2;
  while((TAIL||waiting(pane))&&pane.scrollHeight<px+3*Math.max(pane.clientHeight,600)){
    drawSome(n); n=Math.min(64,n*2); }
}
/* Drops a view so the next load() reads it again: after a save, the request already on its way
   may hold the view from before the save, so it is dropped too, and its answer is not kept. */
function forget(v){ delete cache[v]; delete asking[v]; }
function load(doc,then,restore){
  if(view===doc&&cache[doc]){ if(then){then();} return; }
  if(view===doc&&asking[doc]){
    if(then){ asking[doc].then(function(){ if(view===doc&&cache[doc]){then();} },
                               function(){}); }
    return; }
  
  if(window.scriptDirty&&window.scriptDirty()&&!window.confirm(
      "You have unsaved script edits. Leave them? (A copy stays in this browser and is "+
      "offered back the next time you open that editor.)")){
    if(window.scriptHash){ history.replaceState(null,"",window.scriptHash()); }
    return; }
  if(window.scriptClosed){ window.scriptClosed(); }
  
  if(view!==doc&&STALE[view]){ forget(view); delete STALE[view]; }
  view=doc; var mine=++loads;
  railD.querySelectorAll(".dbtn").forEach(function(b){
    b.setAttribute("aria-current",b.getAttribute("data-doc")===doc?"true":"false");});
  function paint(d){
    var st0=pane.scrollTop;
    railE.innerHTML=d.nav; pane.innerHTML=tailStart(doc,d); cur=null;
    
    drawLater(); if(restore&&st0){ drawTo(st0); }
    revBase(doc,d);
    bodyCache={}; starPaint(railE); lzWire(); apply(); spy(); noteWire(pane); draftRestore(pane); docInsWire();
    obShowAll(); nsPaint();
    
    if(!restore){pane.scrollTop=0; markOwnScroll(0);}
    if(then){then();}
  }
  if(cache[doc]){paint(cache[doc]);return;}
  railE.innerHTML='<div class="count">loading...</div>';
  ask(doc);
  asking[doc].then(function(d){ if(mine===loads&&view===doc){ paint(d); } })
    .catch(function(e){ if(mine===loads&&view===doc){
      railE.innerHTML='<div class="count">failed: '+e+'</div>'; } });
}
/* The one request for a view not held: asking[doc] is it until it is answered. */
function ask(doc){
  if(!asking[doc]){
    
    /* revDrop keeps CREV[doc] at the answer from before this read, which is what the view is
       judged against later. */
    var req=fetchWithin("/doc/"+encodeURIComponent(doc),null,FETCH_LOAD_MS)
      .then(function(d){ if(asking[doc]!==req){ return d; }   /* forgotten while on its way */
        cache[doc]=d;
        if(d.count!==undefined){ var tb=document.getElementById("today-badge");
          if(tb){ tb.textContent=d.count; tb.classList.toggle("zero",!d.count); } }
        return d; });
    var gone=function(){ if(asking[doc]===req){ delete asking[doc]; } };
    req.t0=performance.now(); asking[doc]=req; req.then(gone,gone);
  }
}

railD.addEventListener("pointerdown",function(ev){
  var b=ev.pointerType==="mouse"&&ev.button===0&&ev.target.closest&&ev.target.closest("[data-doc].dbtn"),
      d=b&&b.getAttribute("data-doc");
  if(d&&d!==view&&!cache[d]){ ask(d); } });

var PLATE="__plate__", SCRIPTS="__scripts__", TODAY="__today__", PLATEPRIO="__plateprio__";
function docOf(seg){
  if(!seg||seg==="plate"||seg===PLATE){return PLATE;}
  if(seg==="plate-priority"||seg===PLATEPRIO){return PLATEPRIO;}
  /* Scripts get a readable hash for the same reason the plate does: `#scripts/<id>`. */
  if(seg==="scripts"||seg===SCRIPTS){return SCRIPTS;}
  if(seg==="today"||seg===TODAY){return TODAY;}
  return seg;
}

function tabTitle(){
  
  var h=(HASH_OWED||location.hash||"").replace(/^#/,"");
  document.title=h?h.split("/").slice(0,2).join(" ")+" · OrchDoc":"OrchDoc reader";
}
["replaceState","pushState"].forEach(function(n){
  var orig=history[n];
  history[n]=function(){ var r=orig.apply(this,arguments); try{ tabTitle(); }catch(e){} return r; };
});
window.addEventListener("hashchange",tabTitle);
tabTitle();

function route(first){
  var h=(location.hash||"").replace(/^#/,"");
  if(!h){
    
    var pl=readPlace();
    if(pl&&pl.doc){
      load(pl.doc,function(){
        if(pl.entry&&byDom(pl.entry)){jump(pl.entry,pl.off);}
        else if(pl.scroll){drawTo(pl.scroll); pane.scrollTop=pl.scroll;}
      },true);
      return;
    }
    load("__plate__"); return;
  }
  var p=h.split("/");
  if(docOf(p[0])===SCRIPTS){
    load(SCRIPTS,function(){
      
      if(p[1]==="p"&&window.openScriptPath){ window.openScriptPath(p.slice(2)); }
      else if(p[1]&&p[2]==="compare"&&window.openCompare){ window.openCompare(p[1]); }
      else if(p[1]&&window.openScript){ window.openScript(p[1]); } },true);
    return;
  }
  if(p.length===2){
    
    var dom0="entry-"+p[0]+"-"+p[1], pl0=(first&&isReload())?readPlace():null;
    
    if(pl0&&pl0.entry&&pl0.entry!==dom0&&pl0.doc===docOf(p[0])){ dom0=pl0.entry; }
    var off0=(pl0&&pl0.entry===dom0)?pl0.off:0;
    load(docOf(p[0]),function(){ if(!jump(dom0,off0)&&dom0!=="entry-"+p[0]+"-"+p[1]){
      jump("entry-"+p[0]+"-"+p[1]); } },true);
  } else {
    var pl1=(first&&isReload())?readPlace():null;
    if(pl1&&pl1.doc===docOf(p[0])&&pl1.entry){
      load(docOf(p[0]),function(){ if(byDom(pl1.entry)){ jump(pl1.entry,pl1.off); } },true);
    } else { load(docOf(p[0])); }
  }
}

document.addEventListener("click",function(ev){
  
  var al=HASH_OWED&&ev.target.closest&&ev.target.closest("a[href*='#']");
  if(al&&!ev.defaultPrevented&&ev.button===0&&!ev.ctrlKey&&!ev.metaKey&&!ev.shiftKey&&!ev.altKey&&
     al.hash===location.hash&&al.pathname===location.pathname&&al.host===location.host&&
     (!al.target||al.target==="_self")){
    var lp=al.hash.replace(/^#/,"").split("/");
    if(lp.length===2&&lp[0]===view&&byDom("entry-"+lp[0]+"-"+lp[1])){
      ev.preventDefault(); jump("entry-"+lp[0]+"-"+lp[1]); return; } }
  var d=ev.target.closest&&ev.target.closest("[data-doc].dbtn");
  if(d){ var s=d.getAttribute("data-doc");
    /* Scripts get `#scripts` for the same reason the plate gets `#plate`. */
    if(s===SCRIPTS){ location.hash="scripts"; load(s); setCol("list"); return; }
    /* The plate gets `#plate`, never "" - see the note above `route()`. */
    if(s===PLATEPRIO){ location.hash="plate-priority"; load(s); setCol("list"); return; }
    location.hash=s===PLATE?"plate":s===TODAY?"today":s;
    load(s); setCol("list"); return; }
  var g=ev.target.closest&&ev.target.closest("[data-goto]");
  if(g){ jump(g.getAttribute("data-goto")); return; }
  /* §1 Links and docs: open the fold and LAND on it. */
  var lb=ev.target.closest&&ev.target.closest("[data-links]");
  if(lb){ var ld=document.getElementById(lb.getAttribute("data-links"));
    if(ld){ ld.open=true; ld.scrollIntoView({behavior:"auto",block:"start"}); setCol("read"); }
    return; }
  var ss=ev.target.closest&&ev.target.closest("[data-search-script]");
  if(ss){ openSearchScript(ss.getAttribute("data-search-script")); return; }
  var sr=ev.target.closest&&ev.target.closest("[data-search-rule]");
  if(sr){ var rh="#rule/"+sr.getAttribute("data-search-rule");
    if(location.hash===rh){ route(); } else { location.hash=rh; } return; }
  var j=ev.target.closest&&ev.target.closest("[data-jump]");
  if(j){ var t=j.getAttribute("data-jump").split("/");
    load(t[0],function(){jump("entry-"+t[0]+"-"+t[1]);},true); return; }
  var na=ev.target.closest&&ev.target.closest("[data-note-add]");
  if(na){ noteEditor(noteSection(na),"",""); return; }
  var ia=ev.target.closest&&ev.target.closest("[data-instruct-add]");
  if(ia){ instructEditor(noteSection(ia)); return; }
  var apa=ev.target.closest&&ev.target.closest("[data-approve-all]");
  if(apa){
    var asec=noteSection(apa);
    if(asec&&!apa.disabled){
      approveSend(asec,"APPROVED: all recommendations.");
      /* Held for a moment so a double click does not send it twice. */
      apa.disabled=true; setTimeout(function(){ apa.disabled=false; },1500); }
    return; }
  var bxi=ev.target.closest&&ev.target.closest("[data-box-instruct]");
  if(bxi){ var bm=bxi.closest(".subap,.subdo"); if(bm){ boxEditor(bm); } return; }
  var bxs=ev.target.closest&&ev.target.closest("[data-boxins-send]");
  if(bxs){
    var bb=bxs.closest(".box-ins"), bent=bb&&bb.closest(".entry"),
        bsec=bent&&bent.querySelector(".notes[data-wired]"), btx=bb&&bb.querySelector("textarea");
    if(!bb||!bsec||!btx){ return; }
    if(!btx.value.trim()){ noteSay(bb,"note-err","Nothing to send — the instruction is empty."); return; }
    if(bb._mark){ bb._mark._boxEd=null; }
    obSave(bb,bsec,"/instruct",btx.value);
    return; }
  var bxc=ev.target.closest&&ev.target.closest("[data-boxins-cancel]");
  if(bxc){ var cb=bxc.closest(".box-ins"), cta=cb&&cb.querySelector("textarea");
    if(cb&&cta&&cta.value.trim()&&!window.confirm("Discard what you typed in this box? It has not been sent.")){ return; }
    if(cb){ draftDel(cb); if(cb._mark){ cb._mark._boxEd=null; } if(cb.parentNode){ cb.parentNode.removeChild(cb); } }
    return; }
  var aps=ev.target.closest&&ev.target.closest("[data-approve-sub]");
  if(aps){
    var sent=aps.closest(".entry"), ssec=sent&&sent.querySelector(".notes[data-wired]");
    var sm=aps.closest(".subap,.subdo");
    if(sent&&sm&&!aps.disabled&&subIsTodo(sent)){
      
      var tr2={cid:newCid(),path:"/today",doc:sent.getAttribute("data-doc")||"",
               id:sent.getAttribute("data-id")||"",act:"tick",box:sm.getAttribute("data-sub")||"",
               t:Date.now()};
      obPut(tr2); aps.disabled=true; aps.textContent="Saving..."; obShow(tr2); obSend(tr2);
      return; }
    if(ssec&&sm&&!aps.disabled){
      approveSend(ssec,sm.getAttribute("data-send")||(subPrefix(sent)+sm.getAttribute("data-sub"))); }
    return; }
  var idn=ev.target.closest&&ev.target.closest("[data-instruct-done]");
  if(idn){ var rb=idn.closest(".note-edit");
    /* The entry already shows the instruction; Close only takes the receipt away. */
    if(rb&&rb.parentNode){ rb.parentNode.removeChild(rb); } return; }
  var isv=ev.target.closest&&ev.target.closest("[data-instruct-save]");
  if(isv){
    var ibox=isv.closest(".note-edit"), isec=noteSection(isv);
    var ita=ibox.querySelector("textarea"), itxt=ita.value;
    if(!itxt.trim()){ noteSay(ibox,"note-err",
      "Nothing to send \u2014 the instruction is empty."); return; }
    
    obSave(ibox,isec,"/instruct",itxt);
    return; }
  var ne=ev.target.closest&&ev.target.closest("[data-note-edit]");
  if(ne){ var n=ne.closest(".note");
    noteEditor(noteSection(ne),n.getAttribute("data-nid"),
               (function(b){ return (b.getAttribute("data-raw")||b.textContent).trim(); })
                 (n.querySelector(".note-b"))); return; }
  var nc=ev.target.closest&&ev.target.closest("[data-note-cancel]");
  if(nc){ var b=nc.closest(".note-edit");
    
    if(unsaved(b)&&!window.confirm("Discard what you typed in this box? It has not been "+
        (boxKind(b)==="instruct"?"sent.":"saved."))){return;}
    draftDel(b); b.parentNode.removeChild(b); return; }
  var dop=ev.target.closest&&ev.target.closest("[data-draft-open]");
  if(dop){ draftOpen(dop.getAttribute("data-draft-open")); return; }
  var ddr=ev.target.closest&&ev.target.closest("[data-draft-drop]");
  if(ddr){ draftDrop(ddr.getAttribute("data-draft-drop")); return; }
  var wdel=ev.target.closest&&ev.target.closest("[data-docins-del]");
  if(wdel){
    var wsec=noteSection(wdel), wnid=wdel.getAttribute("data-docins-del");
    /* With its instruction note still on it, this is that note's own Delete, as before. */
    var tn=wnid&&wsec.querySelector('.note[data-nid="'+CSS.escape(wnid)+'"] [data-note-del]');
    if(tn){ tn.click(); return; }
    
    if(!window.confirm(docInsConfirm(wsec.getAttribute("data-notes-doc"),
        +(wsec.closest(".entry").getAttribute("data-ins-count")||0)))){return;}
    wdel.disabled=true;
    notePost({token:NOTE_TOKEN,doc:wsec.getAttribute("data-notes-doc"),
              id:wsec.getAttribute("data-notes-id"),del:1,bg:1},
      function(j){ var _for=wsec.getAttribute("data-notes-for");
        afterWrite(wsec.getAttribute("data-notes-doc"),wsec.getAttribute("data-notes-id"),_for,
          function(){ noteLandingWarnings(_for,"",j,"Deleted"); }); },
      function(why){ wdel.disabled=false;
        noteSay(wsec,"note-err","Not deleted - "+docInsWhy(why)); });
    return; }
  var idel=ev.target.closest&&ev.target.closest("[data-img-del]");
  if(idel){
    var inote=idel.closest(".note"), isec=noteSection(idel), ia=idel.previousElementSibling;
    var nb=inote.querySelector(".note-b"), raw=nb.getAttribute("data-raw")||"";
    var mark=ia&&ia.getAttribute("data-mark");
    if(!mark||raw.indexOf(mark)<0){ noteSay(isec,"note-err","Could not find that image in the note - reload the page."); return; }
    if(!window.confirm("Remove this image from the note? The words stay, and the item stays where it is."+
        (inote.getAttribute("data-kind")==="instruction"
          ? " The instruction counts as changed, so "+isec.getAttribute("data-notes-doc")+" is shown it again."
          : ""))){return;}
    idel.disabled=true;
    var ntext=raw.replace(mark,"[image removed]").trim();
    notePost({token:NOTE_TOKEN,doc:isec.getAttribute("data-notes-doc"),
              id:isec.getAttribute("data-notes-id"),nid:inote.getAttribute("data-nid"),text:ntext,
              bg:1},
      function(j){ var _for=isec.getAttribute("data-notes-for");
        afterWrite(isec.getAttribute("data-notes-doc"),isec.getAttribute("data-notes-id"),_for,
          function(){ noteLandingWarnings(_for,"",j,"Image removed"); }); },
      function(why){ idel.disabled=false; noteSay(isec,"note-err","Image NOT removed \u2014 "+why); });
    return; }
  var nd=ev.target.closest&&ev.target.closest("[data-note-del]");
  if(nd){
    
    var nn=nd.closest(".note"), sec=noteSection(nd);
    
    var docLevel=nn.getAttribute("data-kind")==="instruction"&&docInsItem(nd.closest(".entry"));
    var msg=docLevel
      ? docInsConfirm(sec.getAttribute("data-notes-doc"),
                      +(nd.closest(".entry").getAttribute("data-ins-count")||0))
      : nn.getAttribute("data-kind")==="instruction"
      ? "Delete this instruction? It is removed from the OrchDoc, and "+
        sec.getAttribute("data-notes-doc")+" stops being shown it. If they have already "+
        "been shown it they may be acting on it now - deleting it does not tell them to "+
        "stop."
      : "Delete this note? It is removed from the OrchDoc itself.";
    if(!window.confirm(msg)){return;}
    nd.disabled=true;
    notePost({token:NOTE_TOKEN,doc:sec.getAttribute("data-notes-doc"),
              id:sec.getAttribute("data-notes-id"),nid:nn.getAttribute("data-nid"),
              del:true,bg:1},
      function(j){ var _for=sec.getAttribute("data-notes-for");
        afterWrite(sec.getAttribute("data-notes-doc"),sec.getAttribute("data-notes-id"),_for,
          function(){ noteLandingWarnings(_for,"",j,"Deleted"); }); },
      function(why){ nd.disabled=false;
        noteSay(sec,"note-err","Not deleted \u2014 "+(docLevel?docInsWhy(why):why)); });
    return; }
  var ns=ev.target.closest&&ev.target.closest("[data-note-save]");
  if(ns){
    var box=ns.closest(".note-edit"), sec2=noteSection(ns);
    var nta=box.querySelector("textarea"), txt=nta.value;
    if(!txt.trim()){ noteSay(box,"note-err","Nothing to save \u2014 the note is empty.");
      return; }
    /* Into the outbox; the editor closes now and the note shows "sending". If the
       writer refuses it, the text comes back in a box with the reason (obRefused). */
    obSave(box,sec2,"/note",txt);
    return; }
  var f=ev.target.closest&&ev.target.closest("[data-filter]");
  if(f){ filt=f.getAttribute("data-filter");
    document.querySelectorAll("[data-filter]").forEach(function(b){
      b.setAttribute("aria-pressed",b===f?"true":"false");});
    apply(); return; }
  var m=ev.target.closest&&ev.target.closest("[data-col-set]");
  if(m){ document.body.setAttribute("data-col",m.getAttribute("data-col-set"));
    document.querySelectorAll("[data-col-set]").forEach(function(b){
      b.setAttribute("aria-pressed",b===m?"true":"false");}); return; }
  if(ev.target.closest&&ev.target.closest("#scope-all")){
    var on=scopeAll.getAttribute("aria-pressed")==="true";
    scopeAll.setAttribute("aria-pressed",on?"false":"true"); apply(); return;}
});
q.addEventListener("input",apply);
prioSel.addEventListener("change",apply);
pane.addEventListener("input",function(ev){
  var t=ev.target, b=t&&t.tagName==="TEXTAREA"&&t.closest(".note-edit");
  if(b){ draftPut(b); }
});
window.addEventListener("storage",function(e){
  if(!e.key||e.key.indexOf(DK)===0){ barReset(); } });
/* Asks before leaving ONLY when the browser refused to store the text, because only then is
   leaving a loss. With a stored draft the text comes back on the next visit. */
window.addEventListener("beforeunload",function(e){
  var lost=false;
  pane.querySelectorAll(".note-edit").forEach(function(b){
    var ta=b.querySelector("textarea");
    if(ta&&unsaved(b)&&!draftPut(b,ta.readOnly)){ lost=true; } });
  
  Object.keys(OBM).forEach(function(c){ if(!obKept(OBM[c])){ lost=true; } });
  if(lost){ e.preventDefault(); e.returnValue=""; }
});
window.addEventListener("hashchange",function(ev){
  HASH_OWED=null;   
  
  try{
    var asked=new URL(ev.newURL).hash;
    if(asked&&spyHash&&location.hash===spyHash&&asked!==location.hash){
      history.replaceState(null,"",asked); }
  }catch(e){}
  var h=(location.hash||"").replace(/^#/,""); var p=h.split("/");
  if(p.length===2){ tailNeed(p[0],p[1]); }   
  if(p.length===2&&p[0]===view&&document.getElementById("entry-"+p[0]+"-"+p[1])){
    jump("entry-"+p[0]+"-"+p[1]); }
  else { if(STALE[view]){ forget(view); delete STALE[view]; view=null; } route(); }
});
/* Scroll position is saved too, so a reload between entries comes back between them. */
var _st=null;
pane.addEventListener("scroll",function(){
  if(_st){return;}
  _st=setTimeout(function(){_st=null;savePlace();},250);
});

// typing". The old handler also fired INSIDE the note boxes and the script editor, so a "/" typed
// there was eaten and the cursor jumped away. Now it never fires while any text field has focus.
function typingInField(el){
  if(!el||el===document.body){return false;}
  var t=(el.tagName||"").toUpperCase();
  return t==="INPUT"||t==="TEXTAREA"||t==="SELECT"||el.isContentEditable;
}
document.addEventListener("keydown",function(e){
  if(e.key==="\\"&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&document.activeElement!==q
     &&!typingInField(document.activeElement)){e.preventDefault();q.focus();q.select();}
  if(e.key==="Escape"&&document.activeElement===q){q.value="";apply();q.blur();}
});
noteWire(pane);
route(true);
/* What the outbox still holds from before this page was loaded goes now. */
obAll().forEach(function(r){ obSend(r); });
})();
"""
JS = JS.replace("__SUB_APPROVE_SHARED__", SUB_APPROVE_SHARED_JS)
JS = JS.replace("__TOKEN_REFRESH_SHARED__", TOKEN_JS.TOKEN_REFRESH_JS)


LANDING_CSS = r"""
#landing-ind{position:fixed;left:1rem;bottom:1rem;z-index:59;
  max-width:min(30rem,calc(100vw - 2rem));background:var(--panel);color:var(--ink);
  border:1px solid var(--line);border-left:4px solid var(--gold);border-radius:8px;
  box-shadow:0 6px 24px rgba(0,0,0,.18);font-size:.75rem}
#landing-ind[hidden]{display:none}
#landing-ind .li-head{display:block;width:100%;margin:0;padding:.35rem .7rem;border:0;
  background:none;color:inherit;font:inherit;font-weight:650;text-align:left;cursor:pointer}
#landing-ind .li-head:disabled{cursor:default}
#landing-ind .li-head:focus-visible{outline:2px solid var(--gold);outline-offset:-2px}
#landing-ind .li-more{padding:0 .7rem .5rem;max-height:40vh;overflow:auto}
#landing-ind .li-more[hidden]{display:none}
#landing-ind .li-row{margin:.3rem 0 0;color:var(--ink);overflow-wrap:anywhere}
#landing-ind.li-ok{border-left-color:var(--done)}
#landing-ind.li-ok .li-head{color:var(--done)}
#landing-ind.li-fail{border-color:var(--openline);border-left-color:var(--open);
  background:var(--openbg)}
#landing-ind.li-fail .li-head{color:var(--open)}
#landing-ind.li-off{border-left-color:var(--mut)}
#landing-ind.li-off .li-head{color:var(--mut)}

.note-state{display:inline-block;margin:0 .45rem 0 0;padding:0 .4rem;border:1px solid;
  border-radius:999px;font-size:.7rem;font-weight:700;letter-spacing:0;text-transform:none;
  line-height:1.5;vertical-align:baseline;white-space:nowrap}
.note-state[data-state="sending"]{color:var(--mut)}
.note-state[data-state="saved"]{color:var(--goldink)}
.note-state[data-state="landed"]{color:var(--done)}
.note-state[data-state="failing"]{color:var(--open);background:var(--openbg);
  white-space:normal;overflow-wrap:anywhere;max-width:100%;border-radius:.5rem}
.note-state[data-state="off"]{color:var(--mut)}
.et .note-state{margin:0 0 0 .5rem;font-size:.68rem;vertical-align:middle}

#copy-banner{flex:0 0 auto;padding:.45rem .9rem;background:var(--openbg);color:var(--ink);
  border-bottom:1px solid var(--openline);border-left:4px solid var(--open);font-size:.85rem;
  line-height:1.45;overflow-wrap:anywhere}
#copy-banner[hidden]{display:none}
#copy-banner .cb-top{display:flex;align-items:center;gap:.5rem}
#copy-banner .cb-sum{flex:1 1 auto;min-width:0;display:-webkit-box;-webkit-line-clamp:2;
  -webkit-box-orient:vertical;overflow:hidden}
#copy-banner .cb-btn{flex:0 0 auto;font:inherit;color:inherit;background:transparent;
  border:1px solid var(--openline);border-radius:.35rem;padding:0 .5rem;line-height:1.4;
  cursor:pointer}
#copy-banner .cb-btn:hover{text-decoration:underline}
#copy-banner .cb-btn:focus-visible{outline:2px solid var(--open);outline-offset:1px}
#copy-banner .cb-x{font-size:1.2em;line-height:1.1;padding:0 .45rem}
#copy-banner .cb-list{margin:.3rem 0 .1rem;padding-left:1.2rem;font-size:.8rem;
  max-height:30vh;overflow-y:auto}
#copy-banner .cb-list[hidden]{display:none}
#copy-banner .cb-list li{margin:.1rem 0}
#copy-banner .cb-note{list-style:none;margin-left:-1.2rem;color:var(--mut)}
"""

LANDING_JS = r"""
(function(){
if(typeof NOTE_TOKEN==="undefined"||!NOTE_TOKEN){return;}
var PW=window.__perf?window.__perf.wrap:function(n,f){return f;};
show=PW("landing.show",show); poll=PW("landing.poll",poll);
var box=document.createElement("div");
box.id="landing-ind"; box.hidden=true;
box.setAttribute("role","status"); box.setAttribute("aria-live","polite");
var head=document.createElement("button"); head.type="button"; head.className="li-head";
var more=document.createElement("div"); more.className="li-more"; more.hidden=true;
box.appendChild(head); box.appendChild(more); document.body.appendChild(box);
var timer=null, inflight=false, busy=false, poked=false, savedTill=0;
function clip(s,n){ s=String(s==null?"":s); return s.length>n?s.slice(0,n-3)+"...":s; }
function times(n){ return n+" time"+(n===1?"":"s"); }
head.addEventListener("click",function(){
  more.hidden=!more.hidden; head.setAttribute("aria-expanded",more.hidden?"false":"true");
});

var cb=document.createElement("div");
cb.id="copy-banner"; cb.hidden=true; cb.setAttribute("role","status");
var hdr=document.querySelector("header.top");
if(hdr&&hdr.parentNode){ hdr.parentNode.insertBefore(cb,hdr.nextSibling); }
else{ document.body.insertBefore(cb,document.body.firstChild); }
function two(n){ return ("0"+n).slice(-2); }
function when(t){
  var d=new Date(t*1000), hm=two(d.getHours())+":"+two(d.getMinutes());
  return d.toDateString()===new Date().toDateString()?hm:
    d.toLocaleDateString(undefined,{month:"short",day:"numeric"})+" "+hm;
}
function many(n,w){ return n+" "+w+(n===1?"":"s"); }
function copyBanner(list){
  var rows=[];
  (list||[]).forEach(function(c){
    if(!c.alert){return;}
    var who=(c.slug?c.slug+"'s doc":"The doc")+" on this computer ("+c.doc+")";
    var rowsBefore=rows.length;
    if(c.state==="stopped"){
      rows.push(who+" stopped following main"+
        (c.since?(c.older?" before ":" at ")+when(c.since):
         c.changed?" (it last changed here at "+when(c.changed)+")":"")+". "+
        (c.lacks?"It lacks "+(c.older?"at least ":"")+"the "+many(c.lacks,"change")+
                 " made to it on main since then":
                 "It lacks "+many(c.missing,"line")+" that main has")+
        (c.extra?", and has "+many(c.extra,"line")+" that main does not have":"")+".");
    } else if(c.state==="behind"){
      rows.push(who+" is "+many(c.lacks,"change")+" behind main"+
        (c.since?", since "+when(c.since):"")+". This page shows that copy.");
    } else if(c.state==="ahead"){
      rows.push(who+" has "+many(c.extra,"line")+" that main does not have, and no save is "+
        "waiting to send them. Nothing here is sending them to main.");
    } else if(c.state==="sending"){
      rows.push(who+" lacks the "+many(c.lacks,"change")+" made to it on main"+
        (c.since?" since "+when(c.since):"")+". It is brought up to date once the saves "+
        "made here have reached main.");
    }
    if(rows.length>rowsBefore){
      rows[rows.length-1]={text:rows[rows.length-1],
        name:c.slug||String(c.doc||"doc").replace(/^ORCHESTRATOR-DECISIONS-/,"").replace(/\.md$/,""),
        stopped:c.state==="stopped"};
    }
  });
  /* One short line for all docs, a Details toggle for the per-doc facts, and an X. Closing is
     remembered (localStorage) against the set of docs and their numbers, so a new doc going
     stale, or a doc's numbers changing, shows the banner again. */
  var key=rows.map(function(r){return r.text;}).sort().join("\n");
  var closedKey=null;
  try{ closedKey=window.localStorage.getItem(COPY_CLOSED_KEY); }catch(e){}
  /* cb._closed holds the same key in memory, so when localStorage throws Close still lasts past
     the next poll. */
  cb.hidden=!rows.length||(closedKey!==null&&closedKey===key)||cb._closed===key;
  if(cb._was===key){return;}
  var wasOpen=cb._open===true;
  cb._was=key; cb.textContent="";
  if(!rows.length){return;}
  var names=rows.map(function(r){return r.name+(r.stopped?" (stopped)":"");});
  var anyStopped=rows.some(function(r){return r.stopped;});
  var top=document.createElement("div"); top.className="cb-top";
  var sum=document.createElement("span"); sum.className="cb-sum";
  sum.textContent=(rows.length===1?"1 doc here differs":rows.length+" docs here differ")+
    " from main: "+names.join(", ")+". What you see may be out of date; saves still go to main.";
  var det=document.createElement("button"); det.type="button"; det.className="cb-btn cb-det";
  det.textContent="Details"; det.setAttribute("aria-expanded",wasOpen?"true":"false");
  var x=document.createElement("button"); x.type="button"; x.className="cb-btn cb-x";
  x.setAttribute("aria-label","Close"); x.title="Close"; x.textContent="×";
  top.appendChild(sum); top.appendChild(det); top.appendChild(x);
  var ul=document.createElement("ul"); ul.className="cb-list"; ul.hidden=!wasOpen;
  rows.forEach(function(r){
    var li=document.createElement("li"); li.textContent=r.text; ul.appendChild(li); });
  var note=document.createElement("li"); note.className="cb-note";
  note.textContent="This page shows the copy on this computer"+
    (anyStopped?", so a doc listed as stopped may be out of date, and nothing on this computer "+
    "brings it up to date by itself":"")+". What you save here still goes to main.";
  ul.appendChild(note);
  det.addEventListener("click",function(){
    ul.hidden=!ul.hidden; cb._open=!ul.hidden;
    det.setAttribute("aria-expanded",ul.hidden?"false":"true");
  });
  x.addEventListener("click",function(){
    cb._closed=key;
    try{ window.localStorage.setItem(COPY_CLOSED_KEY,key); }catch(e){}
    cb.hidden=true;
  });
  cb.appendChild(top); cb.appendChild(ul);
}
var COPY_CLOSED_KEY="orchdoc.copyBanner.closed";
function show(s){
  var state="", text="", lines=[];
  
  if(window.noteStatesApply){ try{ window.noteStatesApply(s); }catch(e){
    if(window.console){ console.error(e); } } }
  if(s&&s.ok===true){ copyBanner(s.copies); }
  if(!s||s.ok!==true){
    state="fail";
    text="Not saved to GitHub yet: the reader's server did not answer, retrying";
  } else if(s.enabled===false){
    state="off"; text=s.text||"landing off (--no-land)";
    lines.push("This reader was started with --no-land. Notes, instructions and Do-today "+
               "changes are saved on this computer only; nothing is committed or pushed.");
  } else {
    var f=s.failing||[], u=s.unreadable||[], n=s.pending||0, st=s.stuck||[];
    if(n>0||f.length){ busy=true; }
    else if(busy||poked){ busy=false; poked=false; savedTill=Date.now()+8000; }
    if(f.length||u.length){
      state="fail";
      text="Not saved to GitHub yet: "+clip(f.length?f[0].why:u[0].why,110)+", retrying";
      f.forEach(function(x){
        lines.push(x.what+": "+x.why+" (tried "+times(x.attempts)+
          (x.parked?"; later changes to other notes go ahead of it":"")+
          "; next try in "+x.next_try_in+" s)");
      });
      u.forEach(function(x){ lines.push(x.job+": "+x.why); });
      if(n>f.length+u.length){
        lines.push((n-f.length-u.length)+" more waiting to be saved to GitHub.");
      }
      lines.push("Each of these is saved on this computer. Only GitHub is behind.");
    } else if(n>0){
      state="busy"; text="Saving to GitHub ("+n+")";
      lines.push("Saved on this computer. Being committed and pushed to main, oldest first.");
    } else if(Date.now()<savedTill){
      state="ok"; text="Saved";
      if(s.last){ lines.push("Last saved to GitHub: "+s.last.what+" ("+s.last.detail+")"); }
    }
    if(st.length){
      if(!state||state==="ok"){
        state="fail";
        text="Not on GitHub: "+st.length+" note"+(st.length===1?"":"s")+
             " on this computer only";
      }
      st.forEach(function(x){
        lines.push((x.nid||"?")+" in "+x.doc+" (\""+clip(x.text,80)+"\"): "+x.why);
      });
    }
    
    var rf=(s.done||[]).filter(function(x){ return x.restored&&x.ago<300; });
    if(rf.length){
      if(!state||state==="ok"||state==="busy"){
        state="fail"; text="Not deleted: "+clip(rf[rf.length-1].error,110);
      }
      rf.forEach(function(x){ lines.push((x.nid||x.entry||x.job)+" in "+x.doc+": "+x.error); });
    }
  }
  box.hidden=!state;
  box.className=state?"li-"+state:"";
  head.textContent=text;
  head.disabled=!lines.length;
  if(!lines.length){ more.hidden=true; }
  head.setAttribute("aria-expanded",more.hidden?"false":"true");
  more.textContent="";
  lines.forEach(function(l){
    var d=document.createElement("div"); d.className="li-row"; d.textContent=l;
    more.appendChild(d);
  });
  if(timer){ clearTimeout(timer); }
  /* Fast while a save is on its way, slower while one is failing (its retry is seconds to
     minutes away), slow when there is nothing to report. */
  var ms=(state==="busy"||state==="ok")?1500:(state==="fail"&&(busy||!s||s.ok!==true))?5000:
         document.hidden?60000:15000;
  timer=setTimeout(poll,ms);
}

function poll(){
  if(inflight){ return; }
  inflight=true;
  fetchWithin("/landing",{cache:"no-store"},FETCH_POLL_MS)
    .then(function(s){ inflight=false; show(s); })
    .catch(function(){ inflight=false; show(null); });
}
/* A save just came back: look now, so "Saving to GitHub" shows straight away, and so "Saved"
   shows even when the landing finished before this asked. */
window.landingPoke=function(){ poked=true; poll(); };
document.addEventListener("visibilitychange",function(){ if(!document.hidden){ poll(); } });
poll();
})();
"""

CSS = CSS + LANDING_CSS
JS = FETCH_WITHIN_JS + JS + LANDING_JS

DOC_COUNTS_JS = r"""
(function(){
var railD=document.getElementById("rail-docs"), inflight=false, asked=0;
if(!railD){ return; }
var PW=window.__perf?window.__perf.wrap:function(n,f){return f;};
put=PW("docCounts.put",put); syncDocs=PW("docCounts.syncDocs",syncDocs); refresh=PW("docCounts.refresh",refresh);

var COUNTS_LIMIT_MS=15000;
function setBadge(b,cls,label,title){
  if(!b){ return; }
  b.className="badge"+(cls?" "+cls:"");
  b.textContent=label;
  if(title!==undefined){ b.setAttribute("title",title); }
}

function syncDocs(docs){
  var want=Object.keys(docs), byName={}, cur=(location.hash||"").replace(/^#/,"").split("/")[0];
  var btns=[].slice.call(railD.querySelectorAll(".dbtn[data-doc]")).filter(function(b){
    return b.getAttribute("data-doc").indexOf("__")!==0&&b.getAttribute("data-doc")!=="rule"; });
  if(want.join(" ")===btns.map(function(b){ return b.getAttribute("data-doc"); }).join(" ")){
    return; }
  var head=btns.length?btns[0].previousSibling:null;
  if(!head){ [].forEach.call(railD.querySelectorAll(".railhead"),function(h){
    if(h.textContent==="Documents"){ head=h; } }); }
  btns.forEach(function(b){ var s=b.getAttribute("data-doc");
    if(Object.prototype.hasOwnProperty.call(docs,s)){ byName[s]=b; }
    else if(b.parentNode){ b.parentNode.removeChild(b); } });
  var prev=head;
  want.forEach(function(s){
    var b=byName[s];
    if(!b){
      b=document.createElement("button"); b.type="button"; b.className="dbtn";
      b.setAttribute("data-doc",s); b.setAttribute("aria-current",s===cur?"true":"false");
      var nm=document.createElement("span"); nm.className="nm"; nm.textContent=s;
      var g=document.createElement("span"); g.className="badge";
      b.appendChild(nm); b.appendChild(g);
      railD.insertBefore(b,prev?prev.nextSibling:null);
    }
    prev=b;
  });
}
function put(s){
  var docs=s.docs||{};
  /* An answer that names no document at all is not taken as "every one was removed". */
  if(Object.keys(docs).length){ syncDocs(docs); }
  railD.querySelectorAll(".dbtn[data-doc]").forEach(function(btn){
    var v=docs[btn.getAttribute("data-doc")];
    if(v){ setBadge(btn.querySelector(".badge"),v[0],v[1],v[2]); }
  });
  if(typeof s.plate==="number"){
    setBadge(railD.querySelector('.dbtn[data-doc="__plate__"] .badge'),
             s.plate?"":"zero",String(s.plate));
  }
  if(typeof s.today==="number"){
    setBadge(document.getElementById("today-badge"),s.today?"":"zero",String(s.today));
  }
}
function refresh(){
  if(inflight||document.hidden){ return; }
  inflight=true;
  var me=++asked, ctl=window.AbortController?new AbortController():null;
  var limit=setTimeout(function(){
    if(me===asked){ inflight=false; }
    if(ctl){ ctl.abort(); } },COUNTS_LIMIT_MS);
  fetch("/doc-counts",{cache:"no-store",signal:ctl?ctl.signal:undefined})
    .then(function(r){ return r.ok?r.json():null; })
    .then(function(s){ clearTimeout(limit);
      if(me!==asked){ return; }       /* a newer refresh was sent: its answer is the one shown */
      inflight=false; if(s){ put(s); } })
    .catch(function(){ clearTimeout(limit); if(me===asked){ inflight=false; } });
}
document.addEventListener("visibilitychange",function(){ if(!document.hidden){ refresh(); } });
window.addEventListener("focus",refresh);
setInterval(refresh,60000);
})();
"""

JS = JS + DOC_COUNTS_JS


COPY_JS = r"""
(function(){
document.addEventListener("click",function(ev){
  var b=ev.target.closest&&ev.target.closest("[data-copy]"); if(!b){return;}
  var w=b.closest(".cpw"), c=w?w.querySelector("code"):null; if(!c){return;}
  var t=c.textContent;
  function done(ok){ b.textContent=ok?"copied":"press Ctrl+C";
    setTimeout(function(){b.textContent="copy";},1600); }
  function fallback(){ var ok=false;
    try{ var r=document.createRange(); r.selectNodeContents(c); var s=window.getSelection();
      s.removeAllRanges(); s.addRange(r); ok=document.execCommand("copy"); }catch(e){ ok=false; }
    done(ok); }
  try{ if(navigator.clipboard&&navigator.clipboard.writeText){
      navigator.clipboard.writeText(t).then(function(){done(true);},fallback); }
    else{ fallback(); } }catch(e){ fallback(); }
});
})();
"""


SCRIPTS_JS = r"""
(function(){
var pane=document.getElementById("pane"), railE=document.getElementById("rail-entries");
var SV={cur:null, ed:null, seq:0, cmp:null};
var LS="claude-orchdoc-reader-script-unsaved:";
function esc(t){ var d=document.createElement("div"); d.textContent=t==null?"":String(t);
  return d.innerHTML; }

function call(u,opt,ok,bad){
  var o=Object.assign({},opt||{}), ms=o.limit||(o.method==="POST"?FETCH_WRITE_MS:FETCH_LOAD_MS);
  delete o.limit;
  fetchWithin(u,o,ms,function(r){
      return r.json().then(function(j){return {s:r.status,j:j};},
                           function(){return {s:r.status,j:null};}); })
    .then(function(x){ if(x.j&&x.j.ok){ok(x.j);}
      else{bad((x.j&&x.j.error)||("the server refused it ("+x.s+")"),x.s);} })
    .catch(function(e){bad("could not reach the reader's server: "+e,0);});
}

function tokenFromHtml(h){
  var m=/var NOTE_TOKEN=("(?:[^"\\]|\\.)*");/.exec(h||"");
  if(!m){ return ""; }
  try{ var t=JSON.parse(m[1]); return typeof t==="string"?t:""; }catch(e){ return ""; }
}
function freshToken(ok,bad,stale){
  
  if(typeof window!=="undefined"&&window.__refreshToken){ window.__refreshToken(stale,ok,bad); return; }
  fetchWithin("/",{cache:"no-store"},FETCH_LOAD_MS,function(r){ return r.text(); })
    .then(function(h){ var t=tokenFromHtml(h); if(t){ ok(t); }else{ bad(); } })
    .catch(function(){ bad(); });
}
function postOnce(u,body,ok,bad){
  call(u,{method:"POST",headers:{"Content-Type":"application/json"},
          body:JSON.stringify(body)},ok,bad);
}
function post(u,body,ok,bad){
  postOnce(u,body,ok,function(why,s){
    if(s===403&&/bad or missing token/.test(why||"")&&body&&typeof body.token==="string"){
      freshToken(function(t){
        NOTE_TOKEN=t;
        postOnce(u,Object.assign({},body,{token:t}),ok,bad);
      },function(){ bad(why,s); },body.token);
    }else{ bad(why,s); }
  });
}
function lsGet(k){ try{var v=window.localStorage.getItem(LS+k); return v?JSON.parse(v):null;}
  catch(e){return null;} }
function lsSet(k,v){ try{window.localStorage.setItem(LS+k,JSON.stringify(v));}catch(e){} }
function lsDel(k){ try{window.localStorage.removeItem(LS+k);}catch(e){} }

function noteDirty(){ var t=document.querySelector("[data-script-note-text]"); return !!(t&&t.value.trim()); }
function dirty(){ return !!(SV.ed&&SV.ed.ta.value!==SV.ed.saved)||cvDirty()||noteDirty(); }
window.scriptDirty=dirty;
window.scriptHash=function(){ return SV.cmp?"#scripts/"+SV.cmp+"/compare":
  SV.cur?"#scripts/"+SV.cur.id:"#scripts"; };
window.scriptClosed=function(){ SV.ed=null; SV.cur=null; SV.cmp=null;
  document.body.classList.remove("wide"); };
window.addEventListener("beforeunload",function(e){
  if(dirty()){ e.preventDefault(); e.returnValue=""; return ""; } });

var TKEY="claude-orchdoc-reader-scripts-open", tMem=null;
function tRead(){ try{ var v=window.localStorage.getItem(TKEY); if(v===null){return null;}
  var a=JSON.parse(v); return Array.isArray(a)?a:null; }catch(e){ return null; } }
function tWrite(a){ try{ window.localStorage.setItem(TKEY,JSON.stringify(a)); }catch(e){} }
function tSetOpen(d,on){ d.classList.toggle("open",!!on);
  var b=d.firstElementChild; if(b){ b.setAttribute("aria-expanded",on?"true":"false"); } }
function tSave(){ var a=[]; railE.querySelectorAll(".tdir.open").forEach(function(d){
  a.push(d.getAttribute("data-tpath")); }); tMem=a; tWrite(a); }
function tInit(){
  var tr=railE.querySelector(".stree:not([data-init])"); if(!tr){return;}
  tr.setAttribute("data-init","1");
  var saved=tRead(); if(saved===null){ saved=tMem; }
  tr.querySelectorAll(".tdir").forEach(function(d){
    tSetOpen(d, saved===null ? d.getAttribute("data-tdepth")==="0"
                             : saved.indexOf(d.getAttribute("data-tpath"))>=0); });
  var c=tr.querySelector(".ebtn.cur"); if(c){ tReveal(c); }
}
function tReveal(b){ var d=b.closest(".tdir"); while(d){ tSetOpen(d,true);
  d=d.parentNode.closest?d.parentNode.closest(".tdir"):null; } }
railE.addEventListener("click",function(e){
  var t=e.target.closest?e.target.closest("[data-tog]"):null; if(!t){return;}
  var d=t.parentNode; tSetOpen(d,!d.classList.contains("open")); tSave(); });
try{ new MutationObserver(tInit).observe(railE,{childList:true}); }catch(e){}
tInit();

function frCount(){
  railE.querySelectorAll(".tdir[data-fr]").forEach(function(d){
    var all=d.querySelectorAll(".frchk:not([disabled])").length,
        on=d.querySelectorAll('.frchk[aria-checked="true"]').length,
        n=d.firstElementChild&&d.firstElementChild.querySelector(".tname");
    var tot=d.querySelectorAll(".frchk").length;
    if(n){ n.textContent=d.getAttribute("data-frbase")+" ("+on+" of "+tot+" reviewed)"; }
  });
}
function frPaint(b,on){
  b.setAttribute("aria-checked",on?"true":"false");
  b.querySelector(".frtick").innerHTML=on?"&#10003;":"";
  b.title=on?"Reviewed - click to mark not reviewed":"Not reviewed - click to mark reviewed";
  var row=b.closest(".frrow"); if(row){ row.classList.toggle("frdone",on); }
}
function frToggle(b){
  if(b.disabled||!NOTE_TOKEN){ return; }
  var on=b.getAttribute("aria-checked")!=="true", v=b.getAttribute("data-fr-ver");
  frPaint(b,on); frCount(); b.disabled=true;
  post("/full-rewrite/review",{token:NOTE_TOKEN,key:b.getAttribute("data-fr-key"),reviewed:on,
    ver:v===""||v===null?null:parseInt(v,10)},function(){
    b.disabled=false;
    var nw=b.closest(".frrow")&&b.closest(".frrow").querySelector(".frnewer");
    if(nw&&on){ nw.parentNode.removeChild(nw); }
    if(window.readerForget){ window.readerForget("__scripts__"); }
  },function(why){
    b.disabled=false; frPaint(b,!on); frCount(); b.title="Not saved: "+why;
  });
}
function markNav(id){
  railE.querySelectorAll(".ebtn.cur").forEach(function(b){b.classList.remove("cur");});
  
  var all=railE.querySelectorAll('[data-script="'+CSS.escape(id)+'"]'), real=null, first=null;
  Array.prototype.forEach.call(all,function(b){
    
    if(!b.classList.contains("ebtn")&&b.closest){ b=b.closest(".ebtn")||b; }
    b.classList.add("cur"); if(!first){ first=b; }
    if(!real&&!b.hasAttribute("data-nd")){ real=b; } });
  if(real||first){ tReveal(real||first); }
}
function openScript(id){
  if(dirty()&&!window.confirm("You have unsaved edits in this script. Leave them? (A copy "+
      "stays in this browser and is offered back the next time you open that editor.)")){
    return; }
  SV.ed=null; SV.cmp=null; document.body.classList.remove("wide");
  var my=++SV.seq;
  pane.innerHTML='<div class="empty">loading...</div>';
  call("/script/"+encodeURIComponent(id),null,function(j){
    if(my!==SV.seq){return;}
    SV.cur=j; paintRead(j); markNav(j.id);
    history.replaceState(null,"","#scripts/"+j.id);
    if(window.readerSetCol){ window.readerSetCol("read"); }
  },function(why){
    if(my!==SV.seq){return;}
    pane.innerHTML='<div class="note"><b>Could not open that script.</b> '+esc(why)+'</div>';
  });
}
window.openScript=openScript;

function openScriptPath(segs,again){
  var parts=[], bad=!segs||!segs.length;
  (segs||[]).forEach(function(s){ var d;
    try{ d=decodeURIComponent(s); }catch(e){ bad=true; return; }
    if(!d||d==="."||d===".."||/[\\/]/.test(d)){ bad=true; }
    parts.push(d); });
  if(bad){ pane.innerHTML='<div class="note"><b>Could not open that script.</b> That link '+
      "does not name a file inside the document library.</div>"; return; }
  var rel=parts.join("/"), hit=null, fold=null;
  railE.querySelectorAll("[data-srel]").forEach(function(el){
    var r=el.getAttribute("data-srel");
    if(!hit&&r===rel){ hit=el; }
    if(!fold&&r&&r.toLowerCase()===rel.toLowerCase()){ fold=el; } });
  hit=hit||fold||renamedRow(parts);
  
  if(!hit&&!again){
    if(window.readerForget){ window.readerForget("__scripts__"); }
    fetch("/doc/__scripts__").then(function(r){ return r.json(); }).then(function(d){
      var on=document.querySelector('.dbtn[data-doc="__scripts__"][aria-current="true"]');
      if(on&&d&&d.nav){ railE.innerHTML=d.nav; }
      openScriptPath(segs,true);
    }).catch(function(){ openScriptPath(segs,true); });
    return; }
  if(!hit){ pane.innerHTML='<div class="note"><b>Could not open that script.</b> No file at <code>'+
      esc(rel)+"</code> is in the document library right now - it may have been renamed or "+
      "moved. Reload, or find it in the list.</div>"; return; }
  openScript(hit.getAttribute("data-script"));
}
window.openScriptPath=openScriptPath;

function renamedRow(parts){
  var dir=parts.slice(0,-1).join("/"), nm=parts[parts.length-1], seen={}, hits=[];
  railE.querySelectorAll("[data-srel][data-snk]").forEach(function(el){
    var r=el.getAttribute("data-srel"), k=el.getAttribute("data-snk"),
        rest=el.getAttribute("data-srest"), i=r.lastIndexOf("/");
    if(seen[r]||(i<0?"":r.slice(0,i))!==dir||!k||!rest){ return; }
    if(nm.length<k.length+rest.length||nm.slice(0,k.length)!==k||
       nm.slice(nm.length-rest.length)!==rest){ return; }
    var mid=nm.slice(k.length,nm.length-rest.length);
    if(mid===""||/^ [^ \/]+$/.test(mid)){ seen[r]=1; hits.push(el); } });
  return hits.length===1?hits[0]:null;
}

function saveSays(j){
  var e=j.edit;
  
  var kept="This draft is never changed.";
  if(e.mode==="update-self"){ return "Saving updates this rewrite. What it says now is kept "+
    "first, as a snapshot in .edit-history."; }
  if(e.mode==="update-rewrite"){ return kept+" Saving updates your "+
    "rewrite of it, "+e.target_name+", and keeps what that says now as a snapshot first."; }
  return kept+" Saving creates your rewrite of it: "+e.target_name+".";
}

function notesInner(notes){
  return (notes||[]).map(function(n){
    return '<div class="sv-note" data-script-note-row>'+esc(n.text)+'<span class="sv-nwhen">'+
      esc(String(n.at||"").replace("T"," ").slice(0,16))+'</span></div>';
  }).join("");
}
function notesHtml(j){
  var n=j.notes||[];
  return '<details class="sv-notes" data-script-notes'+(n.length?' open':'')+'><summary>Notes on this script (<span data-nnote-count>'+
    n.length+'</span>)</summary><div data-nnote-list>'+notesInner(n)+'</div>'+
    (NOTE_TOKEN?'<textarea data-script-note-text aria-label="Note on this script" placeholder="Your note"></textarea>'+
     '<div class="note-acts"><button type="button" class="nbtn primary" data-script-note-save>Save note</button>'+
     '<span class="sv-hint" data-script-note-say role="status"></span></div>':'')+'</details>';
}
function noteSave(){
  var j=SV.cur, box=document.querySelector("[data-script-notes]"); if(!j||!box||!NOTE_TOKEN){return;}
  var ta=box.querySelector("[data-script-note-text]"), say=box.querySelector("[data-script-note-say]"),
      btn=box.querySelector("[data-script-note-save]"), txt=ta.value;
  if(!txt.trim()){ say.textContent="Write something first."; return; }
  var id=j.id; btn.disabled=true; say.textContent="Saving...";
  post("/script/note",{token:NOTE_TOKEN,id:id,text:txt},function(r){
    btn.disabled=false;
    if(!SV.cur||SV.cur.id!==id){return;}
    SV.cur.notes=r.notes||[];
    box.querySelector("[data-nnote-list]").innerHTML=notesInner(SV.cur.notes);
    box.querySelector("[data-nnote-count]").textContent=String(SV.cur.notes.length);
    if(ta.value===txt){ ta.value=""; }
    say.textContent="Saved.";
  },function(why){ btn.disabled=false; say.textContent="Not saved: "+why+" Your text is still here."; });
}
function paintRead(j){
  var e=j.edit, h='<div class="sv">';
  h+='<div class="sv-crumb">'+esc(j.folder)+'</div>';
  
  h+='<h2 class="sv-title">'+esc(j.name.replace(/\.md$/i,""))+(j.kind_label?' <span class="kb k-'+
     j.kind+'">'+esc(j.kind_label)+'</span>':'')+'</h2>';
  h+='<div class="sv-rel"><span class="cpw"><code>'+esc(j.rel)+'</code><button type="button" '+
     'class="cpbtn" data-copy title="Copy this path">copy</button></span></div>';
  /* Provenance line: built AND escaped on the server (render_prov_line), inserted as is. */
  h+=j.prov_html||"";
  if(j.same_text){
    
    var stf=j.same_text.file||j.same_text.name;
    h+='<p class="sv-pair"><span class="sbadge sb-same" title="'+
       esc("Same text as "+stf).replace(/"/g,"&quot;")+
       '">same text as '+esc((/\bv\d+\b/i.exec(j.same_text.label)||[j.same_text.label])[0])+
       '</span> '+esc(stf)+'</p>'; }
  if(j.pair){
    h+='<p class="sv-pair">'+(j.kind==="rewrite"?"The agent draft this rewrites: ":
       "Your rewrite of this draft: ")+'<button type="button" class="slink" data-script="'+
       esc(j.pair.id)+'">'+esc(j.pair.name)+'</button> &middot; <button type="button" '+
       'class="slink" data-script-compare="1">show what changed between them</button>'+
       ' &middot; <button type="button" class="slink" data-script-cmp="'+esc(j.id)+'">'+
       'Compare, and say why you changed it</button></p>';
  }
  if(j.variants&&j.variants.length){
    h+='<p class="sv-pair">Also rewritten as: '+j.variants.map(esc).join(", ")+'</p>'; }
  h+='<div class="note-acts sv-acts">';
  if(!NOTE_TOKEN){
    h+='<span class="sv-hint">This page was rendered read-only, so it cannot save.</span>'; }
  else {
    if(e.editable){
      h+='<button type="button" class="nbtn primary" data-script-edit>Edit</button>'; }
    
    if(j.approve&&j.approve.show){
      
      var pr0=j.production||{}, apb='<button type="button" class="nbtn" data-script-approve>Approve as __L_FINAL_HTML__</button>',
          pmb=pr0.show_approve_mark?'<button type="button" class="nbtn'+(pr0.approve_mark_default?' primary':'')+
            '" data-script-prod="approve-mark">Approve + Production</button>':'';
      h+=(pr0.approve_mark_default?pmb+apb:apb+pmb)+
         '<button type="button" class="nbtn" data-script-review>Approve &amp; Review</button>'; }
    
    if(j.production&&j.production.show_mark){
      h+='<button type="button" class="nbtn'+(j.production.stale?' primary':'')+
         '" data-script-prod="mark">Approve for Production</button>'; }
    if(j.production&&j.production.show_unmark){
      h+='<button type="button" class="nbtn" data-script-prod="unmark">Remove from Production approval</button>'; }
    h+='<span class="sv-hint">'+esc(e.editable?saveSays(j):e.why)+'</span>';
    
    if(j.approve&&!j.approve.show&&j.approve.why){
      h+='<span class="sv-hint" data-approve-why>Approve: '+esc(j.approve.why)+'</span>'; } }
  if(j.approve&&j.approve.approved){
    h+='<span class="kb k-approved" data-approved-badge>Approved</span>'; }
  
  if(j.approve&&j.approve.final){
    h+='<span class="kb k-final" data-final-badge>__L_FINAL_HTML__</span>'; }
  if(j.production&&j.production.status){
    h+='<span class="kb k-prod" data-prod-status data-prod-state="'+esc(j.production.state||"")+'">'+
       esc(j.production.status)+'</span>'; }
  h+='</div>'+notesHtml(j)+((NOTE_TOKEN&&j.approve&&j.approve.show)?
     '<div class="sv-rvnote" data-review-note role="status" aria-live="polite"></div>':'')+
     '<div class="sv-compare"></div><div class="md sv-body">'+j.html+'</div></div>';
  pane.innerHTML=h; pane.scrollTop=0;
}

var AP=null;
function apClose(){
  if(!AP){return;}
  var id=AP.reopen; document.removeEventListener("keydown",apKey,true);
  if(AP.el.parentNode){ AP.el.parentNode.removeChild(AP.el); }
  AP=null;
  if(id){ SV.ed=null; openScript(id); }
}
function apKey(ev){ if(ev.key==="Escape"&&AP&&!AP.busy){ ev.preventDefault(); apClose(); } }
function apPaint(title,body,btns){
  AP.box.innerHTML='<h3 id="ap-title">'+esc(title)+'</h3><div class="ap-body">'+body+
    '</div><div class="ap-btns">'+btns+'</div>';
  var f=AP.box.querySelector("[data-ap-cancel],[data-ap-close]");
  if(f){ f.focus(); }
}
function apName(r){ return esc(r.name.replace(/\.md$/i,""))+
  (r.version?" (version "+esc(r.version)+")":""); }
function apOpen(){
  var j=SV.cur; if(!j||!j.approve||!j.approve.show||!NOTE_TOKEN||AP){return;}
  var ov=document.createElement("div"); ov.className="ap-ov"; ov.setAttribute("data-ap-ov","1");
  ov.innerHTML='<div class="ap-box" role="dialog" aria-modal="true" aria-labelledby="ap-title"></div>';
  document.body.appendChild(ov);
  AP={el:ov,box:ov.firstChild,busy:false,id:j.id,reopen:null};
  document.addEventListener("keydown",apKey,true);
  apPaint("Approve this script?",'<p class="ap-wait">Checking what approving would do…</p>',
          '<button type="button" class="nbtn" data-ap-cancel>Cancel</button>');
  post("/script/approve-plan",{token:NOTE_TOKEN,id:j.id},function(r){
    if(!AP||AP.id!==j.id){return;}
    var nm=apName(r);
    if(r.refused){
      apPaint("This script cannot be approved",'<p><b>'+nm+'</b></p><p class="ap-no" '+
        'data-ap-reason>'+esc(r.reason||"The approve command refused it.")+'</p>',
        '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); return; }
    var b='<p>You are approving <b>'+nm+'</b>.</p>';
    if(r.file){ b+='<p>File: <code data-ap-file>'+esc(r.file)+'</code></p>'; }
    b+=(r.folder_before&&r.folder_before!==r.folder_after)?
       '<p>It moves from <code>'+esc(r.folder_before)+'</code> to __L_FINAL_HTML__.</p>':
       '<p>It is already in <code>'+esc(r.folder_after||r.folder_before)+
       '</code>; its approval is recorded.</p>';
    if(r.app_change==="added"){ b+='<p>It goes into the published version at the next release.</p>'; }
    else if(r.app_change==="text-changed"){
      b+='<p>This text replaces the published version at the next release.</p>'; }
    /* Cancel has focus, so a stray Enter never approves. */
    apPaint("Approve this script?",b,'<button type="button" class="nbtn primary" '+
      'data-ap-confirm>Approve</button><button type="button" class="nbtn" data-ap-cancel>'+
      'Cancel</button>');
  },function(why){
    if(!AP){return;}
    apPaint("Approving is not possible",'<p class="ap-no" data-ap-reason>'+esc(why)+'</p>',
      '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); });
}

function rvRequest(){
  var j=SV.cur; if(!j||!j.approve||!j.approve.show||!NOTE_TOKEN){return;}
  var id=j.id, btn=document.querySelector("[data-script-review]");
  function say(t,bad){
    if(!SV.cur||SV.cur.id!==id){return;}
    var n=document.querySelector("[data-review-note]");
    if(n){ n.textContent=t; n.className="sv-rvnote"+(bad?" ap-no":""); }
    if(btn){ btn.disabled=false; } }
  if(btn){ btn.disabled=true; }
  post("/script-review-request/"+encodeURIComponent(id),{token:NOTE_TOKEN},function(r){
    say(r.message||"Sent for a review.",false);
  },function(why){ say("Not sent: "+why,true); });
}

var PD_TEXT={
  "mark":{title:"Approve this script for Production?",go:"Approve for Production",
    say:"It will be sent to the production app on its own once the checks pass. The mark covers this exact text: a later version needs its own."},
  "approve-mark":{title:"Approve and send to Production?",go:"Approve + Production",
    say:"It is approved, then marked Approved for Production, in one step. If the mark is refused, the approval stays."},
  "unmark":{title:"Remove Production approval?",go:"Remove approval",
    say:"No further sends. The text already on production is not changed or hidden."}};
function pdShell(){
  var ov=document.createElement("div"); ov.className="ap-ov"; ov.setAttribute("data-ap-ov","1");
  ov.innerHTML='<div class="ap-box" role="dialog" aria-modal="true" aria-labelledby="ap-title"></div>';
  document.body.appendChild(ov);
  AP={el:ov,box:ov.firstChild,busy:false,id:null,reopen:null,pd:null};
  document.addEventListener("keydown",apKey,true);
}
function pdOpen(action){
  var j=SV.cur; if(!j||!j.production||!NOTE_TOKEN||AP||!PD_TEXT[action]){return;}
  var T=PD_TEXT[action]; pdShell(); AP.id=j.id; AP.pd=action;
  apPaint(T.title,'<p class="ap-wait">Checking what this would do…</p>',
          '<button type="button" class="nbtn" data-ap-cancel>Cancel</button>');
  post("/script/production-plan",{token:NOTE_TOKEN,id:j.id,action:action},function(r){
    if(!AP||AP.id!==j.id){return;}
    var nm=apName(r);
    if(r.refused){
      apPaint("This cannot be done",'<p><b>'+nm+'</b></p><p class="ap-no" data-ap-reason>'+
        esc(r.reason||"The command refused it.")+'</p>',
        '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); return; }
    var b='<p><b>'+nm+'</b></p>';
    if(r.file){ b+='<p>File: <code data-ap-file>'+esc(r.file)+'</code></p>'; }
    b+='<p>'+esc(T.say)+'</p>';
    apPaint(T.title,b,'<button type="button" class="nbtn primary" data-ap-confirm>'+esc(T.go)+
      '</button><button type="button" class="nbtn" data-ap-cancel>Cancel</button>');
  },function(why){
    if(!AP){return;}
    apPaint("Not possible",'<p class="ap-no" data-ap-reason>'+esc(why)+'</p>',
      '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); });
}
function pdDone(my,r,title){
  my.busy=false; if(AP!==my){return;}
  my.reopen=r.new_id||my.id||null; refreshNav();
  var b='<p><b>'+esc((r.name||"").replace(/\.md$/i,""))+'</b></p>';
  if(r.production_error){ b+='<p class="ap-no" data-ap-reason>'+(r.approved?'Approved, but NOT marked for Production - ':'NOT marked - ')+
    esc(r.production_error)+'</p>'; }
  else if(r.reason){ b+='<p>'+esc(r.reason)+'</p>'; }
  if(r.results){ var bad=r.results.filter(function(x){return !x.ok;});
    b+='<p>'+esc(String(r.marked))+' marked, '+esc(String(r.refused))+' refused.</p>';
    if(bad.length){ b+='<ul data-pd-refused>'+bad.map(function(x){ return '<li>'+esc(x.name)+': '+esc(x.reason)+'</li>'; }).join("")+'</ul>'; } }
  b+=(r.changed?'<p class="se-land" data-ap-land>'+landText(r.landing)+'</p>':'<p>Nothing needed to change on disk.</p>');
  apPaint(title,b,'<button type="button" class="nbtn primary" data-ap-close>Close</button>');
  if(r.landing&&r.landing.id){ apPoll(r.landing.id,my); }
}
function pdConfirm(){
  var my=AP; my.busy=true;
  apPaint("Working…",'<p class="ap-wait">Running it, then saving to git…</p>',"");
  function bad(why){ my.busy=false; if(AP!==my){return;}
    apPaint("NOT done",'<p class="ap-no" data-ap-reason>'+esc(why)+'</p><p>Nothing was written.</p>',
      '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); }
  if(my.pdBulk){
    post("/script/production-bulk",{token:NOTE_TOKEN,ids:my.ids},function(r){ pdDone(my,r,"Production approval recorded"); },bad);
    return; }
  post("/script/production",{token:NOTE_TOKEN,id:my.id,action:my.pd},function(r){
    pdDone(my,r,my.pd==="unmark"?"Production approval removed":"Approved for Production"); },bad);
}
function pdBulkOpen(){
  if(!NOTE_TOKEN||AP){return;}
  pdShell(); AP.pdBulk=true;
  apPaint("Mark every final script for Production?",'<p class="ap-wait">Listing the scripts…</p>',
          '<button type="button" class="nbtn" data-ap-cancel>Cancel</button>');
  post("/script/production-bulk-plan",{token:NOTE_TOKEN},function(r){
    if(!AP||!AP.pdBulk){return;}
    AP.ids=r.scripts.map(function(x){return x.id;});
    if(!r.count){
      apPaint("Nothing to mark",'<p data-pd-none>Every final script is already Approved for Production.</p>',
        '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); return; }
    var b='<p><b data-pd-count>'+esc(String(r.count))+'</b> final script(s) have no Production approval that covers their text'+
      (r.more?' (this click marks the first '+esc(String(r.scripts.length))+'; click again for the rest)':'')+
      '. Each will go to the production app on its own once the checks pass.</p><ul data-pd-list>'+
      r.scripts.map(function(x){ return '<li>'+esc(x.name)+'</li>'; }).join("")+'</ul>';
    apPaint("Mark every final script for Production?",b,'<button type="button" class="nbtn primary" data-ap-confirm>'+
      'Approve '+esc(String(r.scripts.length))+' for Production</button><button type="button" class="nbtn" data-ap-cancel>Cancel</button>');
  },function(why){
    if(!AP){return;}
    apPaint("Not possible",'<p class="ap-no" data-ap-reason>'+esc(why)+'</p>',
      '<button type="button" class="nbtn primary" data-ap-close>Close</button>'); });
}
function apConfirm(){
  if(!AP||AP.busy){return;}
  if(AP.pd||AP.pdBulk){ pdConfirm(); return; }
  var my=AP; my.busy=true;
  apPaint("Approving…",'<p class="ap-wait">Approving, then saving to git…</p>',"");
  post("/script/approve",{token:NOTE_TOKEN,id:my.id},function(r){
    my.busy=false; if(AP!==my){return;}
    my.reopen=r.new_id||null;
    refreshNav();
    apPaint("Approved",'<p><span class="se-yes">Approved</span> - <b>'+
      esc(r.name.replace(/\.md$/i,""))+'</b> is now in <code>'+esc(r.folder_after||__L_FINAL_JS__)+
      '</code>.</p>'+
      (r.changed?'<p class="se-land" data-ap-land>'+landText(r.landing)+'</p>':
       '<p>Nothing needed to change on disk.</p>')+
      (r.changed?'<p class="se-land" data-ap-runner></p>':''),
      '<button type="button" class="nbtn primary" data-ap-close>Close</button>');
    if(r.landing&&r.landing.id){ apPoll(r.landing.id,my); }
  },function(why){
    my.busy=false; if(AP!==my){return;}
    apPaint("NOT approved",'<p class="ap-no" data-ap-reason>NOT approved - '+esc(why)+
      '</p><p>Nothing was written.</p>','<button type="button" class="nbtn primary" '+
      'data-ap-close>Close</button>'); });
}

function runnerPoll(jid,my,L){ return; }
function apPoll(jid,my){
  var n=0;
  (function tick(){
    call("/script-landing/"+encodeURIComponent(jid),{limit:FETCH_POLL_MS},function(L){
      var el=AP===my?my.box.querySelector("[data-ap-land]"):null;
      if(el){ el.innerHTML=landText(L); }
      if(L.state==="queued"||L.state==="running"){ if(++n<400){ setTimeout(tick,1500); } }
      else { refreshNav(); if(L.state==="landed"){ runnerPoll(jid,my,L); } }
    },function(why){ var el=AP===my?my.box.querySelector("[data-ap-land]"):null;
      if(el){ el.innerHTML='<span class="se-no">Landing status unavailable</span> - '+esc(why)+
        '. The approval is on disk.'; } });
  })();
}
function compare(){
  var j=SV.cur; if(!j||!j.pair){return;}
  var box=pane.querySelector(".sv-compare"); if(!box){return;}
  var a=j.kind==="draft"?j.id:j.pair.id, b=j.kind==="draft"?j.pair.id:j.id;
  box.innerHTML='<div class="empty">comparing...</div>';
  call("/script-diff/"+encodeURIComponent(a)+"/"+encodeURIComponent(b),null,function(r){
    box.innerHTML='<div class="sv-cmp-h"><b>What changed</b> from '+esc(r.from)+' to '+
      esc(r.to)+': <span class="se-plus">+'+r.added+'</span> <span class="se-minus">−'+
      r.removed+'</span> lines <button type="button" class="nbtn" data-script-uncompare>'+
      'Hide</button></div>'+r.html;
  },function(why){ box.innerHTML='<div class="note-err"></div>';
    box.firstChild.textContent=why; });
}

/* ---- the editor ---- */
function status(kind,msg){
  var s=pane.querySelector(".se-status"); if(!s){return;}
  if(kind==="html"){ s.innerHTML=msg; return; }
  s.innerHTML='<div class="'+(kind==="err"?"note-err":"note-ok")+'"></div>';
  s.firstChild.textContent=msg;
}
function openEditor(){
  var j=SV.cur; if(!j||!j.edit.editable||!NOTE_TOKEN){return;}
  var e=j.edit;
  var start=(e.target_exists&&e.target_text!=null)?e.target_text:j.text;
  var bases=[{label:"the file you opened - "+j.name,text:j.text}];
  if(j.kind==="draft"&&e.target_exists){
    bases.push({label:"your rewrite as it was when you opened this - "+e.target_name,
                text:e.target_text}); }
  if(j.kind==="rewrite"&&j.pair_text!=null){
    bases.push({label:"the agent draft it rewrites - "+j.pair.name,text:j.pair_text}); }
  var key=j.id+":"+(e.target_sha||"new");
  var dest=e.target_exists?(e.mode==="update-self"?
      "this file; what it says now is kept as a snapshot first":
      "your existing rewrite; what it says now is kept as a snapshot first"):
      "a new file; the draft is never changed";
  var h='<div class="se">';
  h+='<div class="se-bar"><div class="se-what"><b>Editing</b> '+esc(j.name)+
     '<br><span class="se-dest">Saves to <code>'+esc(e.target_name)+'</code> - '+esc(dest)+
     '</span>'+(j.prov_html||"")+'</div><div class="se-btns"><span class="se-count" '+
     'title="Lines added and '+
     'removed against the version chosen under Changes"></span>'+
     '<button type="button" class="nbtn primary" data-se-save>Save</button>'+
     '<button type="button" class="nbtn se-lockbtn" data-se-lock aria-pressed="true" '+
     'title="Scroll the source and the preview together, and keep the preview on the line '+
     'you are editing">Lock scroll</button>'+
     '<button type="button" class="nbtn" data-se-wide aria-pressed="false">Wide</button>'+
     '<button type="button" class="nbtn" data-se-close>Close editor</button></div></div>';
  if(j.kind==="draft"&&e.target_exists){
    h+='<div class="se-banner">You already have a rewrite of this draft, so the editor starts '+
       'from <b>your rewrite</b> ('+esc(e.target_name)+') and you carry on with it. '+
       '<button type="button" class="nbtn" data-se-fromdraft>Start from the draft instead'+
       '</button></div>'; }
  h+='<div class="se-restore"></div><div class="se-status" aria-live="polite"></div>';
  h+='<div class="se-grid"><div class="se-left"><div class="se-edw"><div class="se-hl" '+
     'aria-hidden="true"></div><textarea class="se-src" spellcheck="true" '+
     'aria-label="Markdown source"></textarea></div><div class="note-hint">The markdown source, '+
     'markers included. <b>Ctrl+S</b> saves.</div></div>';
  h+='<div class="se-right"><div class="se-tabs">'+
     '<button type="button" class="tbtn" data-se-tab="prev" aria-pressed="true">Preview'+
     '</button><button type="button" class="tbtn" data-se-tab="diff" aria-pressed="false">'+
     'Changes <span class="se-count2"></span></button>';
  if(bases.length>1){
    h+='<label class="se-basel">against <select class="se-base">'+bases.map(function(b,i){
      return '<option value="'+i+'">'+esc(b.label)+'</option>';}).join("")+'</select></label>'; }
  else { h+='<span class="se-basel">against '+esc(bases[0].label)+'</span>'; }
  h+='</div><div class="se-prev md"></div><div class="se-diff hid"></div></div></div></div>';
  pane.innerHTML=h; pane.scrollTop=0;
  var ta=pane.querySelector(".se-src");
  ta.value=start;
  var ed=SV.ed={ta:ta,saved:start,expect:e.target_exists?e.target_sha:"",bases:bases,base:0,
         key:key,t:null,busy:false,rseq:0,
         hl:pane.querySelector(".se-hl"),pv:pane.querySelector(".se-prev"),
         df:pane.querySelector(".se-diff"),lock:lockPref(),driver:ta,pend:{},raf:0,
         tops:null,anc:null,ro:null};
  pane.querySelector("[data-se-lock]").setAttribute("aria-pressed",ed.lock?"true":"false");
  var old=lsGet(key);
  if(old&&old.text&&old.text!==start){
    pane.querySelector(".se-restore").innerHTML='<div class="se-banner">This browser kept '+
      'unsaved text from '+esc(old.when||"an earlier visit")+'. <button type="button" '+
      'class="nbtn primary" data-se-restore>Put it back in the editor</button> '+
      '<button type="button" class="nbtn" data-se-discard>Discard it</button></div>'; }
  wire(ed);
  refresh(); toTop(ed);
}

function toTop(ed){
  var ta=ed.ta;
  ta.setSelectionRange(0,0);
  try{ ta.focus({preventScroll:true}); }catch(x){ ta.focus(); }
  ta.setSelectionRange(0,0);
  ta.scrollTop=0; ta.scrollLeft=0;
  setScroll(ed.pv,0); setScroll(ed.df,0);
  pane.scrollTop=0; ed.driver=ta;
  paintNow(ed);
}

var DD_RE=/\[\[((?:(?!\[\[|\]\])[\s\S])*)\]\]/g;
/* {{{ Notes }}}: the same pairing as the server's _pn_paint - an open takes the first close
   after it, across lines and blank lines. */
var PN_RE=/\{\{\{[\s\S]*?\}\}\}/g;
function escT(s){ return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); }
function hlHtml(t){
  var segs=[], last=0, m;
  DD_RE.lastIndex=0;
  while((m=DD_RE.exec(t))){
    if(m.index>last){ segs.push(["",t.slice(last,m.index)]); }
    segs.push(["dd-mk","[["]);
    m[1].split("|").forEach(function(p,k){
      if(k){ segs.push(["dd-mk","|"]); }
      if(p){ segs.push(["dd-op",p]); } });
    segs.push(["dd-mk","]]"]);
    last=DD_RE.lastIndex;
  }
  if(last<t.length){ segs.push(["",t.slice(last)]); }
  /* Each note's range, brackets included, is cut out of the segments above and given the
     "pn" class on top of the one it had, so a dropdown inside a note keeps both. The
     segments' text joins back to `t` exactly, so offsets into `t` are offsets into them. */
  var rs=[];
  PN_RE.lastIndex=0;
  while((m=PN_RE.exec(t))){ rs.push([m.index,PN_RE.lastIndex]); }
  if(rs.length){
    var cut=[], pos=0, r=0;
    segs.forEach(function(s){
      var a=pos, txt=s[1];
      pos+=txt.length;
      while(txt){
        while(r<rs.length&&rs[r][1]<=a){ r++; }
        var inN=r<rs.length&&rs[r][0]<=a;
        var w=r<rs.length?(inN?rs[r][1]:rs[r][0])-a:txt.length;
        if(w<=0||w>txt.length){ w=txt.length; }
        cut.push([inN?(s[0]?s[0]+" pn":"pn"):s[0], txt.slice(0,w)]);
        txt=txt.slice(w); a+=w;
      }
    });
    segs=cut;
  }
  var n=1, h=['<span class="se-ln" data-l="1"></span>'];
  segs.forEach(function(s){
    s[1].split("\n").forEach(function(p,k){
      if(k){ n++; h.push('\n<span class="se-ln" data-l="'+n+'"></span>'); }
      if(p){ h.push(s[0]?'<span class="'+s[0]+'">'+escT(p)+'</span>':escT(p)); } }); });
  /* A zero-width character so a trailing empty line still has height, as it does in the
     textarea. */
  h.push("​");
  return h.join("");
}
function paintNow(ed){
  ed.hl.innerHTML=hlHtml(ed.ta.value);
  ed.hl.scrollTop=ed.ta.scrollTop; ed.hl.scrollLeft=ed.ta.scrollLeft;
  ed.tops=null; ed.anc=null;
}

var LOCK_KEY="claude-orchdoc-reader-script-lockscroll";
function lockPref(){ try{ return window.localStorage.getItem(LOCK_KEY)!=="0"; }
  catch(x){ return true; } }
function setLockPref(on){ try{ window.localStorage.setItem(LOCK_KEY,on?"1":"0"); }catch(x){} }
function narrow(){ try{ return window.matchMedia("(max-width:1180px)").matches; }
  catch(x){ return false; } }
function lockOn(ed){ return !!(ed&&ed.lock&&!narrow()); }
function activeBox(ed){ return ed.pv.classList.contains("hid")?ed.df:ed.pv; }
function setScroll(el,v){
  var max=el.scrollHeight-el.clientHeight;
  v=Math.round(Math.max(0,Math.min(max,v)));
  if(Math.abs(el.scrollTop-v)<1){ return; }
  el._want=v; el.scrollTop=v;
}
function echo(el){ var w=el._want; el._want=null;
  return w!=null&&Math.abs(el.scrollTop-w)<=1; }
function queue(ed,k){
  if(SV.ed!==ed){ if(ed.ro){ ed.ro.disconnect(); ed.ro=null; } return; }
  ed.pend[k]=1;
  if(!ed.raf){ ed.raf=requestAnimationFrame(function(){ tick(ed); }); }
}
function tick(ed){
  ed.raf=0; if(SV.ed!==ed){ return; }
  var p=ed.pend; ed.pend={};
  if(p.paint){ paintNow(ed); }
  if(!lockOn(ed)){ return; }
  if(p.sync){ follow(ed,ed.driver!==activeBox(ed)); }
  if(p.caret&&document.activeElement===ed.ta){ caretIntoView(ed); }
}
function tops(ed){
  if(ed.tops){ return ed.tops; }
  var t=[0], ms=ed.hl.querySelectorAll(".se-ln");
  for(var i=0;i<ms.length;i++){ t.push(ms[i].offsetTop); }
  return (ed.tops=t);
}
function anchors(ed,box){
  if(ed.anc&&ed.anc.box===box){ return ed.anc.P; }
  var T=tops(ed), n=T.length-1, ta=ed.ta, isPv=box===ed.pv;
  var br=box.getBoundingClientRect(), base=br.top+box.clientTop-box.scrollTop;
  var els=box.querySelectorAll(isPv?"[data-src-line]":".sd-row");
  var P=[[0,0]], lastS=0, lastY=0;
  for(var i=0;i<els.length;i++){
    var el=els[i], ln;
    if(isPv){ ln=parseInt(el.getAttribute("data-src-line"),10); }
    else { var c=el.children[1]; ln=c?parseInt(c.textContent,10):NaN; }
    if(!(ln>=1&&ln<=n)){ continue; }
    
    if(el.closest("details:not([open])")){ continue; }
    var r=el.getClientRects(); if(!r.length){ continue; }
    var s=T[ln], y=r[0].top-base;
    if(s>lastS&&y>lastY){ P.push([s,y]); lastS=s; lastY=y; }
  }
  var endS=ta.scrollHeight, endY=box.scrollHeight;
  while(P.length>1&&(P[P.length-1][0]>=endS||P[P.length-1][1]>=endY)){ P.pop(); }
  P.push([endS,endY]);
  ed.anc={box:box,P:P};
  return P;
}
function interp(P,a,b,x){
  if(x<=P[0][a]){ return P[0][b]; }
  for(var k=1;k<P.length;k++){
    if(x<=P[k][a]){ var p=P[k-1], q=P[k], d=q[a]-p[a];
      return p[b]+(d>0?(x-p[a])/d:0)*(q[b]-p[b]); } }
  return P[P.length-1][b];
}
function refFrac(el){
  var ch=el.clientHeight, max=el.scrollHeight-ch; if(max<=0){ return 0; }
  var from=Math.max(0,max-ch); if(el.scrollTop<=from){ return 0; }
  return Math.min(1,(el.scrollTop-from)/(max-from));
}
function follow(ed,fromSrc){
  var box=activeBox(ed), ta=ed.ta, P=anchors(ed,box);
  var src=fromSrc?ta:box, dst=fromSrc?box:ta;
  var r=refFrac(src), y=src.scrollTop+r*src.clientHeight;
  var yd=interp(P,fromSrc?0:1,fromSrc?1:0,y);
  setScroll(dst,yd-r*dst.clientHeight);
  if(!fromSrc){ ed.hl.scrollTop=ta.scrollTop; }
}
function caretIntoView(ed){
  var ta=ed.ta, box=activeBox(ed), v=ta.value, pos=ta.selectionEnd, T=tops(ed);
  var ls=pos>0?v.lastIndexOf("\n",pos-1)+1:0, le=v.indexOf("\n",pos);
  if(le<0){ le=v.length; }
  var line=1;
  for(var i=v.indexOf("\n");i>=0&&i<pos;i=v.indexOf("\n",i+1)){ line++; }
  var t0=T[line]||0, t1=line+1<T.length?T[line+1]:ta.scrollHeight;
  var y=t0+(le>ls?(pos-ls)/(le-ls):0)*(t1-t0);
  var yp=interp(anchors(ed,box),0,1,y), top=box.scrollTop, h=box.clientHeight;
  if(yp<top+8||yp>top+h-48){ setScroll(box,yp-h/3); }
}
function wire(ed){
  var ta=ed.ta;
  ta.addEventListener("input",function(){ schedule(); queue(ed,"paint"); queue(ed,"caret"); });
  ta.addEventListener("keydown",function(ev){
    ed.driver=ta;
    if((ev.ctrlKey||ev.metaKey)&&(ev.key==="s"||ev.key==="S")){ ev.preventDefault(); save(); } });
  ta.addEventListener("keyup",function(ev){
    if(/^(Arrow|Page|Home|End)/.test(ev.key||"")){ queue(ed,"caret"); } });
  ta.addEventListener("mouseup",function(){ queue(ed,"caret"); });
  ta.addEventListener("scroll",function(){
    var mine=echo(ta);
    ed.hl.scrollTop=ta.scrollTop; ed.hl.scrollLeft=ta.scrollLeft;
    if(ed.driver===ta&&!mine){ queue(ed,"sync"); } },{passive:true});
  [ed.pv,ed.df].forEach(function(box){
    box.addEventListener("scroll",function(){
      var mine=echo(box);
      if(ed.driver===box&&!mine){ queue(ed,"sync"); } },{passive:true}); });
  /* Opening a fold of unchanged lines moves every row below it without resizing the box, so
     the resize observer cannot see it. */
  ed.df.addEventListener("toggle",function(){ ed.anc=null; queue(ed,"sync"); },true);
  [ta,ed.pv,ed.df].forEach(function(el){
    ["pointerenter","pointerdown","wheel","touchstart","focusin"].forEach(function(n){
      el.addEventListener(n,function(){ ed.driver=el; },{passive:true}); }); });
  if(window.ResizeObserver){
    ed.ro=new ResizeObserver(function(){ ed.tops=null; ed.anc=null; queue(ed,"sync"); });
    ed.ro.observe(ta); ed.ro.observe(ed.pv); ed.ro.observe(ed.df);
  }
}
function schedule(){ var ed=SV.ed; if(!ed){return;}
  if(ed.t){clearTimeout(ed.t);} ed.t=setTimeout(refresh,350); }
function refresh(){
  var ed=SV.ed; if(!ed){return;} ed.t=null;
  var my=++ed.rseq;
  if(ed.ta.value!==ed.saved){
    lsSet(ed.key,{text:ed.ta.value,when:new Date().toLocaleString()}); }
  post("/script/preview",{token:NOTE_TOKEN,text:ed.ta.value,base:ed.bases[ed.base].text},
    function(r){
      if(SV.ed!==ed||my!==ed.rseq){return;}
      pane.querySelector(".se-prev").innerHTML=r.html;
      pane.querySelector(".se-diff").innerHTML=r.diff;
      pane.querySelector(".se-count").textContent=r.same?"no changes":
        ("+"+r.added+" / −"+r.removed+" lines");
      pane.querySelector(".se-count2").textContent=r.same?"":
        ("(+"+r.added+" −"+r.removed+")");
      /* New blocks, new positions: re-anchor, then put the preview back on the source. */
      ed.anc=null; queue(ed,"sync");
      if(document.activeElement===ed.ta){ queue(ed,"caret"); }
    },
    function(why){ if(SV.ed!==ed){return;}
      var p=pane.querySelector(".se-prev"); p.innerHTML='<div class="note-err"></div>';
      p.firstChild.textContent="Preview unavailable: "+why; });
}
function landText(L){
  if(!L){ return ""; }
  if(L.state==="disabled"){ return '<span class="se-no">Not landed to git</span> - '+
    esc(L.reason)+' Your save is on disk.'; }
  if(L.state==="landed"){ return '<span class="se-yes">Landed</span> on <code>'+
    esc(L.branch)+'</code> as <code>'+esc((L.sha||"").slice(0,9))+'</code>'+
    (L.reason?' ('+esc(L.reason)+')':'')+'.'; }
  if(L.state==="failed"){ return '<span class="se-no">NOT landed to git</span> - '+
    esc(L.reason)+(L.detail?'<details><summary>what git said</summary><pre>'+esc(L.detail)+
    '</pre></details>':'')+' Your save and its snapshot are on disk and safe.'; }
  return '<span class="se-wait">Landing to git…</span> '+esc(L.step||"");
}
function receipt(r){
  var h='<div class="se-receipt">';
  if(!r.changed){ status("html",h+'<p><b>Nothing changed</b> - no file was written.</p></div>');
    return; }
  h+='<p><span class="se-yes">Saved to disk:</span> <code>'+esc(r.target_rel)+'</code>'+
     (r.created?' - a new file, your first rewrite of this draft.':'.')+'</p>';
  if(r.snapshot_rel){ h+='<p>What it said before this save is kept at <code>'+
     esc(r.snapshot_rel)+'</code>.</p>'; }
  if(r.opened_unchanged===true){ h+='<p>The file you opened, <b>'+esc(r.opened_name)+
     '</b>, was not touched: its SHA-256 is <code>'+esc(r.opened_sha_after.slice(0,12))+
     '</code> before and after.</p>'; }
  else if(r.opened_unchanged===false){ h+='<p class="se-no">The file you opened CHANGED '+
     'during the save - that should never happen. Tell the orchestrator.</p>'; }
  h+='<p class="se-land">'+landText(r.landing)+'</p></div>';
  status("html",h);
}
function poll(jid,ed){
  var n=0;
  (function tick(){
    call("/script-landing/"+encodeURIComponent(jid),{limit:FETCH_POLL_MS},function(L){
      var el=pane.querySelector(".se-land");
      if(SV.ed===ed&&el){ el.innerHTML=landText(L); }
      if(L.state==="queued"||L.state==="running"){ if(++n<400){ setTimeout(tick,1500); } }
      else { refreshNav(); }
    },function(why){ var el=pane.querySelector(".se-land");
      if(SV.ed===ed&&el){ el.innerHTML='<span class="se-no">Landing status unavailable</span>'+
        ' - '+esc(why)+'. Your save is on disk.'; } });
  })();
}
function refreshNav(){
  if(window.readerForget){ window.readerForget("__scripts__"); }
  fetch("/doc/__scripts__").then(function(r){return r.json();}).then(function(d){
    var on=document.querySelector('.dbtn[data-doc="__scripts__"][aria-current="true"]');
    if(on&&d&&d.nav){ railE.innerHTML=d.nav; if(SV.cur){ markNav(SV.cur.id); } }
  }).catch(function(){});
}

function takeSaved(ed,t){
  var ta=ed.ta, old=ta.value; if(t===old){ return false; }
  var a=ta.selectionStart, b=ta.selectionEnd, dir=ta.selectionDirection||"none",
      st=ta.scrollTop, sl=ta.scrollLeft, n=Math.min(old.length,t.length), p=0, s=0;
  while(p<n&&old.charCodeAt(p)===t.charCodeAt(p)){ p++; }
  while(s<n-p&&old.charCodeAt(old.length-1-s)===t.charCodeAt(t.length-1-s)){ s++; }
  function at(x){ return x<=p?x:(x>=old.length-s?x+t.length-old.length:t.length-s); }
  ta.value=t;
  ta.setSelectionRange(at(a),at(b),dir);
  ta.scrollTop=st; ta.scrollLeft=sl;
  paintNow(ed);
  return true;
}
/* The bar above the editor describes the file that was opened. When that file IS the rewrite,
   a save changes its line (the date, the time, the model), so the bar is asked for again rather
   than left saying what it said when the editor opened. A draft is never written, so its bar
   stays. A failure leaves the bar as it was. */
function provBar(ed,j){
  if(j.edit.mode!=="update-self"){ return; }
  call("/script/"+encodeURIComponent(j.id),{cache:"no-store"},function(d){
    var el=pane.querySelector(".se-bar .sp-line");
    if(SV.ed!==ed||SV.cur!==j||!el||!d.prov_html){ return; }
    var box=document.createElement("div"); box.innerHTML=d.prov_html;
    if(box.firstElementChild){ j.prov_html=d.prov_html;
      el.parentNode.replaceChild(box.firstElementChild,el); }
  },function(){});
}

function idForSrel(nav,srel){
  if(typeof nav!=="string"||typeof srel!=="string"||!srel){ return ""; }
  var want=srel.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;").replace(/'/g,"&#x27;");
  var re=/data-script="([0-9a-f]{20})"[^>]*?\sdata-srel="([^"]*)"/g, m;
  while((m=re.exec(nav))){ if(m[2]===want){ return m[1]; } }
  return "";
}
function reresolveScript(j,ok,bad){
  if(!j||typeof j.srel!=="string"||!j.srel||!j.edit||!j.edit.target_rel){ bad(); return; }
  fetchWithin("/doc/__scripts__",{cache:"no-store"},FETCH_LOAD_MS)
    .then(function(d){
      var nid=idForSrel(d&&d.nav,j.srel);
      if(!nid||nid===j.id){ bad(); return; }
      call("/script/"+encodeURIComponent(nid),{cache:"no-store"},function(n){
        if(!n||!n.edit||!n.edit.editable||n.edit.target_rel!==j.edit.target_rel){ bad(); return; }
        ok(nid);
      },function(){ bad(); });
    },function(){ bad(); });
}
function save(){
  var ed=SV.ed, j=SV.cur; if(!ed||!j||ed.busy){return;}
  if(ed.ta.value===ed.saved&&j.edit.target_exists){
    status("ok","Nothing to save - the editor matches what is on disk."); return; }
  ed.busy=true; var btn=pane.querySelector("[data-se-save]"); if(btn){btn.disabled=true;}
  status("ok","Saving…");
  var sent=ed.ta.value, again=false;
  
  function notSaved(why){
    ed.busy=false; if(btn){btn.disabled=false;}
    status("err","NOT SAVED — "+why+"  Your text is still in the editor, and this "+
      "browser keeps a copy of it."); }
  function send(){ post("/script/save",{token:NOTE_TOKEN,id:j.id,text:sent,expect:ed.expect},
    function(r){
      ed.busy=false; if(btn){btn.disabled=false;}
      if(SV.ed!==ed){return;}
      if(r.changed){
        lsDel(ed.key);
        
        var disk=typeof r.saved_text==="string"?r.saved_text:sent;
        var took=ed.ta.value===sent&&takeSaved(ed,disk);
        ed.saved=disk; ed.expect=r.target_sha;
        j.edit.target_exists=true; j.edit.target_sha=r.target_sha;
        j.edit.target_text=disk;
        ed.key=j.id+":"+r.target_sha;
        
        if(r.target_id&&r.target_id!==j.id){ ed.after=r.target_id; }
        /* After ed.saved is set, so the redraw stores no "unsaved" copy of what is on disk. */
        if(took){ if(ed.t){ clearTimeout(ed.t); ed.t=null; } refresh(); }
        else if(ed.ta.value!==ed.saved){ schedule(); }
        provBar(ed,j);
      }
      receipt(r);
      if(r.landing&&r.landing.id){ poll(r.landing.id,ed); }
      refreshNav();
    },
    function(why,s){
      if(again||s!==400||!/no script with that id/.test(why||"")){ notSaved(why); return; }
      again=true;
      reresolveScript(j,function(nid){
        if(SV.ed!==ed||SV.cur!==j){ notSaved(why); return; }
        j.id=nid;
        try{ history.replaceState(null,"","#scripts/"+nid); }catch(e){}
        send();
      },function(){ notSaved(why); });
    }); }
  send();
}

document.addEventListener("click",function(ev){
  var t=ev.target; if(!t||!t.closest){return;}
  var fk=t.closest("[data-fr-key]");
  if(fk){ frToggle(fk); return; }
  var s=t.closest("[data-script]");
  if(s){ openScript(s.getAttribute("data-script")); return; }
  if(t.closest("[data-script-edit]")){ openEditor(); return; }
  if(t.closest("[data-script-approve]")){ apOpen(); return; }
  if(t.closest("[data-script-review]")){ rvRequest(); return; }
  var pdb=t.closest("[data-script-prod]");
  if(pdb){ pdOpen(pdb.getAttribute("data-script-prod")); return; }
  if(t.closest("[data-prod-bulk]")){ pdBulkOpen(); return; }
  if(t.closest("[data-script-note-save]")){ noteSave(); return; }
  if(t.closest("[data-ap-confirm]")){ apConfirm(); return; }
  if(t.closest("[data-ap-close]")){ apClose(); return; }
  if(t.closest("[data-ap-cancel]")||(t.hasAttribute&&t.hasAttribute("data-ap-ov"))){
    if(AP&&!AP.busy){ apClose(); } return; }
  if(t.closest("[data-script-compare]")){ compare(); return; }
  if(t.closest("[data-script-uncompare]")){ var cb=pane.querySelector(".sv-compare");
    if(cb){cb.innerHTML="";} return; }
  if(t.closest("[data-se-save]")){ save(); return; }
  if(t.closest("[data-se-close]")){
    if(dirty()&&!window.confirm("Close the editor and leave your unsaved edits? (This "+
        "browser keeps a copy.)")){ return; }
    var id=(SV.ed&&SV.ed.after)||(SV.cur&&SV.cur.id); SV.ed=null;
    document.body.classList.remove("wide");
    if(id){ openScript(id); } return; }
  var w=t.closest("[data-se-wide]");
  if(w){ var on=document.body.classList.toggle("wide");
    w.setAttribute("aria-pressed",on?"true":"false"); return; }
  var tb=t.closest("[data-se-tab]");
  if(tb){ var which=tb.getAttribute("data-se-tab");
    pane.querySelectorAll("[data-se-tab]").forEach(function(b){
      b.setAttribute("aria-pressed",b===tb?"true":"false");});
    pane.querySelector(".se-prev").classList.toggle("hid",which!=="prev");
    pane.querySelector(".se-diff").classList.toggle("hid",which!=="diff");
    if(SV.ed){ SV.ed.anc=null; SV.ed.driver=SV.ed.ta; queue(SV.ed,"sync"); } return; }
  var lk=t.closest("[data-se-lock]");
  if(lk&&SV.ed){ SV.ed.lock=!SV.ed.lock; setLockPref(SV.ed.lock);
    lk.setAttribute("aria-pressed",SV.ed.lock?"true":"false");
    if(SV.ed.lock){ SV.ed.driver=SV.ed.ta; queue(SV.ed,"sync"); } return; }
  if(t.closest("[data-se-fromdraft]")&&SV.ed){
    if(SV.ed.ta.value!==SV.ed.saved&&!window.confirm("Replace what is in the editor with the "+
        "draft's text?")){ return; }
    SV.ed.ta.value=SV.cur.text; refresh(); toTop(SV.ed); return; }
  if(t.closest("[data-se-restore]")&&SV.ed){ var o=lsGet(SV.ed.key);
    if(o&&o.text){ SV.ed.ta.value=o.text; refresh(); toTop(SV.ed); }
    pane.querySelector(".se-restore").innerHTML=""; return; }
  if(t.closest("[data-se-discard]")&&SV.ed){ lsDel(SV.ed.key);
    pane.querySelector(".se-restore").innerHTML=""; return; }
});
document.addEventListener("change",function(ev){
  var el=ev.target;
  if(el&&el.classList&&el.classList.contains("se-base")&&SV.ed){
    SV.ed.base=parseInt(el.value,10)||0; refresh(); }
});

function cvDirty(){
  if(!SV.cmp){ return false; }
  var d=false;
  pane.querySelectorAll(".cv-ta").forEach(function(t){ if(t.value!==t.dataset.saved){d=true;} });
  return d;
}
function openCompare(id){
  if(dirty()&&!window.confirm("You have unsaved text here. Leave it?")){ return; }
  SV.ed=null; SV.cur=null; SV.cmp=null; document.body.classList.remove("wide");
  var my=++SV.seq;
  pane.innerHTML='<div class="empty">comparing...</div>';
  call("/script-compare/"+encodeURIComponent(id),{cache:"no-store"},function(j){
    if(my!==SV.seq){return;}
    SV.cmp=j.id; paintCompare(j); markNav(j.id);
    history.replaceState(null,"","#scripts/"+j.id+"/compare");
    if(window.readerSetCol){ window.readerSetCol("read"); }
  },function(why){
    if(my!==SV.seq){return;}
    pane.innerHTML='<div class="note"><b>Could not open the comparison.</b> '+esc(why)+'</div>';
  });
}
window.openCompare=openCompare;
function paintCompare(j){
  var s=j.stats||{}, h='<div class="sv cv">';
  h+='<div class="sv-crumb">'+esc(j.folder)+'</div>';
  h+='<h2 class="sv-title">Compare &middot; '+esc(j.draft_name.replace(/\.md$/i,""))+'</h2>';
  h+='<p class="sv-pair"><b>draft</b> <button type="button" class="slink" data-script="'+
     esc(j.id)+'">'+esc(j.draft_name)+'</button> &rarr; <b>your rewrite</b> <button '+
     'type="button" class="slink" data-script="'+esc(j.rewrite_id)+'">'+esc(j.rewrite_name)+
     '</button></p>';
  h+='<p class="cv-intro">'+esc(s.passages)+' changed passage'+(s.passages===1?'':'s')+', '+
     esc(s.noted)+' with a note'+(s.stale?'; '+esc(s.stale)+' note'+(s.stale===1?'':'s')+
     ' whose change no longer matches (at the bottom)':'')+'. Each note is saved on its own - '+
     '<b>Save this note</b>, or Ctrl+S in its box - to <code>'+esc(j.notes_rel)+'</code>, '+
     'beside the pair, '+(j.landing?'and is then committed and pushed.':
     'but this reader has landing turned off, so it is NOT committed.')+'</p>';
  h+='<div class="cv-err"></div>';
  h+='<div class="cv-tools"><button type="button" class="nbtn" data-cv-all="1">Show every '+
     'unchanged line</button><button type="button" class="nbtn" data-cv-all="0">Fold them '+
     'again</button></div>';
  h+=j.html+'</div>';
  pane.innerHTML=h; pane.scrollTop=0;
  if(j.notes_error){ var e=pane.querySelector(".cv-err");
    e.innerHTML='<div class="note-err"></div>'; e.firstChild.textContent=j.notes_error; }
  pane.querySelectorAll(".cv-ta").forEach(function(t){ t.dataset.saved=t.value;
    if(!NOTE_TOKEN||j.notes_error){ t.readOnly=true; } });
  if(!NOTE_TOKEN||j.notes_error){ pane.querySelectorAll(".cv-save").forEach(function(b){
    b.disabled=true; b.title=NOTE_TOKEN?"the notes file could not be read":
      "this page was rendered read-only"; }); }
}
function cvState(wrap,kind,html){
  var st=wrap.querySelector(".cv-st"); if(!st){return;}
  st.innerHTML=kind==="err"?'<span class="se-no"></span>':html;
  if(kind==="err"){ st.firstChild.textContent=html; }
}
function cvPoll(jid,wrap,id){
  var n=0;
  (function tick(){
    call("/script-landing/"+encodeURIComponent(jid),{limit:FETCH_POLL_MS},function(L){
      if(SV.cmp!==id){return;}
      cvState(wrap,"ok",'<span class="se-yes">Saved.</span> '+landText(L));
      if((L.state==="queued"||L.state==="running")&&++n<400){ setTimeout(tick,1500); }
    },function(why){ if(SV.cmp===id){ cvState(wrap,"ok",'<span class="se-yes">Saved.</span> '+
      '<span class="se-no">Landing status unavailable</span> - '+esc(why)); } });
  })();
}
function cvSave(wrap){
  var ta=wrap&&wrap.querySelector(".cv-ta"), btn=wrap&&wrap.querySelector(".cv-save");
  if(!ta||!SV.cmp||!NOTE_TOKEN||ta.readOnly||wrap.dataset.busy){ return; }
  var key=ta.getAttribute("data-cv-key"), sent=ta.value, id=SV.cmp;
  wrap.dataset.busy="1"; if(btn){btn.disabled=true;}
  cvState(wrap,"ok","Saving...");
  post("/script/why",{token:NOTE_TOKEN,id:id,k:key,text:sent},function(r){
    delete wrap.dataset.busy; if(btn){btn.disabled=false;}
    if(SV.cmp!==id){return;}
    ta.dataset.saved=(ta.value===sent)?(ta.value=r.text):r.text;
    ta.classList.toggle("cv-dirty",ta.value!==ta.dataset.saved);
    if(!r.changed){ cvState(wrap,"ok","Nothing changed - no file was written."); return; }
    cvState(wrap,"ok",'<span class="se-yes">Saved</span> to <code>'+esc(r.notes_rel)+
      '</code>. '+landText(r.landing));
    if(r.landing&&r.landing.id){ cvPoll(r.landing.id,wrap,id); }
  },function(why){
    delete wrap.dataset.busy; if(btn){btn.disabled=false;}
    cvState(wrap,"err","NOT SAVED - "+why+" Your text is still in the box.");
  });
}
document.addEventListener("click",function(ev){
  var t=ev.target; if(!t||!t.closest){return;}
  var c=t.closest("[data-script-cmp]");
  if(c){ openCompare(c.getAttribute("data-script-cmp")); return; }
  var b=t.closest("[data-cv-save]");
  if(b){ cvSave(b.closest(".cv-why")); return; }
  var a=t.closest("[data-cv-all]");
  if(a){ var open=a.getAttribute("data-cv-all")==="1";
    pane.querySelectorAll("details.cv-same").forEach(function(d){ d.open=open; }); }
});
document.addEventListener("input",function(ev){
  var t=ev.target;
  if(t&&t.classList&&t.classList.contains("cv-ta")){
    t.classList.toggle("cv-dirty",t.value!==t.dataset.saved); }
});
document.addEventListener("keydown",function(ev){
  var t=ev.target;
  if(t&&t.classList&&t.classList.contains("cv-ta")&&(ev.ctrlKey||ev.metaKey)&&
     (ev.key==="s"||ev.key==="S")){ ev.preventDefault(); cvSave(t.closest(".cv-why")); }
});
})();
"""
SCRIPTS_JS = (SCRIPTS_JS.replace("__L_FINAL_HTML__", _js_text(LABELS["final"]))
              .replace("__L_FINAL_JS__", _js_literal(LABELS["final"])))

NOTE_COLOR_JS = ("(function(){var K=%s,D=%s;"
                 % (json.dumps(NOTE_COLOR_KEY), json.dumps(NOTE_COLOR_DEFAULT))) + r"""
var pane=document.getElementById("pane"), box=null, inp=null, sayE=null;
if(!pane){ return; }
/* #RGB or #RRGGBB, with or without the #. Everything else is refused: a color name, an
   eight-digit code with alpha, a stray character, an empty box. Returns "#RRGGBB" in capitals,
   or null. */
function norm(t){
  if(typeof t!=="string"){ return null; }
  t=t.replace(/^\s+|\s+$/g,"");
  if(t.charAt(0)==="#"){ t=t.slice(1); }
  if(!/^[0-9a-fA-F]+$/.test(t)){ return null; }
  if(t.length===3){ t=t.charAt(0)+t.charAt(0)+t.charAt(1)+t.charAt(1)+t.charAt(2)+t.charAt(2); }
  else if(t.length!==6){ return null; }
  return "#"+t.toUpperCase();
}
function shown(){
  var r=document.documentElement, v="";
  if(r.hasAttribute("data-pn")){
    v=(r.style.getPropertyValue("--pn-user")||"").replace(/\s+/g,"").toUpperCase(); }
  return /^#[0-9A-F]{6}$/.test(v)?v:D;
}
/* The default is stored as ABSENCE, like the theme: the attribute and the key are removed, so the
   default always comes from the palette and never from a written value. Applying is separate
   from persisting, so a write that throws still leaves the page on the color just chosen - it
   simply will not be remembered. */
function put(v){
  var r=document.documentElement;
  if(v===D){ r.removeAttribute("data-pn"); r.style.removeProperty("--pn-user"); }
  else{ r.setAttribute("data-pn","1"); r.style.setProperty("--pn-user",v); }
  try{ if(v===D){ window.localStorage.removeItem(K); }
       else{ window.localStorage.setItem(K,v); } }catch(e){}
}
function say(msg,kind){ sayE.textContent=msg; sayE.className="pnbox-say"+(kind?" "+kind:""); }
function clearBad(){ inp.classList.remove("bad"); inp.removeAttribute("aria-invalid"); }
function show(){ inp.value=shown(); clearBad(); say("",""); }
function applyTyped(){
  var v=norm(inp.value);
  if(v===null){
    inp.classList.add("bad"); inp.setAttribute("aria-invalid","true");
    say("Not a hex color - use #RGB or #RRGGBB. Notes stay "+shown()+".","bad");
    return; }
  put(v); inp.value=v; clearBad();
  say(v===D?"Default color "+D+" is back.":"Notes are now "+v+".","ok");
}
function reset(){ put(D); inp.value=D; clearBad(); say("Default color "+D+" is back.","ok"); }
function build(){
  var d=document.createElement("div");
  d.id="pnbox"; d.className="pnbox"; d.setAttribute("role","group");
  d.setAttribute("aria-label","Color of notes");
  d.innerHTML=
    '<label class="pnbox-l" for="pnbox-in">Color of <span class="pn">{{{ notes }}}</span></label>'+
    '<input id="pnbox-in" class="pnbox-in" type="text" spellcheck="false" autocomplete="off" '+
      'placeholder="'+D+'" title="A hex code: #RGB or #RRGGBB, with or without the #. It is the '+
      'text color of notes on the dark theme and the highlight behind them on the light theme.">'+
    '<button type="button" class="nbtn" data-pn-apply>Apply</button>'+
    '<button type="button" class="nbtn" data-pn-reset title="Put back '+D+'">Reset</button>'+
    '<span id="pnbox-say" class="pnbox-say" role="status"></span>';
  inp=d.querySelector(".pnbox-in"); sayE=d.querySelector(".pnbox-say");
  d.addEventListener("click",function(ev){
    var b=ev.target&&ev.target.closest?ev.target.closest("button"):null;
    if(!b){ return; }
    if(b.hasAttribute("data-pn-apply")){ applyTyped(); }
    else if(b.hasAttribute("data-pn-reset")){ reset(); } });
  inp.addEventListener("keydown",function(ev){
    if(ev.key==="Enter"){ ev.preventDefault(); applyTyped(); }
    else if(ev.key==="Escape"){ show(); } });
  inp.addEventListener("input",function(){ clearBad(); say("",""); });
  return d;
}
/* A Scripts view is a pane whose own child is the list heading, an open file or the editor. */
function isScripts(){
  var c=pane.children, i, k;
  for(i=0;i<c.length;i++){
    k=c[i].classList;
    if(k.contains("shead")||k.contains("sv")||k.contains("se")){ return true; } }
  return false;
}
function mount(){
  if(!isScripts()){
    if(box&&box.parentNode){ box.parentNode.removeChild(box); }
    return; }
  if(!box){ box=build(); }
  if(box.parentNode===pane&&pane.firstChild===box){ return; }
  pane.insertBefore(box,pane.firstChild);
  show();
}
new MutationObserver(mount).observe(pane,{childList:true});
mount();
})();
"""


BOOT_PLATE_JS = r"""
(function(){
var plate=true;
try{
  var h=(location.hash||"").replace(/^#/,"").split("/")[0];
  if(h){ plate=(h==="plate"||h==="__plate__"); }
  else{ var pl=null;
    try{ pl=JSON.parse(window.sessionStorage.getItem("claude-orchdoc-reader-place")||"null"); }catch(e){}
    plate=!(pl&&pl.doc)||pl.doc==="__plate__"; }
}catch(e){ plate=true; }
[["rail-entries","boot-nav"],["pane","boot-body"]].forEach(function(p){
  var el=document.getElementById(p[0]), t=document.getElementById(p[1]);
  if(!el||!t){ return; }
  if(plate){ el.insertBefore(t.content,t); }
  t.parentNode.removeChild(t);
});
})();
"""
