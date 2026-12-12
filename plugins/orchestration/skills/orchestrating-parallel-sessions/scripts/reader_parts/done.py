# render_orchdoc_reader part "done": lines moved unchanged from render_orchdoc_reader.py, run there by _include("done"); not importable alone.

DONE_CSS = r"""
body.donepage{display:block}
body.donepage .brand{text-decoration:none;color:var(--ink)}
.donepane{padding:1rem 1.4rem 5rem;overflow:visible;max-width:76rem}
.dn-bar{display:flex;flex-wrap:wrap;gap:.3rem;align-items:center;margin:.3rem 0}
.dn-bar .tlab{min-width:6.2rem}
.tbtn .n{opacity:.75;margin-left:.3rem;font-variant-numeric:tabular-nums}
.dn-stat{color:var(--mut);font-size:.8rem;margin:.6rem 0 .4rem}
.dn-stat.err{color:var(--err);font-weight:650}
.dn-day{font-size:1rem;margin:1.3rem 0 .2rem;padding-bottom:.25rem;border-bottom:1px solid var(--line)}
.dn-hour{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);
  font-weight:700;margin:.7rem 0 .15rem}
.dn-row{display:grid;grid-template-columns:3rem 2.8rem 4.6rem 4.8rem minmax(0,1fr);
  gap:.15rem .6rem;align-items:baseline;padding:.28rem .4rem;border-radius:6px}
.dn-row:hover{background:var(--wash)}
.dn-time{color:var(--mut);font-size:.8rem;font-variant-numeric:tabular-nums}
.dn-doc{color:var(--mut);font-size:.8rem;font-weight:650}
.dn-id{font-weight:700;text-decoration:none}
.dn-id:hover{text-decoration:underline}
.dn-kind{justify-self:start;font-size:.7rem;font-weight:700;padding:.05rem .42rem;
  border-radius:999px}
.k-ticked .dn-kind,.k-done .dn-kind{background:var(--donebg);color:var(--done)}
.k-resolved .dn-kind{background:var(--infobg);color:var(--info)}
.k-new .dn-kind{background:var(--holdbg);color:var(--hold)}
.dn-title{color:var(--faint);font-size:.78rem;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis}
.dn-text{overflow-wrap:anywhere}
.dn-empty{color:var(--mut);margin:1.5rem 0}
@media(max-width:640px){
  .donepane{padding:.8rem 1rem 4rem}
  .dn-row{grid-template-columns:auto auto auto minmax(0,1fr)}
  .dn-body{grid-column:1/-1}
}
"""

FETCH_WITHIN_JS = r"""
var FETCH_POLL_MS=10000, FETCH_LOAD_MS=60000, FETCH_SAVE_MS=45000, FETCH_WRITE_MS=660000;
function fetchWithin(href,opt,ms,read){
  return new Promise(function(res,rej){
    var o=Object.assign({},opt||{}), done=false,
        ctl=window.AbortController?new AbortController():null;
    if(ctl){ o.signal=ctl.signal; }
    var t=setTimeout(function(){ if(done){ return; } done=true; if(ctl){ ctl.abort(); }
      rej(new Error("no answer within "+Math.round(ms/1000)+" s")); },ms);
    fetch(href,o).then(function(r){ return read?read(r):r.json(); })
      .then(function(v){ if(done){ return; } done=true; clearTimeout(t); res(v); },
            function(e){ if(done){ return; } done=true; clearTimeout(t); rej(e); });
  });
}
"""

