# render_orchdoc_reader part "css": lines moved unchanged from render_orchdoc_reader.py, run there by _include("css"); not importable alone.


LIGHT_VARS = """
  --bg:#f4f3f0; --panel:#fff; --ink:#1b1b1d; --mut:#6d6c68; --faint:#95948e;
  --line:#e5e2db; --line2:#efedE8; --wash:#faf9f6;
  --gold:#8a8f98; --goldink:#7c6229;
  --open:#bf5346; --openbg:#fbeceA; --openline:#f0cdc7;
  --done:#2d7b53; --donebg:#e9f4ee;
  --hold:#8d6a15; --holdbg:#fcf3dd;
  --info:#4a6f95; --infobg:#ecf1f7;
  /* live work that is NOT actionable now - apart from OPEN's red, PAUSED's amber, DONE's green */
  --blocked:#6b5b95; --blockedbg:#f0edf7; --blockedline:#d6cfe6;
  --prog:#1b6969; --progbg:#e2f2f3;
  --err:#a33; --sel:#f2ead8;
  --donetext:#95948e;
  --ddmark:#8a6a00; --ddopt:#0b0b0c; 
  --pnote:var(--ink); --pnotebg:#FFEBAD; 
  --shadow:0 1px 2px rgba(25,22,15,.05),0 8px 22px rgba(25,22,15,.055)"""

DARK_VARS = """
  --bg:#2d1c1c; --panel:#3a2727; --ink:#c2bcb5; --mut:#bbb9b7; --faint:#95938d;
  --line:#503838; --line2:#3b2828; --wash:#382626;
  --gold:#8a8f98; --goldink:#e2c68f;
  --open:#e78a80; --openbg:#5a2a24; --openline:#864138;
  --done:#6cc292; --donebg:#1c3b30;
  --hold:#e2bd6c; --holdbg:#463612;
  --info:#8fb3d9; --infobg:#22344a;
  --blocked:#a898cf; --blockedbg:#2f2740; --blockedline:#4a3f63;
  --prog:#51cdcd; --progbg:#123f3f;
  --err:#e88; --sel:#4e3a22;
  --donetext:#6B5050;
  --ddmark:#FFD800; --ddopt:#dcd8d3;  
  --pnote:#FFEBAD; --pnotebg:transparent;  
  --shadow:0 1px 2px rgba(0,0,0,.45),0 8px 22px rgba(0,0,0,.3)"""

