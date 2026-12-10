"""The page code that gets a fresh Reader write token after a restart.

Each Reader run mints a new write token, and the Reader restarts itself when its code changes, so a
page opened before a restart holds a dead token. `refreshTokenFrom` asks the Reader for its main
page ("/", the request a reload makes), reads the token out of it and hands it to `ok`.

Two ways to wait:
- With no `opts` (the Reader's main page): "/" is asked every 3 s, 7 times in all (about 18 s), then
  `bad` runs. Tests may set window.__tokenTries and window.__tokenGapMs to shorten that.
- With `opts` (a page that must outlast a slow restart): "/" is asked with a growing gap (3 s,
  times 1.5 each time, at most 15 s) until `opts.untilMs` (an absolute Date.now() time) passes,
  and is asked again at once when the tab becomes visible or the browser goes back online.
  Tests may set window.__tokenGapMs and window.__tokenMaxGapMs to shorten the gaps.

Used by the Reader's main page (render_orchdoc_reader.py, `refreshToken`). Every page that
refreshes its token emits this same text; change it here only.

  refreshTokenFrom(cur, getPage, stale, ok, bad, opts)
    cur      the token the page holds now; used at once if it is set and differs from `stale`
    getPage  a function returning a Promise of the text of "/"
    opts     optional {untilMs}: wait until that time instead of 7 tries
"""

TOKEN_REFRESH_JS = r"""
function readTokenFromHtml(h){
  var m=/var NOTE_TOKEN=("(?:[^"\\]|\\.)*");/.exec(h||"");
  if(!m){ return ""; }
  try{ var t=JSON.parse(m[1]); return typeof t==="string"?t:""; }catch(e){ return ""; }
}
function refreshTokenFrom(cur,getPage,stale,ok,bad,opts){
  if(typeof cur==="string"&&cur&&cur!==stale){ ok(cur); return; }
  var left=window.__tokenTries||7, gap=window.__tokenGapMs||3000;
  if(!opts){
    var ask0=function(){
      getPage().then(function(h){ var t=readTokenFromHtml(h); if(t){ ok(t); } else{ again0(); } },
                     function(){ again0(); });
    };
    var again0=function(){ if(--left<=0){ bad(); return; } setTimeout(ask0,gap); };
    ask0();
    return;
  }
  var maxGap=window.__tokenMaxGapMs||15000, until=opts.untilMs, done=false, busy=false, timer=null;
  function finish(f,v){
    if(done){ return; } done=true; clearTimeout(timer);
    document.removeEventListener("visibilitychange",onVis); window.removeEventListener("online",now);
    f(v);
  }
  function ask(){
    timer=null; if(done||busy){ return; } busy=true;
    getPage().then(function(h){ busy=false; var t=readTokenFromHtml(h); if(t){ finish(ok,t); } else{ again(); } },
                   function(){ busy=false; again(); });
  }
  function again(){
    if(done){ return; }
    var wait=Math.min(gap,until-Date.now());
    if(wait<=0){ finish(bad); return; }
    timer=setTimeout(ask,wait); gap=Math.min(gap*1.5,maxGap);
  }
  function now(){ if(done||busy){ return; } clearTimeout(timer); ask(); }
  function onVis(){ if(document.visibilityState==="visible"){ now(); } }
  document.addEventListener("visibilitychange",onVis); window.addEventListener("online",now);
  ask();
}
"""