DONE_JS = FETCH_WITHIN_JS + r"""
(function(){
var WINS=["6h","24h","48h","7d"], KINDS=["ticked","resolved","done","new"];

var DEFAULT_K=["ticked","resolved","done"];
var st=readHash(), data=null, busy=false, retry=null;
var listEl=document.getElementById("dn-list"), orchEl=document.getElementById("dn-orch"),
    kindEl=document.getElementById("dn-kind"), winEl=document.getElementById("dn-win"),
    statEl=document.getElementById("dn-stat");

/* The filters live in the URL hash, so a refresh, a reload or a link keeps them. */
function readHash(){
  var out={w:"48h",o:[],k:DEFAULT_K.slice()}, h=(location.hash||"").replace(/^#/,"");
  h.split("&").forEach(function(p){
    var i=p.indexOf("="); if(i<0){return;}
    var k=p.slice(0,i), v=""; try{v=decodeURIComponent(p.slice(i+1));}catch(e){return;}
    if(k==="w"&&WINS.indexOf(v)>=0){out.w=v;}
    if(k==="o"&&v){out.o=v.split(",").filter(function(x){return /^o\d+$/.test(x);});}
    /* "all" is written explicitly, because an absent k means the default, not every kind. */
    if(k==="k"&&v){out.k=v==="all"?[]:v.split(",").filter(function(x){return KINDS.indexOf(x)>=0;});}
  });
  return out;
}
function writeHash(){
  var p=["w="+st.w];
  if(st.o.length){p.push("o="+st.o.join(","));}
  p.push("k="+(st.k.length?st.k.join(","):"all"));
  history.replaceState(null,"","#"+p.join("&"));
}
function el(tag,cls,text){
  var e=document.createElement(tag); if(cls){e.className=cls;}
  if(text!==undefined&&text!==null){e.textContent=String(text);} return e;
}
function pad(n){return n<10?"0"+n:""+n;}
function dkey(t){var d=new Date(t*1000);return d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate());}
function dlab(t){return new Date(t*1000).toLocaleDateString(undefined,
  {weekday:"long",year:"numeric",month:"short",day:"numeric"});}
function hm(t){var d=new Date(t*1000);return pad(d.getHours())+":"+pad(d.getMinutes());}
function onum(s){return parseInt(s.slice(1),10)||0;}
function chip(label,n,pressed,attr,val){
  var b=el("button","tbtn",label); b.type="button";
  b.setAttribute("aria-pressed",pressed?"true":"false"); b.setAttribute(attr,val);
  if(n!==null){b.appendChild(el("span","n",n));} return b;
}
function passO(it){return !st.o.length||st.o.indexOf(it.doc)>=0;}
function passK(it){return !st.k.length||st.k.indexOf(it.kind)>=0;}

function renderBars(){
  winEl.textContent=""; winEl.appendChild(el("span","tlab","Window"));
  WINS.forEach(function(w){winEl.appendChild(chip(w,null,st.w===w,"data-w",w));});
  var items=data?data.items:[], oc={}, kc={};
  items.forEach(function(it){
    if(passK(it)){oc[it.doc]=(oc[it.doc]||0)+1;}
    if(passO(it)){kc[it.kind]=(kc[it.kind]||0)+1;}
  });
  var docs=Object.keys(oc); st.o.forEach(function(d){if(docs.indexOf(d)<0){docs.push(d);}});
  docs.sort(function(a,b){return onum(a)-onum(b);});
  orchEl.textContent=""; orchEl.appendChild(el("span","tlab","Orchestrator"));
  var tot=0; docs.forEach(function(d){tot+=oc[d]||0;});
  orchEl.appendChild(chip("All",tot,!st.o.length,"data-o",""));
  docs.forEach(function(d){orchEl.appendChild(chip(d,oc[d]||0,st.o.indexOf(d)>=0,"data-o",d));});
  kindEl.textContent=""; kindEl.appendChild(el("span","tlab","Kind"));
  var kt=0; KINDS.forEach(function(k){kt+=kc[k]||0;});
  kindEl.appendChild(chip("All",kt,!st.k.length,"data-k",""));
  KINDS.forEach(function(k){kindEl.appendChild(chip(k,kc[k]||0,st.k.indexOf(k)>=0,"data-k",k));});
}

function renderList(){
  listEl.textContent="";
  if(!data){return;}
  var rows=data.items.filter(function(it){return passO(it)&&passK(it);});
  if(!rows.length){listEl.appendChild(el("p","dn-empty",data.loading?
    "Still reading the OrchDoc history for this window. Items appear here as they are read.":
    "Nothing matches these filters in this window."));return;}
  var day=null, hour=null;
  rows.forEach(function(it){
    var dk=dkey(it.time), hk=dk+" "+new Date(it.time*1000).getHours();
    if(dk!==day){listEl.appendChild(el("h2","dn-day",dlab(it.time))); day=dk; hour=null;}
    if(hk!==hour){listEl.appendChild(el("div","dn-hour",pad(new Date(it.time*1000).getHours())+":00")); hour=hk;}
    var r=el("div","dn-row k-"+it.kind);
    var t=el("span","dn-time",hm(it.time)); t.title="commit "+String(it.commit||"").slice(0,10);
    r.appendChild(t);
    r.appendChild(el("span","dn-doc",it.doc));
    var a=el("a","dn-id",it.id);
    a.href="/#"+encodeURIComponent(it.doc)+"/"+encodeURIComponent(it.id);
    a.title="Open "+it.doc+" "+it.id+" in the reader";
    r.appendChild(a);
    r.appendChild(el("span","dn-kind",it.kind));
    var b=el("div","dn-body");
    if(it.title){var ti=el("div","dn-title",it.title); ti.title=it.title; b.appendChild(ti);}
    b.appendChild(el("div","dn-text",it.text));
    r.appendChild(b);
    listEl.appendChild(r);
  });
}

function render(){renderBars(); renderList();}

function load(){
  if(busy){return;} busy=true;
  var w=st.w;
  if(retry){clearTimeout(retry); retry=null;}
  if(!data){statEl.className="dn-stat"; statEl.textContent="Loading the last "+w+" ...";}
  
  fetchWithin("/done/data?w="+encodeURIComponent(w),{cache:"no-store"},FETCH_LOAD_MS)
    .then(function(d){
      busy=false;
      if(w!==st.w){load();return;}
      if(!d||!d.ok){throw new Error((d&&d.error)||"no data");}
      data=d; render();
      var s=d.items.length+" items before filters, from "+d.commits+" OrchDoc commits in the last "+w+
        " - "+d.ref+" @ "+String(d.head||"").slice(0,8)+" - refreshed "+
        new Date().toLocaleTimeString()+" - refreshes every 60 seconds";
      /* Still reading: say so, and ask again in 3 seconds rather than 60. */
      if(d.loading){s="Still loading: "+d.pending+" of "+d.commits+
        " commits not read yet, so this list is incomplete. "+s;
        retry=setTimeout(load,3000);}
      if(d.errors&&d.errors.length){s+=" - "+d.errors.length+" commit(s) could not be read: "+d.errors.join("; ");}
      statEl.className="dn-stat"+(d.errors&&d.errors.length?" err":"");
      statEl.textContent=s;
    })
    .catch(function(e){
      busy=false; statEl.className="dn-stat err";
      statEl.textContent="Could not refresh: "+e.message+(data?" - showing the last good load.":"");
    });
}

document.addEventListener("click",function(ev){
  var t=ev.target.closest&&ev.target.closest("[data-w],[data-o],[data-k]"); if(!t){return;}
  if(t.hasAttribute("data-w")){ var w=t.getAttribute("data-w");
    if(w!==st.w){st.w=w; data=null; writeHash(); render(); load();} return; }
  if(t.hasAttribute("data-o")){ var o=t.getAttribute("data-o");
    if(!o){st.o=[];} else { var i=st.o.indexOf(o); if(i>=0){st.o.splice(i,1);} else {st.o.push(o);} }
    writeHash(); render(); return; }
  if(t.hasAttribute("data-k")){ var k=t.getAttribute("data-k");
    if(!k){st.k=[];} else { var j=st.k.indexOf(k); if(j>=0){st.k.splice(j,1);} else {st.k.push(k);} }
    writeHash(); render(); return; }
});
window.addEventListener("hashchange",function(){
  var n=readHash(), reload=n.w!==st.w; st=n; if(reload){data=null;} render(); if(reload){load();}
});
writeHash(); render(); load();
setInterval(load,60000);
})();
"""