CSS = (
    ":root{color-scheme:light dark;" + LIGHT_VARS + "}\n"
    "@media(prefers-color-scheme:dark){:root:not([data-theme=\"light\"]){" + DARK_VARS + "}}\n"
    ":root[data-theme=\"dark\"]{" + DARK_VARS + "}\n"
    ":root[data-theme=\"light\"]{color-scheme:light}\n"
    ":root[data-theme=\"dark\"]{color-scheme:dark}\n"
    + FS_CSS
) + r"""

:root{--measure:82ch}
*{box-sizing:border-box}
html,body{height:100%}

body{margin:0;background:var(--bg);color:var(--ink);
  font:.875rem/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  -webkit-font-smoothing:antialiased;display:flex;flex-direction:column}
a{color:var(--goldink)}

code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.88em;
  background:var(--wash);border:1px solid var(--line2);border-radius:4px;padding:.05em .32em;
  overflow-wrap:anywhere}
pre{background:var(--wash);border:1px solid var(--line);border-radius:8px;padding:.7rem .85rem;
  overflow-x:auto}
pre code{background:none;border:0;padding:0;font-size:.85em;overflow-wrap:normal}

/* ---- shell ---- */
.top{position:sticky;top:0;z-index:40;flex:0 0 auto;display:flex;gap:.6rem;align-items:center;
  padding:.5rem .8rem;background:var(--panel);border-bottom:1px solid var(--line);
  box-shadow:var(--shadow);flex-wrap:wrap}
.brand{font-weight:700;letter-spacing:-.01em;white-space:nowrap}
.brand b{color:var(--goldink)}
.grow{flex:1 1 8rem}
#q{width:100%;padding:.42rem .6rem;border:1px solid var(--line);border-radius:7px;
  background:var(--bg);color:var(--ink);font:inherit}
#q:focus{outline:2px solid var(--gold);outline-offset:1px}
.themer,.scope,.sizer{display:flex;gap:.2rem;align-items:center}

.szbtn{font-weight:700;line-height:1;padding:.2rem .42rem;min-width:1.5rem}
.szbtn.z0{font-size:.62em} .szbtn.z1{font-size:.78em} .szbtn.z2{font-size:.95em}
.szbtn.z3{font-size:1.12em} .szbtn.z4{font-size:1.3em}
.tlab{color:var(--faint);font-size:.75rem;text-transform:uppercase;letter-spacing:.06em}
.tbtn{font:inherit;font-size:.78rem;padding:.24rem .5rem;border:1px solid var(--line);
  background:var(--bg);color:var(--mut);border-radius:6px;cursor:pointer}
.tbtn[aria-pressed="true"]{background:var(--gold);border-color:var(--gold);color:#241d0c;
  font-weight:650}

.app{display:grid;grid-template-columns:13.5rem 20rem 1fr;flex:1 1 0;min-height:0;
  grid-template-rows:minmax(0,1fr)}

@media(max-width:1100px){.app{grid-template-columns:11rem 17rem 1fr}}

.rail{overflow-y:auto;border-right:1px solid var(--line);background:var(--panel)}
.rail-docs{padding:.5rem}
.pane{--pane-pt:1.1rem;overflow-y:auto;padding:var(--pane-pt) 1.4rem 6rem;background:var(--bg)}

/* ---- doc rail ---- */
.dbtn{display:flex;align-items:center;gap:.5rem;width:100%;text-align:left;font:inherit;
  padding:.4rem .5rem;border:0;border-radius:7px;background:none;color:var(--ink);
  cursor:pointer}
.dbtn:hover{background:var(--wash)}
.dbtn[aria-current="true"]{background:var(--sel);font-weight:650}
.dbtn .nm{flex:1}
.badge{min-width:1.35rem;text-align:center;font-size:.72rem;font-weight:700;
  padding:.08rem .34rem;border-radius:999px;background:var(--openbg);color:var(--open);
  border:1px solid var(--openline)}
.badge.zero{background:var(--wash);color:var(--faint);border-color:var(--line)}
.badge.warn{background:var(--holdbg);color:var(--hold);border-color:var(--hold)}
.railhead{font-size:.7rem;text-transform:uppercase;letter-spacing:.08em;color:var(--faint);
  padding:.5rem .5rem .25rem;font-weight:700}

/* ---- entry rail ---- */

.rail-mid{display:flex;flex-direction:column;min-height:0}
.rail-entries{padding:.35rem .4rem 4rem;flex:1;overflow-y:auto}
.sec{font-size:.7rem;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);
  font-weight:700;padding:.7rem .45rem .2rem;position:sticky;top:0;background:var(--panel);
  z-index:2}
.ebtn{display:flex;gap:.45rem;align-items:baseline;width:100%;text-align:left;font:inherit;
  padding:.3rem .45rem;border:0;border-left:2px solid transparent;border-radius:0 6px 6px 0;
  background:none;color:var(--ink);cursor:pointer;line-height:1.35}
/* each row has a layer of its own (see `.entry,.ebtn` below); the z-index keeps the next row off a focused row's outline */
.ebtn:focus-visible{z-index:1}
.ebtn:hover{background:var(--wash)}
.ebtn.cur{background:var(--sel);border-left-color:var(--gold)}
.eid{font-weight:700;font-size:.78rem;font-family:ui-monospace,Menlo,Consolas,monospace;
  white-space:nowrap;color:var(--mut)}
.ebtn.cur .eid{color:var(--goldink)}
.etitle{flex:1;font-size:.82rem;color:var(--mut);overflow:hidden;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.ebtn.cur .etitle{color:var(--ink)}
.dot{width:.5rem;height:.5rem;border-radius:50%;flex:none;align-self:center;
  background:var(--faint)}
.dot.open{background:var(--open)} .dot.done{background:var(--done)}
.dot.hold{background:var(--hold)} .dot.info{background:var(--info)}
.dot.blocked{background:var(--blocked)}
.dot.prog{background:var(--prog)}
.dot.unk{background:var(--faint);opacity:.5}
.pin{font-size:.62rem;font-weight:800;color:var(--open);letter-spacing:.04em}
#cross .etitle{display:block;-webkit-line-clamp:unset;overflow:visible}

#tbox .xdiv,#tbox .xnone,#cross .xdiv,#cross .xnone{font-size:.72rem;color:var(--mut);
  padding:.35rem .45rem;background:var(--wash)}
#tbox .xdiv,#cross .xdiv{border-top:1px solid var(--line);border-bottom:1px solid var(--line);margin:.3rem 0}
#tbox{max-height:46vh;overflow:auto;border-bottom:1px solid var(--line)}
#tbox .etitle{display:block;-webkit-line-clamp:unset;overflow:visible}
#tbox .snip mark,#cross .snip mark{background:var(--gold);color:inherit;border-radius:2px}
.ebtn.donetoday .etitle,.ebtn.donetoday .eid{color:var(--faint);opacity:.7}
.today-acts{display:flex;gap:.5rem;margin:.2rem 0 .8rem}

.today-strip{margin:0 0 1.1rem;padding:.55rem .7rem;border:1px solid var(--gold);
  border-radius:8px;background:var(--panel)}
.ts-head{font-weight:700;font-size:.82rem;letter-spacing:.03em;margin:0 0 .35rem}
.ts-head .cnt{font-weight:400;color:var(--faint)}
.ts-row{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;padding:.2rem 0;
  border-top:1px solid var(--line);font-size:.86rem}
.ts-row.done .ts-title{color:var(--faint);text-decoration:line-through}
.ts-title{flex:1 1 14rem;min-width:0}
.ts-row .today-acts{margin:0}
.hdr-acts{display:inline-flex;flex-wrap:wrap;justify-content:flex-end;gap:.4rem;align-items:center;margin-left:auto;max-width:100%}
.dt-btn.on{background:var(--gold);color:#241d0c;border-color:var(--gold)}
.prio-sel{font:inherit;font-size:.78rem;color:var(--ink);background:var(--panel);
  border:1px solid var(--line);border-radius:6px;padding:.1rem .3rem}
.mk-confirm{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.35rem 0 .5rem;
  padding:.5rem .7rem;border:1px solid var(--gold);border-radius:8px;background:var(--panel);
  font-size:.84rem}
.mk-confirm input[type=text]{flex:1 1 16rem;min-width:0;font:inherit;font-size:.84rem;
  color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;
  padding:.3rem .5rem}
.mk-undo{margin:.35rem 0 .5rem;padding:.35rem .7rem;border:1px solid var(--line);
  border-radius:8px;background:var(--panel);font-size:.82rem;color:var(--mut)}
.mk-undo .nbtn{margin-left:.4rem}
.mk-override{margin:.35rem 0 .5rem;padding:.55rem .75rem;border:1px solid #c0563f;
  border-radius:8px;background:var(--panel);font-size:.84rem}
.mk-override .mk-why{margin:0 0 .45rem;color:var(--ink)}
.mk-override .mk-open{margin:0 0 .45rem 1.1rem;padding:0;color:var(--mut)}
.mk-override .mk-row{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:.3rem 0}
.mk-override .nbtn[disabled]{opacity:.45;cursor:not-allowed}
.tag.prio-a{background:var(--gold);color:#241d0c;border-color:var(--gold)}
.tag.prio-d{text-decoration:line-through}
.today-add{display:flex;flex-wrap:wrap;gap:.5rem;align-items:center;margin:0 0 1.2rem;
  padding:.7rem;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.today-add input[type=text]{flex:1 1 18rem;min-width:0}
.today-add input,.today-add select{font:inherit;font-size:.86rem;color:var(--ink);
  background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:.35rem .5rem}
.today-add input[type=number]{width:5rem}
.today-say{flex-basis:100%;font-size:.8rem;color:var(--mut)}
.today-say:empty{display:none}
.snip{display:block;font-size:.74rem;color:var(--faint);margin-top:.1rem}

.star{flex:none;align-self:baseline;font-size:.9rem;line-height:1;cursor:pointer;
  color:var(--faint);opacity:0;padding:0 .1rem;user-select:none}
.ebtn:hover .star,.star:focus-visible{opacity:1}
.star.on{opacity:1;color:var(--gold)}
.star:hover{color:var(--gold)}

.docins{position:sticky;top:calc(-1 * var(--pane-pt));z-index:7;background:var(--bg);
  margin:0 0 .8rem;padding:.55rem 0;border-bottom:1px solid var(--line)}
.docins-row{display:flex;gap:.5rem;align-items:flex-start}
.docins textarea{flex:1;min-width:0;font:inherit;font-size:.86rem;line-height:1.4;
  color:var(--ink);background:var(--panel);border:1px solid var(--line);border-radius:6px;
  padding:.35rem .55rem;height:2.1rem;resize:none}
.docins.open textarea{height:6.5rem;resize:vertical}
.docins .nbtn{margin:0;white-space:nowrap;align-self:flex-start;padding:.45rem .7rem}
.docins-say{font-size:.8rem;color:var(--mut);margin:.35rem 0 0}
.docins-say:empty{display:none}
.docins-say a{color:var(--goldink)}


@property --docins-h{syntax:"<length>";inherits:false;initial-value:0px}

.entry,.ebtn{position:relative}
.entry{scroll-margin-top:calc(var(--docins-h,0rem) + 1rem);margin:0 0 2.6rem;padding:0 0 2.2rem;
  border-bottom:1px solid var(--line2);max-width:62rem}

.entry:last-of-type{border-bottom:0;margin-bottom:1rem}
.entry h2.et{font-size:1.06rem;margin:.2rem 0 .5rem;line-height:1.35;
  display:flex;gap:.5rem;align-items:baseline;flex-wrap:wrap}
.entry h2.et .eid{font-size:.95rem;color:var(--goldink)}
/* The pills are the entry's metadata, not its first paragraph. Separate them from the body. */
.meta{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center;margin:0 0 1.05rem}
.tag{font-size:.7rem;font-weight:700;letter-spacing:.03em;padding:.1rem .42rem;
  border-radius:999px;border:1px solid var(--line);color:var(--mut);background:var(--wash)}
.tag.open{background:var(--openbg);color:var(--open);border-color:var(--openline)}
.tag.done{background:var(--donebg);color:var(--done);border-color:var(--done)}
.tag.hold{background:var(--holdbg);color:var(--hold);border-color:var(--hold)}
.tag.info{background:var(--infobg);color:var(--info);border-color:var(--info)}
.tag.blocked{background:var(--blockedbg);color:var(--blocked);border-color:var(--blockedline)}
.tag.prog{background:var(--progbg);color:var(--prog);border-color:var(--prog)}
.tag.plate{background:var(--gold);color:#241d0c;border-color:var(--gold)}

.tag.pnow{background:var(--gold);color:#241d0c;border-color:var(--gold)}
.tag.pwhy{opacity:.7;font-weight:400;letter-spacing:0}
.tag.lv-critical{background:#b3261e;color:#fff;border-color:#b3261e}
.tag.lv-high{background:#c26a00;color:#fff;border-color:#c26a00}
.tag.lv-prop{background:transparent;border-style:dashed;font-weight:400;letter-spacing:0}
.tag.lv-prop.lv-critical{color:#e8645c;border-color:#b3261e}
.tag.lv-prop.lv-high{color:#e39a45;border-color:#c26a00}
.tag.lv-prop.lv-now{color:var(--gold)}
.plv{font-size:.7em;font-weight:700;margin-left:.3em;padding:0 .3em;border-radius:3px;color:#fff}
.plv.lv-now{background:var(--gold);color:#241d0c}
.plv.lv-critical{background:#b3261e}.plv.lv-high{background:#c26a00}
.plv.lv-prop{background:transparent;border:1px dashed currentColor}
.plv.lv-prop.lv-critical{color:#e8645c}.plv.lv-prop.lv-high{color:#e39a45}
.psort{margin:.4em 0 .7em;font-size:.85em;opacity:.85}

.legend{display:flex;gap:.4rem;flex-wrap:wrap;align-items:center;margin:0 0 1.1rem;max-width:62rem}
.legend .tag{cursor:help}
.legend .lg-sep{width:1px;align-self:stretch;background:var(--line);margin:0 .15rem}
/* The label is NOT a `.tlab`: a phone hides every `.tlab` (it is the header's "Text" and
   "Theme"), and `--faint` is 2.74:1 on the light page. `--mut` is 4.74:1 there, 8.29:1 on dark. */
.legend .lg-lab{color:var(--mut);font-size:.75rem;font-weight:600;text-transform:uppercase;
  letter-spacing:.06em;margin-right:.2rem}
.legend+.grouphead{margin-top:1rem}

.md{font-size:.9rem;line-height:1.6;color:var(--mut)}

.lazy-note{font-style:italic;opacity:.75}

.lazy-note .lz-open{font-style:normal}

.md strong,.md b{color:var(--ink)}

.md>p,.md>ul,.md>ol,.md>blockquote,.md>h3,.md>h4,.md>h5,.md>h6,.md>details,.md>.cmt{
  max-width:var(--measure)}
.md>:first-child{margin-top:0}
.md>:last-child{margin-bottom:0}
/* A heading belongs to what FOLLOWS it, so the space above is much larger than the space
   below - that asymmetry is what makes a heading read as a boundary rather than a bold line. */
.md h3,.md h4,.md h5,.md h6{font-size:.94rem;margin:1.7em 0 .5em;line-height:1.35;
  color:var(--ink)}
.md p{margin:1.42em 0}
.md ul,.md ol{margin:1.42em 0;padding-left:1.35em}

.md li{margin:0.75em 0}
/* A nested list is one thought, so it stays tighter than the gap between its parents. */
.md li>ul,.md li>ol{margin:0.675em 0}
.md li.task{list-style:none;margin-left:-1.35em}

.md li.task.on{color:var(--donetext)}
/* The check glyph goes with the line it belongs to. Left on `--done` green it becomes the
   loudest thing on a row whose whole point is to be quiet. */
.md li.task.on .box{color:var(--donetext)}

.md li.task.on strong,.md li.task.on b,.md li.task.on em,.md li.task.on i,
.md li.task.on code,.md li.task.on a,.md li.task.on del,.md li.task.on span{
  color:var(--donetext)}
/* The chip's border and the link's underline carry as much weight as their text. */
.md li.task.on code{border-color:var(--donetext);background:none}
.md li.task.on a{border-bottom-color:var(--donetext)}

.md li.task.on{opacity:.9}
.md .box{font-weight:700;color:var(--done)}
.md li.task.off .box{color:var(--faint)}
.md blockquote{margin:1.15em 0;padding:.35em 0 .35em 1em;border-left:3px solid var(--gold);
  color:var(--mut)}
/* Struck text is the other thing this pane already dimmed to mean 'finished'. */
.md del{color:var(--donetext)}
.md hr{border:0;border-top:1px solid var(--line);margin:1.9em 0}
.md pre{margin:1.05em 0}
.tw{overflow-x:auto;margin:1.15em 0}
.md table{border-collapse:collapse;font-size:.84rem;min-width:100%}
.md th,.md td{border:1px solid var(--line);padding:.42rem .6rem;text-align:left;
  vertical-align:top}
.md th{background:var(--wash)}
.md details{margin:1.05em 0;padding:.55em .8em;background:var(--wash);
  border:1px solid var(--line);border-radius:7px}
.md summary{cursor:pointer;font-weight:650}
.md a.shot{display:block;margin:1em 0;max-width:var(--measure);line-height:0}
.md a.shot img{max-width:100%;max-height:34rem;width:auto;border:1px solid var(--line);
  border-radius:8px;background:var(--wash);display:block}
.md a.shot:hover img{border-color:var(--gold,var(--line2))}
.md img{max-width:100%}
/* A path that did not resolve stays VISIBLE, with the reason attached. */
.md .noimg{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.78rem;
  color:var(--mut);word-break:break-word}
.md .noimg-why{color:var(--faint);font-style:italic;margin-left:.45rem}
.md .audio-embed{display:block;margin:.4rem 0}
.md .audio-embed audio{display:block;width:100%;max-width:520px}
.md .audio-name{display:block;font-family:ui-monospace,Menlo,Consolas,monospace;
  font-size:.75rem;color:var(--mut);word-break:break-all}

.md details.pics{border-left:3px solid var(--gold);border-radius:0 8px 8px 0;padding:0}
.md details.pics>summary{padding:.55em .8em;font-weight:400;list-style:none;user-select:none}
.md details.pics>summary::-webkit-details-marker{display:none}
.md details.pics>summary::before{content:"\25b8 ";display:inline-block;transition:transform .12s}
.md details.pics[open]>summary::before{transform:rotate(90deg)}
.md .pics-hint{color:var(--faint);font-size:.78rem;margin-left:.6em}
.md details.pics[open] .pics-hint{display:none}
.md .pics-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,11rem),1fr));
  gap:.8rem;padding:.2em .8em .9em;align-items:start}
.md .pics-grid figure{margin:0}
.md .pics-grid a.shot{margin:0}
.md .pics-grid figcaption{font-size:.8rem;color:var(--mut);margin:.35em 0 0;line-height:1.4}
.md .cmt{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.72rem;
  color:var(--faint);opacity:.75;margin:.9em 0;word-break:break-word}

.notes{margin:0 0 1.25rem;max-width:var(--measure)}
/* An entry with no notes yet still needs somewhere for "Add a note" to appear - but only
   once the page knows it can actually save one. */
.notes.empty:not(.live){display:none}
.note{border-left:3px solid var(--gold);background:var(--sel);border-radius:0 8px 8px 0;
  padding:.65em .9em;margin:0 0 .6em}
.note[data-dup]{display:none}
.note-h{display:flex;gap:.5rem;align-items:baseline;flex-wrap:wrap;font-size:.72rem;
  font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:var(--goldink);
  margin:0 0 .35em}
.note-when{font-weight:400;letter-spacing:0;text-transform:none;color:var(--mut)}
.note-b{font-size:.9rem;line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere}
.note-img{display:block;margin:.4em 0}
.note-img img{max-width:100%;max-height:22rem;border:1px solid var(--line);border-radius:6px}
.note-acts{display:flex;gap:.35rem;flex-wrap:wrap;margin:.55em 0 0}

.notes.live{display:contents}
.notes.live>*{max-width:var(--measure)}
.notes.live>[data-note-tools]{position:sticky;top:var(--docins-h,0rem);z-index:6;background:var(--bg);
  margin:0 0 1.25rem;padding:.4rem 0}
.nbtn{font:inherit;font-size:.74rem;padding:.25rem .55rem;border:1px solid var(--line);
  background:var(--panel);color:var(--mut);border-radius:6px;cursor:pointer}
.nbtn:hover{background:var(--wash);color:var(--ink)}
.nbtn.primary{background:var(--gold);border-color:var(--gold);color:#241d0c;font-weight:650}
.nbtn.danger{color:var(--open);border-color:var(--openline)}
.nbtn[disabled]{opacity:.55;cursor:default}

.box-ins{display:block;margin:.35rem 0 .5rem}
.box-ins textarea{width:100%;min-height:4rem;box-sizing:border-box}
.sub-instruct{opacity:.85}
.subap .nbtn,.subdo .nbtn{margin-left:.5rem;padding:.1rem .45rem;font-size:.68rem;vertical-align:baseline}

.nbtn.mk-wait{opacity:1;background:var(--line);color:var(--mut);border-color:var(--line);
  filter:grayscale(1)}
@media (max-width:600px){
  .subap .nbtn,.subdo .nbtn{padding:.1rem .35rem;font-size:.64rem;margin-left:.3rem}
  .note-acts .nbtn[data-approve-all]{font-size:.68rem;padding:.2rem .4rem}
}
.note-edit{margin:0 0 .6em}
.note-edit textarea{width:100%;min-height:5em;font:inherit;font-size:.9rem;line-height:1.6;
  padding:.55em .75em;border:1px solid var(--line);border-radius:8px;background:var(--panel);
  color:var(--ink);resize:vertical}
.note-edit textarea:focus{outline:2px solid var(--gold);outline-offset:1px}
.note-hint{color:var(--faint);font-size:.75rem;margin:.4em 0 0}

.notes.live>.note-edit{position:sticky;top:calc(var(--docins-h,0rem) - var(--pane-pt,0rem));z-index:8;background:var(--bg);
  max-height:min(13rem,36vh);overflow-y:auto;padding-top:.35rem;
  box-shadow:0 4px 10px rgba(0,0,0,.12)}
.notes.live>.note-edit.instruct{background:var(--openbg)}
.notes.live>.note-edit textarea{min-height:3.2em;max-height:7rem}
/* Only the editor's own hint (a direct child). The receipt after a send reuses this class and
   its "It is on main" / "being saved to GitHub" lines are .note-hint too; those must show. */
.notes.live>.note-edit>.note-hint{display:none}

.note-err{margin:.5em 0 0;padding:.55em .75em;border:1px solid var(--open);
  background:var(--openbg);color:var(--open);border-radius:7px;font-size:.8rem}
.note-ok{margin:.5em 0 0;color:var(--done);font-size:.8rem;font-weight:650}

.note-restored{margin:0 0 .4em;padding:.4em .7em;border-left:3px solid var(--gold);
  background:var(--wash);color:var(--ink);font-size:.78rem;border-radius:0 6px 6px 0}
.note-edit .ehead{font-size:.72rem;font-weight:800;letter-spacing:.05em;
  text-transform:uppercase;color:var(--goldink);margin:0 0 .35em}
#draft-bar{position:fixed;right:1rem;bottom:1rem;z-index:60;
  max-width:min(26rem,calc(100vw - 2rem));background:var(--panel);color:var(--ink);
  border:1px solid var(--gold);border-left:4px solid var(--gold);border-radius:8px;
  padding:.6rem .8rem;box-shadow:0 6px 24px rgba(0,0,0,.18);font-size:.8rem}
#draft-bar[hidden]{display:none}
#draft-bar .dh{font-weight:750;margin:0 0 .3rem}
#draft-bar .di{display:flex;align-items:center;gap:.4rem;flex-wrap:wrap;margin:.3rem 0}
#draft-bar .dl{flex:1 1 12rem}
#draft-bar .dt{color:var(--mut)}
#draft-bar .dg{flex:1 1 100%;color:var(--open)}
#draft-bar textarea{flex:1 1 100%;min-height:4em;font:inherit;font-size:.8rem;
  border:1px solid var(--line);border-radius:6px;background:var(--wash);color:var(--ink)}

details.attest,details.note-fold{margin:.2rem 0}
details.attest>summary,details.note-fold>summary{cursor:pointer;font-size:.82rem;
  color:var(--dim);list-style:none;padding:.15rem 0;user-select:none}
details.attest>summary::-webkit-details-marker,
details.note-fold>summary::-webkit-details-marker{display:none}
details.attest>summary::before,details.note-fold>summary::before{content:"\25b8 ";
  display:inline-block;transition:transform .12s}
details.attest[open]>summary::before,
details.note-fold[open]>summary::before{transform:rotate(90deg)}
details.attest>summary:hover,details.note-fold>summary:hover{color:var(--fg)}

details.note-fold>summary.note-h{font-size:.72rem;color:var(--goldink);padding:0;margin:0;
  user-select:auto}
details.note-fold>summary.note-h::before{content:none}
details.note-fold[open]>summary.note-h{margin:0 0 .35em}
.note-caret{margin-left:auto;color:var(--dim);font-size:.95rem;line-height:1;
  display:inline-block;transition:transform .12s}
details.note-fold[open] .note-caret{transform:rotate(90deg)}
details.note-fold>summary.note-h:hover .note-caret{color:var(--fg)}

.note.instruct{border-left:3px solid var(--open);border:1px solid var(--openline);
  border-left:3px solid var(--open);background:var(--openbg)}
.note.instruct .note-who{color:var(--open)}

.note-id{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  
  font-size:1.64em;font-weight:700;letter-spacing:.02em;opacity:1;
  white-space:nowrap;margin-right:.55em;padding:.05em .4em;border-radius:4px;
  border:1px solid currentColor}
.note.instruct .note-id{color:var(--open)}

.note-ack{font-weight:700;letter-spacing:0;text-transform:none;font-size:.7rem}
.note-ack.hit{color:var(--done)}
.note-ack.wait{color:var(--open);font-weight:650}
.note-rec{color:var(--done);font-weight:700;font-size:.7rem;letter-spacing:0;text-transform:none}
/* The button that opens it. Outlined in the loud colour at rest and filled on hover, so
   it reads as the consequential one next to the quiet "Add a note". */
.nbtn.act{color:var(--open);border-color:var(--open);font-weight:650}
.nbtn.act:hover{background:var(--open);border-color:var(--open);color:var(--panel)}
.note-edit.instruct{border:1px solid var(--openline);border-left:3px solid var(--open);
  background:var(--openbg);border-radius:0 8px 8px 0;padding:.65em .9em}
.note-edit.instruct textarea{background:var(--panel)}
.note-edit.instruct textarea:focus{outline:2px solid var(--open)}
.note-edit .ihead{font-size:.72rem;font-weight:800;letter-spacing:.05em;
  text-transform:uppercase;color:var(--open);margin:0 0 .35em}
/* What ACTUALLY happened, after the save - and only what is TRUE at that moment. The
   server writes a line to a document; it does not notify anybody, and it must not say it
   did. What it can honestly report is that the line is there and nobody has acknowledged
   it yet, plus where the acknowledgement will show up when it comes. */

.xref{white-space:nowrap}
a.xref{color:var(--goldink);text-decoration:none;border-bottom:1px solid var(--gold);
  border-radius:3px;padding:0 .12em}
a.xref:hover,a.xref:focus{background:var(--sel);outline:none}
a.xref code{color:var(--goldink);border-color:var(--gold)}
.md a.xref-archived{color:var(--done);border-bottom:1px dashed var(--done);
  background:var(--donebg)}
.md a.xref-archived code{color:var(--done);border-color:var(--done)}
.md a.xref-archived:after{content:"\2713";font-size:.68em;font-weight:800;
  vertical-align:super;color:var(--done)}
.md span.xref-blind{color:var(--hold);background:var(--holdbg);
  border-bottom:1px dashed var(--hold);border-radius:3px;padding:0 .12em;cursor:help}
.md span.xref-blind:after{content:"?";font-size:.72em;font-weight:800;vertical-align:super}
.md span.xref-dead{color:var(--mut);border-bottom:1px dotted var(--faint);cursor:help}
.md span.xref-dead:after{content:"\2717";font-size:.68em;font-weight:800;
  vertical-align:super;color:var(--faint)}

.sec.rulesec{text-transform:none}
.grouphead{margin:3.2rem 0 1.3rem;padding-bottom:.35rem;border-bottom:2px solid var(--gold);
  font-size:.95rem;letter-spacing:.02em}
.grouphead:first-child{margin-top:.2rem}
.grouphead .cnt{color:var(--faint);font-weight:400;font-size:.82rem}

.note{border:1px solid var(--hold);background:var(--holdbg);color:var(--hold);
  border-radius:8px;padding:.6rem .8rem;margin:0 0 1rem;font-size:.85rem;max-width:62rem}
.note b{color:var(--hold)}
.empty{color:var(--faint);padding:2rem 0;font-size:.9rem}
.hint{color:var(--faint);font-size:.78rem;margin:.1rem 0 1rem}

/* ---- filters ---- */
.filters{display:flex;gap:.25rem;flex-wrap:wrap;padding:.45rem .4rem;
  border-bottom:1px solid var(--line);position:sticky;top:0;background:var(--panel);z-index:3}
.fbtn{font:inherit;font-size:.73rem;padding:.2rem .45rem;border:1px solid var(--line);
  background:var(--bg);color:var(--mut);border-radius:999px;cursor:pointer}
.fbtn[aria-pressed="true"]{background:var(--gold);border-color:var(--gold);color:#241d0c;
  font-weight:700}
#prio{font:inherit;font-size:.73rem;padding:.2rem .3rem;border:1px solid var(--line);
  border-radius:6px;background:var(--bg);color:var(--mut);max-width:8.5rem}
#prio:not(:has(option[value=""]:checked)){background:var(--gold);border-color:var(--gold);color:#241d0c;
  font-weight:700}
.count{padding:.3rem .5rem;font-size:.72rem;color:var(--faint);border-bottom:1px solid var(--line)}

/* filters HIDE, they never remove - see the module docstring */
.hid{display:none !important}
#pane>.later,#rail-entries>.later{display:none !important}

.lbtn{display:flex;gap:.45rem;align-items:baseline;width:100%;text-align:left;font:inherit;
  font-size:.8rem;font-weight:700;padding:.4rem .5rem;margin:.35rem 0 .15rem;
  border:1px solid var(--line);border-left:3px solid var(--gold);border-radius:0 6px 6px 0;
  background:var(--wash);color:var(--goldink);cursor:pointer}
.lbtn:hover{background:var(--sel)}
.lbtn .cnt{margin-left:auto;color:var(--faint);font-weight:400;font-size:.72rem}
details.links{margin:0 0 2.2rem;padding:.55rem .9rem;border:1px solid var(--line);
  border-left:3px solid var(--gold);border-radius:0 8px 8px 0;background:var(--panel);
  max-width:62rem}
details.links>summary{cursor:pointer;font-weight:750;color:var(--goldink);font-size:.95rem}
details.links>summary .lsub{font-weight:400;color:var(--mut)}
details.links>summary .cnt{font-weight:400;color:var(--faint);font-size:.78rem}
details.links[open]>summary{margin:0 0 .8rem}
a.flink{color:var(--goldink);text-decoration:none;border-bottom:1px solid var(--gold)}
a.flink:hover{background:var(--sel)}
a.flink code{color:var(--goldink);border-color:var(--gold)}
.cpw{display:inline}
.cpbtn{font:inherit;font-size:.66rem;font-weight:700;letter-spacing:.03em;margin:0 0 0 .3em;
  padding:.02em .38em;border:1px solid var(--line);border-radius:4px;background:var(--panel);
  color:var(--mut);cursor:pointer;vertical-align:.08em}
.cpbtn:hover{border-color:var(--gold);color:var(--ink)}

.cpw.fcopy{display:block;margin:1.05em 0}
.cpw.fcopy>.cpbtn{display:block;margin:0 0 .3rem auto}
.cpw.fcopy>pre{margin:0}

a.dbtn{text-decoration:none}
.dbtn.rgap{margin-top:.6rem}

/* ---- the read-only file page ---- */
body.filepage{display:block}
body.filepage .top{position:sticky}
body.filepage .brand{text-decoration:none;color:var(--ink)}
.fpath{flex:1 1 12rem;min-width:0}
.fpath code{font-size:.8rem}
.filepane{padding:1.2rem 1.6rem 5rem;overflow:visible}
.fileview{max-width:62rem}
.fileraw{font-size:.95rem;max-width:100%}

.tdir>.tkids{display:none;margin-left:.55rem;border-left:1px solid var(--line)}
.tdir.open>.tkids{display:block}
.tsearching .tdir>.tkids{display:block}
.tog{display:flex;gap:.35rem;align-items:center;width:100%;text-align:left;font:inherit;
  font-size:.78rem;font-weight:650;padding:.28rem .35rem;border:0;background:none;
  color:var(--ink);cursor:pointer}
.tog:hover{background:var(--wash)}
.tog .car{flex:none;width:.7rem;height:.7rem;position:relative}
.tog .car::before{content:"";position:absolute;left:.12rem;top:.14rem;border:.28rem solid transparent;
  border-left-color:var(--mut);border-right-width:0;transition:transform .12s}
.tdir.open>.tog .car::before{transform:rotate(90deg)}
.tname{overflow-wrap:anywhere}
.ndpath{display:block;font-size:.66rem;color:var(--faint);overflow-wrap:anywhere;line-height:1.3}
.ndempty{padding:.4rem .7rem}
.tkids .ebtn{padding-left:.6rem}

.frrow{display:flex;align-items:center;gap:.25rem;flex-wrap:wrap;border-left:3px solid transparent}
.frrow:has(.ebtn.hid){display:none}
.frrow .ebtn{flex:1 1 12rem;width:auto;min-width:0}
.frchk{flex:none;width:1.25rem;height:1.25rem;margin:0 0 0 .2rem;padding:0;border:2px solid var(--mut);
  border-radius:4px;background:none;cursor:pointer;display:inline-flex;align-items:center;
  justify-content:center;font:inherit;font-size:.85rem;font-weight:800;line-height:1;color:#fff}
.frchk:hover:not([disabled]){border-color:var(--ink)}
.frchk[aria-checked="true"]{background:#2e7d32;border-color:#2e7d32}
.frchk[disabled]{opacity:.35;cursor:default}
.frdone{border-left-color:#2e7d32}
.frgrey{color:var(--faint);font-size:.78rem;padding:.3rem .4rem;opacity:.8}
.frgrey .frlab{font-weight:650}
.frrev{font-size:.7rem;margin-right:.4rem}
.frnewer{font-size:.62rem;font-weight:700;color:var(--hold);border:1px solid var(--hold);
  border-radius:999px;padding:0 .35rem}
.frpend{padding:.4rem .7rem;font-size:.78rem}
.kb{flex:none;align-self:center;font-size:.62rem;font-weight:800;letter-spacing:.03em;
  padding:.02rem .3rem;border-radius:4px;border:1px solid var(--line);color:var(--mut);
  background:var(--wash)}
.kb.k-draft{color:var(--info);background:var(--infobg);border-color:var(--info)}
.kb.k-rewrite{color:#241d0c;background:var(--gold);border-color:var(--gold)}
.kb.k-log,.kb.k-note{color:var(--faint)}
.sbadge{display:inline-block;margin-left:.35rem;font-size:.6rem;font-weight:700;
  padding:0 .35rem;border:1px solid var(--line);border-radius:999px;color:var(--mut)}
.sbadge.sb-same{border-style:dashed}
.sv-title .kb{font-size:.68rem;vertical-align:.15em}
.ebtn.sub{padding-left:1.35rem}
.shead{margin:.2rem 0 1.1rem;padding-bottom:.35rem;border-bottom:2px solid var(--gold);
  font-size:.95rem;letter-spacing:.02em}
.shead .cnt{color:var(--faint);font-weight:400;font-size:.82rem}
.sintro{max-width:var(--measure);color:var(--mut);font-size:.88rem;line-height:1.6}
.sintro p{margin:0 0 .8em}
.libsync{font-size:.88rem;color:var(--mut);margin:0 0 .8em}
.slink{font:inherit;background:none;border:0;padding:0;color:var(--goldink);cursor:pointer;
  text-align:left;border-bottom:1px solid var(--gold)}
.slink:hover{background:var(--sel)}
.snone{color:var(--faint);font-style:italic}
.slogs{color:var(--mut);font-size:.84rem}

.snote{display:block;font-size:.68rem;line-height:1.35;color:var(--faint);font-style:italic;
  overflow-wrap:anywhere;cursor:pointer}
.snote:hover{color:var(--goldink);text-decoration:underline}
/* Provenance: authored date and model under each name. One short line in a small monospace
   size so the rail's two-line title clamp is untouched; "unknown" is italic and fainter, so it
   never reads as a value. */
.sp-col{flex:1;min-width:0;display:block}
.sidtag{display:block;font-size:.66rem;color:var(--faint);font-family:ui-monospace,Consolas,monospace}
.sp-chip{display:block;font-size:.68rem;line-height:1.35;color:var(--mut);white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis;font-family:ui-monospace,Menlo,Consolas,monospace}
.slink+.sp-chip{margin:.05rem 0 .25rem}
.sp-dot{color:var(--faint)}
.sp-unk{color:var(--faint);font-style:italic;font-family:inherit}

/* ---- SCRIPTS: one file ---- */
.sv{max-width:var(--measure)}
.sv-crumb{font-size:.72rem;text-transform:uppercase;letter-spacing:.07em;color:var(--faint);
  font-weight:700}
.sv-title{font-size:1.15rem;margin:.2rem 0 .35rem;line-height:1.3}
.sv-rel code{font-size:.74rem}
.sp-line{margin:.45rem 0 0;font-size:.82rem;color:var(--mut);line-height:1.5}
.sp-line .sp-date,.sp-line .sp-time,.sp-line .sp-model,.sp-line .sp-by{color:var(--ink);font-weight:600}
.sp-line .sp-unk{font-weight:400}
.sp-src{color:var(--faint)}
.sp-sep{color:var(--faint)}
.se-what .sp-line{margin:.2rem 0 0;font-size:.76rem}
.sv-pair{margin:.6rem 0;font-size:.86rem;color:var(--mut)}
.sv-acts{margin:.9rem 0 1.4rem;align-items:center}
.sv-hint{color:var(--faint);font-size:.8rem}
.sv-compare{margin:0 0 1.4rem}
.sv-cmp-h{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;margin:0 0 .5rem;
  font-size:.86rem}
.se-plus{color:var(--done);font-weight:700}
.se-minus{color:var(--open);font-weight:700}

td .cv-open{margin:.3rem 0 0}
.cv-intro{color:var(--mut);font-size:.86rem;line-height:1.55;margin:.4rem 0 .6rem}
.cv-tools{display:flex;gap:.4rem;flex-wrap:wrap;margin:.3rem 0 1rem}
.cv-hdr{margin:0 0 1rem;font-size:.84rem}
.cv-hdr>summary{cursor:pointer;color:var(--mut);padding:.2rem 0}
.cv-overall{margin:0 0 1.2rem}
.cv-chg{border:1px solid var(--line);border-radius:8px;background:var(--panel);
  padding:.55rem .8rem .7rem;margin:0 0 .9rem}
.cv-chg.cv-stale{border-style:dashed}
.cv-h{font-size:.72rem;font-weight:700;letter-spacing:.05em;text-transform:uppercase;
  color:var(--faint);margin:0 0 .35rem}
.cv-when{text-transform:none;letter-spacing:0;font-weight:400}
.cv-side{display:grid;grid-template-columns:4rem minmax(0,1fr);gap:.5rem;padding:.3rem 0;
  font-size:.92rem;line-height:1.65}
.cv-side+.cv-side{border-top:1px dashed var(--line2)}
.cv-tag{font-size:.64rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;
  padding-top:.3rem}
.cv-a .cv-tag{color:var(--open)}
.cv-b .cv-tag{color:var(--done)}
.cv-t{white-space:pre-wrap;overflow-wrap:anywhere;color:var(--ink)}
.cv del{background:var(--openbg);color:var(--open);text-decoration:line-through;
  box-shadow:inset 0 -2px 0 var(--open)}
.cv ins{background:var(--donebg);color:var(--done);text-decoration:none;font-weight:700;
  box-shadow:inset 0 -2px 0 var(--done)}
.cv-pause .cv-t,.cv-same-l.cv-pause{color:var(--faint);font-style:italic;font-size:.86em}
.cv-same{margin:0 0 .9rem;font-size:.88rem}
.cv-same>summary{cursor:pointer;color:var(--faint);font-size:.76rem;padding:.2rem .5rem;
  background:var(--wash);border-radius:6px}
.cv-same-l{padding:.25rem .6rem;color:var(--mut);line-height:1.6;white-space:pre-wrap;
  overflow-wrap:anywhere}
.cv-why{margin:.55rem 0 0}
.cv-whyl{display:block;font-size:.78rem;font-weight:700;color:var(--goldink);margin:0 0 .2rem}
.cv-hint{font-weight:400;color:var(--faint);font-size:.74rem}
.cv-ta{display:block;width:100%;box-sizing:border-box;font:inherit;font-size:.9rem;
  line-height:1.5;padding:.45rem .6rem;border:1px solid var(--line);border-radius:6px;
  background:var(--bg);color:var(--ink);resize:vertical;min-height:2.8rem}
.cv-ta:focus{outline:2px solid var(--gold);outline-offset:1px}
.cv-ta.cv-dirty{border-color:var(--hold);box-shadow:inset 3px 0 0 var(--hold)}
.cv-row{display:flex;gap:.5rem;align-items:center;flex-wrap:wrap;margin:.3rem 0 0}
.cv-st{font-size:.78rem;color:var(--mut)}
.cv-sh{margin:1.6rem 0 .3rem;font-size:.9rem}

/* ---- SCRIPTS: the editor ----
   Source on the left, the rendered preview (or the changes) on the right. At the reader's
   normal width the pane is the right-hand column only, so "Wide" folds the two rails away. */
body.wide .app{grid-template-columns:minmax(0,1fr)}
body.wide .rail{display:none}
.se{display:flex;flex-direction:column;gap:.7rem}

.se-bar{display:flex;flex-wrap:wrap;gap:.6rem;align-items:center;justify-content:space-between;
  position:sticky;top:calc(-1 * var(--pane-pt));z-index:6;background:var(--bg);
  padding:.6rem 0 .6rem;
  border-bottom:1px solid var(--line)}
.se-what{font-size:.86rem;min-width:0}
.se-dest{color:var(--mut);font-size:.8rem}
.se-btns{display:flex;gap:.4rem;align-items:center;flex-wrap:wrap}
.se-count{color:var(--mut);font-size:.78rem;font-family:ui-monospace,Menlo,Consolas,monospace}
.se-banner{border:1px solid var(--hold);background:var(--holdbg);color:var(--ink);
  border-radius:8px;padding:.55rem .8rem;font-size:.84rem}
.se-banner .nbtn{margin:0 0 0 .4rem}
.kb.k-approved{color:var(--done);border-color:var(--done);background:var(--wash);
  font-size:.74rem;padding:.2rem .5rem}
.kb.k-prod{color:var(--done);border-color:var(--done);background:var(--wash);
  font-size:.74rem;padding:.2rem .5rem}
.prod-bulk{margin:.4rem 0 .6rem}

.kb.k-final{color:var(--goldink);border:3px double var(--gold);background:var(--sel);
  font-size:.74rem;padding:.12rem .5rem;text-transform:uppercase;letter-spacing:.08em}
.ap-ov{position:fixed;inset:0;background:rgba(0,0,0,.55);z-index:1000;display:flex;
  align-items:center;justify-content:center;padding:1rem}
.ap-box{background:var(--panel);color:var(--ink);border:1px solid var(--line);
  border-radius:10px;padding:1.1rem 1.3rem;max-width:30rem;width:100%;
  box-shadow:0 12px 40px rgba(0,0,0,.4)}
.ap-box h3{margin:0 0 .6rem;font-size:1.05rem}
.ap-body p{margin:.4rem 0;font-size:.9rem;line-height:1.45}
.ap-body{max-height:62vh;overflow:auto}
.sv-rvnote{margin:.3rem 0 .2rem;font-size:.85rem;color:var(--muted,inherit)}
.sv-rvnote:empty{display:none}
.sv-notes{margin:.5rem 0;border:1px solid var(--line,#ccc);border-radius:6px;padding:.3rem .6rem}
.sv-notes>summary{cursor:pointer;font-weight:600}
.sv-note{margin:.4rem 0;padding:.3rem .5rem;border-left:3px solid var(--line,#ccc);white-space:pre-wrap;overflow-wrap:anywhere}
.sv-note .sv-nwhen{display:block;font-size:.75rem;color:var(--muted,inherit)}
.sv-notes textarea{width:100%;box-sizing:border-box;min-height:4.5rem;font:inherit}
.ap-no{color:var(--hold);font-weight:600}
.ap-btns{display:flex;gap:.5rem;justify-content:flex-end;margin-top:1rem}
.ap-btns .nbtn{font-size:.85rem;padding:.4rem .9rem}
.se-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:1.1rem;
  align-items:start}
@media(max-width:1180px){.se-grid{grid-template-columns:minmax(0,1fr)}}
.se-left,.se-right{min-width:0}

.se-edw{position:relative}
.se-src,.se-hl{margin:0;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
  font-size:.86rem;font-weight:400;font-style:normal;line-height:1.7;letter-spacing:normal;
  word-spacing:normal;text-transform:none;text-indent:0;padding:.8rem .95rem;
  border:1px solid var(--line);border-radius:8px;tab-size:4;white-space:pre-wrap;
  overflow-wrap:anywhere;word-break:normal;scrollbar-gutter:stable}
.se-src{display:block;position:relative;z-index:1;width:100%;min-height:72vh;resize:vertical;
  background:transparent;color:transparent;caret-color:var(--ink)}
.se-src::selection{color:transparent;background:rgba(138,143,152,.38)}
.se-hl{position:absolute;inset:0;overflow:hidden;pointer-events:none;border-color:transparent;
  background:var(--panel);color:var(--ink)}
.se-src:focus{outline:2px solid var(--gold);outline-offset:1px}
/* Dropdown groups, in the source and in the rendered script alike. */
.dd-mk{color:var(--ddmark);font-weight:700}
.dd-op{color:var(--ddopt)}
/* {{{ Notes }}}, brackets included. After the dropdown rules so a dropdown inside a note
   takes the note's colour. */
.pn{color:var(--pnote);background:var(--pnotebg)}

:root[data-pn]{--pnote:var(--ink);--pnotebg:var(--pn-user)}
@media(prefers-color-scheme:dark){:root[data-pn]:not([data-theme="light"]){--pnote:var(--pn-user);--pnotebg:transparent}}
:root[data-pn][data-theme="dark"]{--pnote:var(--pn-user);--pnotebg:transparent}
/* The box itself: a plain row, the first thing in the pane on every Scripts view. */
.pnbox{display:flex;flex-wrap:wrap;align-items:center;gap:.4rem .6rem;margin:0 0 .9rem;
  padding:.4rem .7rem;border:1px solid var(--line);border-radius:8px;background:var(--panel);
  font-size:.82rem;color:var(--mut)}
.pnbox-l{font-weight:650;color:var(--ink)}
.pnbox-in{width:7.4rem;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:.84rem;
  color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;
  padding:.28rem .5rem}
.pnbox-in.bad{border-color:var(--open)}
.pnbox .nbtn{margin:0}
.pnbox-say{font-size:.8rem;color:var(--mut)}
.pnbox-say:empty{display:none}
.pnbox-say.bad{color:var(--open);font-weight:650}
.pnbox-say.ok{color:var(--done)}
/* Stacked columns: the preview is BELOW the source, so lock-step has nothing to keep in view.
   The button is hidden and the script also refuses to sync at this width. */
@media(max-width:1180px){.se-btns .se-lockbtn{display:none}}
.se-tabs{display:flex;gap:.3rem;align-items:center;flex-wrap:wrap;margin:0 0 .55rem}
.se-basel{color:var(--faint);font-size:.76rem;margin:0 0 0 .3rem}
.se-base{font:inherit;font-size:.76rem;max-width:100%;background:var(--bg);color:var(--mut);
  border:1px solid var(--line);border-radius:6px;padding:.1rem .25rem}
.se-prev{border:1px solid var(--line2);border-radius:8px;padding:.8rem 1rem;
  background:var(--panel);max-height:78vh;overflow:auto}
.se-diff{max-height:78vh;overflow:auto}
.se-receipt{border:1px solid var(--line);border-left:3px solid var(--done);border-radius:0 8px 8px 0;
  padding:.5rem .85rem;background:var(--panel);font-size:.84rem;line-height:1.55}
.se-receipt p{margin:.25em 0}
.se-receipt pre{white-space:pre-wrap;font-size:.74rem;max-height:18rem;overflow:auto}
.se-yes{color:var(--done);font-weight:700}
.se-no{color:var(--open);font-weight:700}
.se-wait{color:var(--hold);font-weight:700}

/* ---- the diff: additions and deletions, by line and then by word ---- */
.sd{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.8rem;
  line-height:1.6;border:1px solid var(--line);border-radius:8px;overflow:hidden;
  background:var(--panel)}
.sd-row{display:grid;grid-template-columns:2.7rem 2.7rem 1.2rem minmax(0,1fr)}
.sd-ln{color:var(--faint);text-align:right;padding:0 .4rem;user-select:none;
  border-right:1px solid var(--line2);font-size:.72rem}
.sd-m{text-align:center;color:var(--faint);user-select:none}
.sd-t{padding:0 .6rem 0 .2rem;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--ink)}
.sd-del{background:var(--openbg)}
.sd-del .sd-m{color:var(--open);font-weight:800}
.sd-ins{background:var(--donebg)}
.sd-ins .sd-m{color:var(--done);font-weight:800}
.sd-mod{background:none}
.sd-del.sd-mod{box-shadow:inset 3px 0 0 var(--open)}
.sd-ins.sd-mod{box-shadow:inset 3px 0 0 var(--done)}
.sd del{background:var(--openbg);color:var(--open);text-decoration:line-through;
  box-shadow:inset 0 -2px 0 var(--open)}
.sd ins{background:var(--donebg);color:var(--done);text-decoration:none;font-weight:700;
  box-shadow:inset 0 -2px 0 var(--done)}
.sd-fold>summary{cursor:pointer;color:var(--faint);font-size:.74rem;padding:.15rem 0 .15rem 6.8rem;
  background:var(--wash);border-top:1px solid var(--line2);border-bottom:1px solid var(--line2)}
.sd-none{color:var(--faint);font-size:.86rem;padding:1rem 0}

.mob{display:none}
@media(max-width:820px){
  /* The page itself scrolls on a phone, so the shell is content-height and html/body must
     be too - a body pinned to 100% makes the sticky bar below stop sticking one screen in,
     which is exactly where it starts being useful. */
  html,body{height:auto}
  .app{grid-template-columns:minmax(0,1fr);height:auto;flex:none;grid-template-rows:none}
  .rail{border-right:0;border-bottom:1px solid var(--line);max-height:48vh}
  
  .top{position:static}
  .mob{display:flex;gap:.25rem;padding:.4rem .8rem;background:var(--panel);
    border-bottom:1px solid var(--line);position:sticky;top:0;z-index:30}
  /* the WRAPPER is what must be hidden - hiding the inner <nav> leaves the filter bar and
     the count sitting above the reading pane */
  body[data-col="docs"] .rail-mid,body[data-col="docs"] .pane,
  body[data-col="list"] .rail-docs,body[data-col="list"] .pane,
  body[data-col="read"] .rail-docs,body[data-col="read"] .rail-mid{display:none}
  .rail{max-height:none}
  .pane{--pane-pt:1rem;padding:var(--pane-pt) .9rem 5rem}
  /* THE WINDOW SCROLLS HERE, SO THE PANE MUST NOT. With overflow:auto the pane is the
     nearest scrolling ancestor, never scrolls, and the per-entry sticky note row sticks to
     nothing. The row pins just under the fixed column bar (.mob, about 50px). */
  .pane{overflow:visible}
  /* .docins and .se-bar are sticky at top:-1rem for the scrolling pane; with the window as scroller
     they would stick to the window under .mob (z 30) and be half cut off, so they scroll away
     here, and the note row pins under .mob alone */
  .docins,.se-bar{position:static}
  .notes.live>[data-note-tools]{top:var(--mob-h,3.2rem)}
  .notes.live>.note-edit{top:var(--mob-h,3.2rem)}
  .entry{scroll-margin-top:calc(var(--mob-h,3.2rem) + var(--docins-h,0rem) + 1rem)}
  .top{top:0}
  
  .tlab{display:none}
}
"""
