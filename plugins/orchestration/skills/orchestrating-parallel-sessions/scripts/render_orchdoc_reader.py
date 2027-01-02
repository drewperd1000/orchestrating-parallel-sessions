#!/usr/bin/env python3
"""A reader for the OrchDocs. Three columns, served over HTTP, never scrolled by hand.

This module writes NOTHING. It never calls `orchdoc.py plate` (that command REGENERATES the
index inside the doc); it calls `build_plate_block`, the same builder `plate` writes with,
and reads the rows back.
"""
import argparse
import copy
import html
import json
import os
import posixpath
import queue
import re
import subprocess
import time
_IMPORT_T0 = time.monotonic()
try:
    from no_window import NO_WINDOW
except ImportError:  # a partial delivery must not take the tool down
    NO_WINDOW = 0x08000000 if os.name == "nt" else 0
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import localhost_write_gate as GATE  # noqa: E402


def _reader_gate(*args, **kw):
    """The Reader writes notes as the human, so a write must carry the header only a browser sends
    for a fetch from this page (`Sec-Fetch-Site: same-origin`); a curl or a script on this
    computer without it is refused. The human's saves from the page send it."""
    kw.setdefault("browser_only", True)
    return GATE.check_request(*args, **kw)


import orchdoc  # noqa: E402
import box_instruct
import reader_token_js as TOKEN_JS  # noqa: E402 - the token refresh both pages emit
import reader_text as TEXT  # noqa: E402 - search matching and the line diff, needed by every Reader
import reader_status as _rs_todo
import secret_patterns  # noqa: E402
try:
    import reader_scripts as SCRIPTS  # noqa: E402
    import reader_full_rewrite as FRW
    import script_note_store as SNOTES
    import reader_library_runner as RUNNER  # noqa: E402
    import reader_compare as COMPARE
    from script_notes import strike_spans
    import reader_collections_library
    HAS_SCRIPTS = True
except ModuleNotFoundError as _missing:  # the script files are not installed
    # Only a file of the group being absent counts. Any other failure, in a file that IS here,
    # still stops the Reader with its own message, as it did before the group was optional.
    _SCRIPT_GROUP = ("reader_scripts", "reader_full_rewrite", "script_note_store",
                     "reader_library_runner", "reader_compare", "script_notes", "training_header",
                     "file_script", "check_script", "script_git_dates", "pause_cues",
                     "reader_collections_library")
    if (_missing.name or "") not in set(_SCRIPT_GROUP):
        raise
    # A tree with none of the group's files is the public copy and starts without the features.
    # A tree where any of them IS present and another is missing is a broken install: stop.
    if any(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), n + ".py"))
           for n in _SCRIPT_GROUP):
        raise
    SCRIPTS = FRW = SNOTES = RUNNER = COMPARE = None
    HAS_SCRIPTS = False

    def strike_spans(s):
        return [m.span() for m in re.finditer(r"~~[^~\n]+~~", s)]
try:
    import reader_collection_view as CVIEW  # noqa: E402
except ModuleNotFoundError as _cv_missing:
    if (_cv_missing.name or "") != "reader_collection_view":
        raise
    CVIEW = None
_CV_JS = {}


def _collection_page_js():
    """(page script with the collection route, notes script), or None when the page script no
    longer takes the collection patches. ⛔ A PATCH THAT NO LONGER MATCHES MUST NOT TAKE THE
    PAGE DOWN: an edit to the page script that moves the patched text would otherwise make every
    home render raise on a workspace with collections. It is said once on stderr, and the page is
    served without the collection rail and route, as if there were no collections."""
    if "v" not in _CV_JS:
        try:
            _CV_JS["v"] = (CVIEW.patch_js(JS), "\n" + CVIEW.COLL_JS)
        except Exception as ex:
            sys.stderr.write("reader: the collection pages are off: %s (%s). The rest of the "
                             "page is unchanged; fix JS_PATCHES in reader_collection_view.py.\n"
                             % (str(ex)[:200], type(ex).__name__))
            _CV_JS["v"] = None
    return _CV_JS["v"]


_NEUTRAL_KINDS = {"draft": "draft", "rewrite": "edit", "log": "log", "note": "note"}
_KIND_LETTER = {"draft": "D", "rewrite": "R", "log": "L", "note": "N"}


def collection_labels(collection=None):
    """The page's label words from `collection` (a reader_collections.Collection), or the
    neutral words when there is none. Never raises."""
    kinds, final = dict(_NEUTRAL_KINDS), "Final"
    try:
        if collection is not None:
            for k in collection.kinds:
                kinds[k["id"]] = k["label"]
            for st in collection.stages:
                if st.get("approved"):
                    final = st["label"]
                    break
    except Exception:  # a malformed collection must not take the page down
        pass
    return {"kinds": kinds, "final": final,
            "draft_head": kinds["draft"][:1].upper() + kinds["draft"][1:],
            "rewrite_head": kinds["rewrite"][:1].upper() + kinds["rewrite"][1:]}


def _library_collection(warn=False):
    try:
        import reader_collections as _rc
        got = _rc.default_collection(None)
        if got is None and warn:
            sys.stderr.write("reader: the script features are installed but the library "
                             "collection did not load (the preset is missing), so the page "
                             "uses neutral labels.\n")
        return got
    except Exception as _ex:  # the public copy has no preset; any failure means neutral words
        if warn:
            sys.stderr.write("reader: the library collection did not load (%s: %s), so the "
                             "page uses neutral labels.\n" % (type(_ex).__name__, str(_ex)[:160]))
        return None


LABELS = collection_labels(_library_collection(warn=HAS_SCRIPTS))


def _js_text(t):
    """`t` safe inside a single-quoted JS string that is also HTML text."""
    bs = chr(92)
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace(bs, bs + bs).replace("'", bs + "'"))


def _js_literal(t):
    """`t` as a double-quoted JS string literal that cannot close a script tag."""
    return json.dumps(t).replace("<", "\\u003c")


RULECODES = None
try:
    import reader_docs as DOCS  # noqa: E402 - the folders the user chose for document review
except ImportError:  # a partial delivery must not take the reader down: no Review documents link
    DOCS = None


def documents_folders():
    """The folders named in the `doc_folders` setting, or [] (then no link and no page)."""
    return DOCS.folders() if DOCS is not None else []


try:
    import done_feed as DONE  # noqa: E402  - the /done page; read-only, from git history
except Exception:  # a partial delivery must not take the reader down; /done says so instead
    DONE = None
try:
    import reader_landing as LANDING
except Exception:  # a partial delivery must not take the reader down: saves then land inline
    LANDING = None
try:
    import reader_orders as ORDERS_PAGE
except Exception:  # a copy without the orders board, or a broken one: no link, /orders answers 404
    ORDERS_PAGE = None
try:
    import orders_mirror as ORDERS_MIRROR
except Exception:  # a partial delivery must not take the reader down: orders stay on this computer
    ORDERS_MIRROR = None
try:
    import reader_restart as RESTART
except Exception:  # a partial delivery must not take the reader down: it then never restarts
    RESTART = None

HOST = GATE.HOST

DOC_GLOB = "ORCHESTRATOR-DECISIONS-o*.md"
DOC_RE = re.compile(r"^ORCHESTRATOR-DECISIONS-(o\d+)$")

PARTS_DIR_NAME = "reader_parts"


def _include(name):
    """Run the part `name` in this module's namespace, where the call stands. The code object
    comes from SourceFileLoader, which reads and writes the part's normal __pycache__ file."""
    import importlib.machinery
    path = Path(__file__).resolve().parent / PARTS_DIR_NAME / (name + ".py")
    if not path.is_file():
        _tree = Path(__file__).resolve().parents[2].as_posix()
        raise FileNotFoundError(
            "[reader] the part %s/%s.py is not on disk (%s). A copy of the Reader is the file "
            "AND its parts folder. Restore them with:  git -C %s checkout origin/main -- "
            ".shared/scripts/render_orchdoc_reader.py .shared/scripts/%s"
            % (PARTS_DIR_NAME, name, path, _tree, PARTS_DIR_NAME))
    loader = importlib.machinery.SourceFileLoader("%s.%s" % (PARTS_DIR_NAME, name), str(path))
    exec(loader.get_code(loader.name), globals())


# ==========================================================================================
# THE MODEL - every fact about an entry comes from orchdoc, none of it from here.
# ==========================================================================================

STATUS_CLASS = {
    "OPEN": "open",
    "BLOCKED": "blocked",
    "IN PROGRESS": "prog", "PAUSED": "hold", "DEFERRED": "hold",
    "RESOLVED": "done", "ANSWERED": "done", "DONE": "done",
    "SHIPPED": "done", "SUPERSEDED": "done", "ARCHIVED": "done",
    "CONFIRMED": "info", "RECORDED": "info", "ADOPTED": "info",
    "SEQUENCED": "hold", "RETRACTED": "info",
}


def _status_class_covers_vocabulary():
    """Every status orchdoc accepts must have a colour here.
    """
    return sorted({orchdoc.status_of("**Status:** %s" % s) for s in orchdoc.VALID_STATUS}
                  - set(STATUS_CLASS))

KIND_LABEL = {"D": "Decisions", "Q": "Questions", "T": "To-Dos", "A": "Actions",
              "F": "Findings", "S": "Findings", "W": "Claude's plate"}


def discover_docs(workspace):
    out = []
    for p in Path(workspace).glob(DOC_GLOB):
        m = DOC_RE.match(p.stem)
        if m:
            out.append((m.group(1), p))
    out.sort(key=lambda t: int(t[0][1:]))
    return out


def status_class(status):
    return STATUS_CLASS.get(status or "", "unk")


# The classes status_class() can return, in the order the legend shows them, each with the
# words for its pill and for its hover text. This is the one place the colour GROUPS are
# named. The pills in the legend are the entries' own `.tag.<class>` pills, so the legend
# cannot drift from what an entry shows, and the member statuses in the hover text are read
# from STATUS_CLASS rather than typed again. "unk" is the grey pill: no Status line, or a word
# orchdoc does not accept.
STATUS_GROUPS = (
    ("open", "OPEN", "needs work or a decision"),
    ("prog", "IN PROGRESS", "being worked on now"),
    ("blocked", "BLOCKED", "waiting on something outside the item"),
    ("hold", "PAUSED / DEFERRED", "on hold by a decision, or queued for later"),
    ("done", "DONE", "finished, answered, shipped or replaced"),
    ("info", "ON RECORD", "confirmed, recorded or adopted: information, not work"),
    ("unk", "NO STATUS", "no Status line, or a status word the reader does not know"),
)


def _status_groups_cover_classes():
    """Every class status_class() can return must have a legend row, and no row may name a
    class nothing returns. Returns the sorted differences (empty when they agree)."""
    produced = set(STATUS_CLASS.values()) | {"unk"}
    named = [g[0] for g in STATUS_GROUPS]
    return sorted((produced - set(named)) | (set(named) - produced)
                  | {c for c in named if named.count(c) > 1})


def kind_of(eid):
    m = re.match(r"^([A-Z]+)", eid or "")
    return m.group(1)[0] if m else "?"


def on_humans_plate(entry):
    """The plate predicate, EXACTLY as `build_plate_block` applies it.
    """
    return (not entry.get("archived")
            and orchdoc.status_of(entry["body"]) in orchdoc.PLATE_STATUS
            and orchdoc.owner_is_human(entry["body"])
            and orchdoc.today_on_plate(entry))


def entry_body_markdown(entry):
    """(content without the heading, [notes]) - the two halves rendered separately.

    `parse_entries` includes the heading in `body` (body = lines[line-1:end]); the reader
    renders the title itself, so repeating it would show every entry's name twice.
    """
    body = entry.get("body") or ""
    nl = body.find("\n")
    return orchdoc.strip_notes(body[nl + 1:] if nl != -1 else "")



_LINKS_HEAD_RE = re.compile(r"^##\s+§\s*1\s+LINKS\s+AND\s+DOCS\b(.*)$", re.I)
_H2_RE = re.compile(r"^##\s")


def links_section(lines):
    """{"heading", "suffix", "md", "line"} for the doc's §1, or None when it has none."""
    fence = False
    start = None
    for n, ln in enumerate(lines):
        if orchdoc.is_fence_line(ln):
            fence = not fence
            continue
        if not fence and _LINKS_HEAD_RE.match(ln):
            start = n
            break
    if start is None:
        return None
    body, fence = [], False
    for ln in lines[start + 1:]:
        if orchdoc.is_fence_line(ln):
            fence = not fence
        elif not fence and _H2_RE.match(ln):
            break
        body.append(ln)
    suffix = _LINKS_HEAD_RE.match(lines[start]).group(1).strip().lstrip("-–— ").strip()
    return {"heading": lines[start].lstrip("#").strip(), "suffix": suffix,
            "md": "\n".join(body).strip("\n"), "line": start + 1}


TODAY_TAG_RE = re.compile(r"#([\w-]+/[A-Z]{1,3}\d{1,4}[a-z]?)\)")


def today_tag_text(slug, eid, title):
    """The text of the §2.0 item that tags `eid` on Do today."""
    t = re.sub(r"\s+", " ", re.sub(r"[\[\]]", "", title or "")).strip()
    try:
        import reader_link_base
        port = reader_link_base.reader_port_for(slug)     # another project's Reader has its own
    except ImportError:
        port = 8787
    return "Do [%s](http://127.0.0.1:%d/#%s/%s): %s" % (eid, port, slug, eid, t)


def _choice_of(body):
    import priority as _p
    return _p.choice_of(body)


def _class_of(body):
    import priority as _p
    return _p.class_of(body)


def _level_of(body):
    """Cheap for the many entries with no such line (one substring test).
    """
    if "**Priority:**" not in (body or ""):
        return None
    try:
        import priority as _p
        return _p.level_info(body)
    except Exception:
        return None


def entry_hash(i):
    """`/revs/<doc>` gives one per entry and `/entry/<doc>/<id>` gives that entry's, so the page
    can tell that an entry it just showed is the one a later `/revs` answer is about (see
    entryPatch).
    """
    return entry_hash_with_media(entry_hash_base(i), entry_media_refs(i))


def entry_hash_base(i):
    import hashlib
    shown = dict((k, v) for k, v in i.items()
                 if k not in ("line", "prio_rank")
                 and not (k == "prio_level" and v is None)
                 and not (k == "prio_why" and not i.get("plate")))
    return hashlib.sha1(json.dumps(shown, sort_keys=True, default=str)
                        .encode("utf-8")).hexdigest()[:12]


def _entry_strings(v, out):
    """Every string inside a modelled entry (its fields, nested lists and dicts)."""
    if isinstance(v, str):
        out.append(v)
    elif isinstance(v, dict):
        for x in v.values():
            _entry_strings(x, out)
    elif isinstance(v, (list, tuple)):
        for x in v:
            _entry_strings(x, out)


_MEDIA_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
_MEDIA_CODE_RE = re.compile(r"`([^`\n]{1,400})`")


def entry_media_refs(i):
    """Sorted; [] for an entry with none. Over-collecting is harmless: each is only stat-ed.
    """
    strs = []
    _entry_strings(dict((k, v) for k, v in i.items() if k != "line"), strs)
    refs = set()
    for t in strs:
        if "](" not in t and "[image:" not in t and "`" not in t:
            continue
        for m in _IMG_RE.finditer(t):
            refs.add(m.group(2))
        for m in IMAGE_MARK_RE.finditer(t):
            refs.add(m.group(1))
        for m in _MEDIA_LINK_RE.finditer(t):
            if _is_audio_path(m.group(1)):
                refs.add(m.group(1))
        for m in _MEDIA_CODE_RE.finditer(t):
            if _is_audio_path(m.group(1)):
                refs.add(m.group(1))
    return sorted(refs)


def media_state(refs):
    """One stat per reference. `_safe_img_src` draws a file only when it resolves, so this string
    changing is exactly 'the entry now draws differently'."""
    out = []
    for u in refs:
        try:
            p = resolve_media(u)[0]
            if p is None and _is_audio_path(u):
                p = _audio_src_from_code(u)   # an absolute path under the workspace
            out.append("1" if p else "0")
        except Exception:
            out.append("x")
    return "".join(out)


def entry_hash_with_media(base, refs):
    """Still exact: all-present gives `base`, any missing file gives a different value per pattern.
    """
    if not refs:
        return base
    state = media_state(refs)
    if state == "1" * len(refs):
        return base
    import hashlib
    return hashlib.sha1((base + "|" + state).encode("utf-8")).hexdigest()[:12]


def build_doc_model(slug, path):
    """One doc, fully modelled. Pure - reads the file, writes nothing."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    entries, sections = orchdoc.parse_entries(lines, doc=path)

    try:
        block = orchdoc.build_plate_block(entries, lines)
    except Exception:
        block = []
    unreadable = any("CANNOT DETERMINE" in b for b in block)
    plate_rows = [b for b in block if b.startswith("| **[")]

    # Every LIVE entry's body, so the referrer count sees section 3 as well as the plate -
    # an unruled decision with three of the orchestrator's own work items behind it is
    # exactly the thing that should rise.
    _live_bodies = [x["body"] for x in entries if not x.get("archived")]
    try:
        import priority as _prio_mod
        _refcounts = _prio_mod.referrer_counts(_live_bodies)
        _blockers = _prio_mod.blocker_counts(_live_bodies)
    except Exception:
        _refcounts = _blockers = None
    try:
        _ins = orchdoc.instruction_items(lines, entries)
    except Exception:
        _ins = {}
    seen = {}
    items = []
    _govmap = None
    for e in entries:
        eid = e["id"]
        seen[eid] = seen.get(eid, 0) + 1
        dom = "entry-%s-%s" % (slug, eid)
        if seen[eid] > 1:
            dom += "--%d" % seen[eid]
        md, notes = entry_body_markdown(
            dict(e, body="\n".join(lines[e["line"] - 1:orchdoc._entry_end(e)]))
            if e.get("cold") else e)
        status = orchdoc.status_of(e["body"])
        try:
            import priority as _prio
            _rank = list(_prio.rank_key(eid, e["body"], _live_bodies, counts=_refcounts))
            _why = _prio.reason(eid, e["body"], _live_bodies, counts=_refcounts,
                                blockers=_blockers)
            _mine = bool(_prio.explicit_of(e["body"])[0]
                         and not _prio.explicit_of(e["body"])[1])
        except Exception:
            _rank, _why, _mine = [99, 0, 0, eid], "", False
        title = orchdoc.strip_decoration(e["title"])
        title = re.sub(r"^%s\s*[-:\u2013\u2014]\s*" % re.escape(eid), "", title).strip()
        _nbox = (len(orchdoc.open_boxes(e["body"]))
                 if (status or "") in orchdoc.TERMINAL_STATUS and not e.get("archived") else 0)
        if _nbox:
            if _govmap is None:
                _govmap = orchdoc._governing_outside_fences(lines)
            if (_govmap[e["line"] - 1] or "").startswith("99"):
                _nbox = 0
        items.append({
            "id": eid,
            "dom": dom,
            "doc": slug,
            "title": title,
            "raw_title": e["title"],
            "status": status,
            "sclass": "open" if _nbox else status_class(status),
            "open_boxes": _nbox,
            "todo_left": (_rs_todo.todo_boxes_left(e["body"])
                          if _rs_todo.is_todo(eid) and not e.get("archived") else 0),
            "owner": orchdoc.owner_text(e["body"]) or "",
            "plate": on_humans_plate(e),
            "archived": bool(e.get("archived")),
            "section": e.get("section") or "(no section)",
            "kind": kind_of(eid),
            "line": e["line"],
            "md": md,
            "notes": notes,
            "prio_rank": _rank,
            "prio_why": _why,
            "prio_mine": _mine,
            "today": (orchdoc.today_state(e["body"])
                      if eid.startswith("N") and not e.get("archived") else None),
            # A live instruction item, and how many INSTRUCTION notes it holds (see `_ins`).
            "ins_item": eid in _ins and not e.get("archived"),
            "ins_count": len(_ins.get(eid) or []),
            "prio_choice": _choice_of(e["body"]) or "",
            "prio_class": _class_of(e["body"]) or "",
            "prio_level": _level_of(e["body"]),
            "today_tag": "",
        })
    _tagged = {}
    for it in items:
        if it.get("today"):
            for tid in TODAY_TAG_RE.findall(it["raw_title"] + "\n" + it["md"]):
                if tid.split("/", 1)[0] == slug:
                    _tagged.setdefault(tid.split("/", 1)[1], it["id"])
    for it in items:
        it["today_tag"] = _tagged.get(it["id"], "")

    _cold_file = ""
    try:
        _craw, _cblocks, _co, _cbad = orchdoc.read_cold_file(path)
        if _cblocks and not _cbad:
            _cused = set(orchdoc.cold_restore(text.split("\n"), _cblocks)[1])
            for it in items:
                if it["id"] in _cused:
                    it["cold"] = True
            _cold_file = str(orchdoc.cold_path(path)) if _cused else ""
    except Exception:
        _cold_file = ""

    return {
        "slug": slug,
        "path": str(path),
        "cold_path": _cold_file,
        "entries": items,
        "parsed_count": len(entries),
        "plate_count": sum(1 for i in items if i["plate"]),
        "plate_rows": len(plate_rows),
        "unreadable": unreadable,
        "sections": [s["title"] for s in sections],
        "links": links_section(lines),
    }


_MODEL_CACHE = {}


_COLD_CACHE = {}


def _cold_entries(cold_file):
    p = Path(cold_file)
    try:
        st = p.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    hit = _COLD_CACHE.get(str(p))
    if hit and hit[0] == key:
        return hit[1]
    blocks, _o, why = orchdoc.read_cold(p.read_bytes().decode("utf-8"))
    got = {}
    if not why:
        for eid, blk in blocks.items():
            ents = orchdoc.parse_entries(blk)[0]
            if ents:
                got[eid] = ents[0]
    _COLD_CACHE[str(p)] = (key, got)
    return got


def cold_item(d, it):
    """Notes written under the heading since the move follow the archived ones.
    """
    if not it or not it.get("cold") or not (d or {}).get("cold_path"):
        return it
    e = _cold_entries(d["cold_path"]).get(it["id"])
    if e is None:
        return it
    md, notes = entry_body_markdown(e)
    status = orchdoc.status_of(e["body"]) or it.get("status")
    return dict(it, md=md, notes=list(notes) + list(it.get("notes") or ()), status=status,
                sclass=status_class(status), owner=orchdoc.owner_text(e["body"]) or it["owner"],
                cold_hydrated=True)


def reader_entry(d, eid):
    """The entry `eid` of doc model `d` as `/entry/<doc>/<id>` draws it: with its text from the
    archive file when it moved there. None when the doc has no such entry."""
    it = next((i for i in (d or {}).get("entries") or () if i["id"] == eid), None)
    return cold_item(d, it) if it is not None else None


def build_doc_model_cached(slug, path):
    try:
        st = path.stat()
        # The date is in the key: a §2.0 routine falls due at midnight without the file moving.
        key = (str(path), st.st_mtime_ns, st.st_size, orchdoc._dt.date.today().isoformat())
    except OSError:
        return build_doc_model(slug, path)      # cannot stat it -> never serve a cached model
    hit = _MODEL_CACHE.get(str(path))
    if hit and hit[0] == key:
        return hit[1]
    model = build_doc_model(slug, path)
    _MODEL_CACHE[str(path)] = (key, model)
    return model


SEARCH_MAX_HITS = 200
SEARCH_MAX_RULES = 60
SEARCH_MAX_SCRIPTS = 60
LAZY_BATCH_MAX = 40

_HAY = {}


def _doc_hays(d):
    got = _HAY.get(id(d))
    if got is not None and got[0] is d:
        return got[1]
    hays = []
    for i in d["entries"]:
        i = cold_item(d, i)
        notes = " ".join(orchdoc.note_display(n) for n in i.get("notes") or ())
        hay = re.sub(r"\s+", " ", "%s %s %s %s" % (i["id"], i["title"], i["md"], notes))
        hays.append((hay, TEXT.norm_hay(hay)))
    _HAY[id(d)] = (d, hays)
    return hays


def search_index(idx, term):
    """Hits across every doc: id, title, body and notes. -> [dict], best first."""
    t = TEXT.norm_term(term)
    if len(t) < TEXT.SEARCH_MIN:
        return []
    aw = TEXT.and_words(term)
    found = []
    n = 0
    live = {id(d) for d in idx}
    for k in [k for k in list(_HAY) if k not in live]:
        _HAY.pop(k, None)
    for d in idx:
        for i, (hay, lc) in zip(d["entries"], _doc_hays(d)):
            n += 1
            got = TEXT.find_term(lc, t, aw)
            if got is None:
                continue
            at, phrase = got
            idl, tl = TEXT.norm_hay(i["id"]), TEXT.norm_hay(i["title"])
            if idl == t:
                rank = 0
            elif t in idl:
                rank = 1
            elif t in tl:
                rank = 2
            else:
                rank = 3
            ln = len(t) if phrase else len(aw[0])
            snip = TEXT.make_snippet(hay, at, ln).strip()
            found.append(((rank, 0 if phrase else 1, 0 if i["plate"] else 1, n),
                          {"d": d["slug"], "i": i["id"], "t": i["title"], "c": i["sclass"],
                           "p": 1 if i["plate"] else 0, "s": snip, "rank": rank,
                           "ex": bool(rank < 3 or phrase)}))
    found.sort(key=lambda x: x[0])
    return [h for _, h in found[:SEARCH_MAX_HITS]]


def search_rules(term):
    """Rule boxes (`#rule/<CODE>`) whose code, title or full text holds the term, best first."""
    t = TEXT.norm_term(term)
    if len(t) < TEXT.SEARCH_MIN:
        return []
    aw = TEXT.and_words(term)
    found = []
    for code, b in rule_codes().items():
        text = re.sub(r"\s+", " ", b.get("text") or "")
        hay = "%s %s %s" % (code, b["title"], text)
        got = TEXT.find_term(TEXT.norm_hay(hay), t, aw)
        if got is None:
            continue
        cl, tl = TEXT.norm_hay(code), TEXT.norm_hay(b["title"])
        rank = 0 if cl == t else 1 if t in cl else 2 if t in tl else 3
        ln = len(t) if got[1] else len(aw[0])
        found.append(((rank, 0 if got[1] else 1, code[:2], int(code[2:] or 0)),
                      {"k": "rule", "c": code, "t": b["title"], "rank": rank,
                       "ex": bool(rank < 3 or got[1]),
                       "s": TEXT.make_snippet(hay, got[0], ln).strip()}))
    found.sort(key=lambda x: x[0])
    return [h for _, h in found[:SEARCH_MAX_RULES]]


def search_all(reader, term):
    """`loading` is true while the script text is still being read for the first time; the page
    asks again a moment later."""
    if not HAS_SCRIPTS:
        return {"ok": True, "hits": search_index(reader.index(), term), "scripts": [],
                "scripts_total": 0, "rules": [], "loading": False}
    scripts, loading = reader.script_text.search(term, SEARCH_MAX_SCRIPTS)
    return {"ok": True, "hits": search_index(reader.index(), term), "scripts": scripts["hits"],
            "scripts_total": scripts["total"], "rules": search_rules(term), "loading": loading}


def build_index(workspace):
    """Every doc, modelled. This is what the cross-doc view is computed from."""
    return [build_doc_model_cached(slug, path) for slug, path in discover_docs(workspace)]



_ALLOWED = [
    (re.compile(r"&lt;(/?)(details|summary)&gt;", re.I), r"<\1\2>"),
    (re.compile(r"&lt;br\s*/?&gt;", re.I), "<br>"),
    (re.compile(r"&lt;span style=&quot;color:\s*(#[0-9a-fA-F]{3,6}|[a-zA-Z]{3,12})\s*&quot;&gt;"),
     r'<span style="color:\1">'),
    (re.compile(r"&lt;/span&gt;", re.I), "</span>"),
]


def _restore_allowed(s):
    for rx, rep in _ALLOWED:
        s = rx.sub(rep, s)
    return s


_LINK_RE = re.compile(r"\[([^\]\n]*)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)")
_IMG_RE = re.compile(r"!\[([^\]\n]*)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)")
_BOLD_RE = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", re.S)
_ITAL_RE = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])")
_ITAL2_RE = re.compile(r"(?<![\w_])_(?=[^\s_])([^_\n]+?)(?<=[^\s_])_(?![\w_])")
def _strike_html(s):
    spans = strike_spans(s)
    if not spans:
        return s
    out, pos = [], 0
    for a, b in spans:
        out.append(s[pos:a])
        out.append("<del>%s</del>" % s[a + 2:b - 2])
        pos = b
    out.append(s[pos:])
    return "".join(out)
_CODE_RE = re.compile(r"(`+)(.+?)\1", re.S)
_AUTOLINK_RE = re.compile(r"(?<![\"'=(\w])(https?://[^\s<>\"')\]*]+)")


def _autolink(m):
    url, tail = m.group(1), ""
    while url and url[-1] in ".,;:!?":
        url, tail = url[:-1], url[-1] + tail
    return '<a href="%s" target="_blank" rel="noopener">%s</a>%s' % (
        html.escape(url, quote=True), url, tail)



_XREF_ID = r"[A-Z]{1,2}[0-9]{1,3}[a-z]?"

_XREF_SCAN = re.compile(
    # Consumed WHOLE and handed back untouched. A reference inside a markdown link or a URL
    # is already spoken for; rewriting it would nest an <a> in an <a> or corrupt an href.
    r"(?P<skip>\[[^\]\n]*\]\([^)\s]+(?:\s+&quot;[^&]*&quot;)?\)"
    r"|https?://[^\s<>)\]]+)"
    r"|(?P<docref>(?:ORCHESTRATOR-DECISIONS-(?P<ldoc>o[0-9]+)\.md|\x00(?P<hole>[0-9]+)\x00)"
    r"(?:\#|[`:,;]?[ \t]+)(?P<lid>" + _XREF_ID + r")(?![\w-]))"
    # A code span that is ENTIRELY one reference. Tried after <docref> so the two-part
    # form (filename in backticks, id outside) still wins where it applies.
    r"|(?P<holeref>\x00(?P<href>[0-9]+)\x00)"
    r"|(?P<short>(?<![\w/.:-])(?P<sdoc>o[0-9]+):(?P<sid>" + _XREF_ID + r")(?![\w-]))"
)

_XREF_HOLE_DOC = re.compile(r"^ORCHESTRATOR-DECISIONS-(o[0-9]+)\.md$")

# A code span is a reference only if it is one ENTIRELY - anchored both ends. `git log`
# is not a reference, and neither is a sentence that happens to contain one.
_XREF_WHOLE_CODE = re.compile(
    r"^(?:ORCHESTRATOR-DECISIONS-(?P<cdoc>o[0-9]+)\.md\#|(?P<cdoc2>o[0-9]+):)"
    r"(?P<cid>" + _XREF_ID + r")$")


class XrefTargets:
    """What a reference is allowed to resolve TO, read out of the reader's own index."""

    files = None
    href_prefix = ""

    def __init__(self, index=None, record=False):
        self.ids = {}
        self.archived = {}
        self.blind = set()
        for d in index or ():
            self.ids[d["slug"]] = set(i["id"] for i in d["entries"])
            # orchdoc's own verdict, carried through build_doc_model - NOT re-derived here.
            # `.get` so a hand-built test fixture can name an id without restating every
            # field; build_doc_model always sets the key, so the real index never relies
            # on the default.
            self.archived[d["slug"]] = set(i["id"] for i in d["entries"]
                                           if i.get("archived"))
            if d["unreadable"]:
                self.blind.add(d["slug"])
        # Recording is opt-in: the server builds one of these per request and must not
        # accumulate a row per reference for the life of the process.
        self.record = [] if record else None

    def resolve(self, doc, eid):
        """'ok' | 'archived' | 'blind' | 'dead'.
        """
        if eid in self.ids.get(doc, ()):
            return "archived" if eid in self.archived.get(doc, ()) else "ok"
        if doc in self.blind:
            return "blind"
        return "dead"


def _xref_markup(text, doc, eid, targets):
    """`text` is ALREADY-ESCAPED source - it is reused verbatim and never escaped again.

    `doc` and `eid` come out of the scanner's own character classes, so neither can carry a
    markup character; they are escaped anyway rather than relying on a future reader
    noticing that.
    """
    verdict = targets.resolve(doc, eid)
    if targets.record is not None:
        targets.record.append((verdict, doc, eid))
    d, e = html.escape(doc, quote=True), html.escape(eid, quote=True)
    pre = html.escape(getattr(targets, "href_prefix", "") or "", quote=True)
    if verdict == "ok":
        return ('<a class="xref" href="%s#%s/%s" title="Go to %s in %s">%s</a>'
                % (pre, d, e, e, d, text))
    if verdict == "archived":
        return ('<a class="xref xref-archived" href="%s#%s/%s" title="Go to %s in %s. This '
                "entry is ARCHIVED - it was closed and its id now sits in a "
                '_(was %s - ...)_ marker on the heading. The reference is correct.">%s</a>'
                % (pre, d, e, e, d, e, text))
    if verdict == "blind":
        return ('<span class="xref xref-blind" title="%s does not write its entries in a '
                "form the parser can read, so %s cannot be located here. This is NOT a "
                'claim that it is missing - open ORCHESTRATOR-DECISIONS-%s.md directly.">'
                "%s</span>" % (d, e, d, text))
    return ('<span class="xref xref-dead" title="No entry %s in %s - this reference does '
            'not resolve, so it is not a link.">%s</span>' % (e, d, text))


def _hole(holes, n):
    """The stashed code span `n` refers to, or None if there is no such span."""
    try:
        return holes[int(n)]
    except (TypeError, ValueError, IndexError):
        return None


def _xref_sub(s, targets, holes, consumed=None):
    """Rewrite every resolvable reference in ONE left-to-right pass.

    One pass, with the constructs to leave alone as alternatives of the same regex, so a
    reference sitting inside a link or a URL is consumed as part of that construct and can
    never be matched separately.

    `consumed`, when given, collects the index of every code span that ended up INSIDE a
    reference link - so the path pass (§1 and the file viewer) never wraps a second `<a>`
    around a span that is already inside one.
    """
    if targets is None:
        return s

    def _took(n):
        if consumed is not None:
            try:
                consumed.add(int(n))
            except (TypeError, ValueError):
                pass

    def one(m):
        if m.group("skip") is not None:
            return m.group(0)
        if m.group("short") is not None:
            return _xref_markup(m.group(0), m.group("sdoc"), m.group("sid"), targets)
        if m.group("holeref") is not None:
            inner = _hole(holes, m.group("href"))
            cm = _XREF_WHOLE_CODE.match(inner or "")
            if not cm:
                return m.group(0)
            # The <code> stays intact and the LINK goes around it. Nothing is injected
            # into the span, so a code span still renders exactly its own text.
            _took(m.group("href"))
            return _xref_markup(m.group(0), cm.group("cdoc") or cm.group("cdoc2"),
                                cm.group("cid"), targets)
        doc = m.group("ldoc")
        if doc is None:
            hm = _XREF_HOLE_DOC.match(_hole(holes, m.group("hole")) or "")
            if not hm:
                return m.group(0)
            doc = hm.group(1)
            _took(m.group("hole"))
        return _xref_markup(m.group(0), doc, m.group("lid"), targets)

    return _XREF_SCAN.sub(one, s)


_RULE_LEAD = r"(?<![\w/.:#\\-])[A-Z]{2}"
_RULE_SCAN = re.compile(
    r"(?P<skip>\[[^\]\n]*\]\([^)\s]+(?:\s+&quot;[^&]*&quot;)?\)"
    r"|https?://[^\s<>)\]]+|<a\b[^>]*>.*?</a>|<[^>]+>)"
    r"|(?:(?<![\w/.:#\\-])"
    r"|(?<=" + _RULE_LEAD + r"[0-9][/-])"
    r"|(?<=" + _RULE_LEAD + r"[0-9]{2}[/-])"
    r"|(?<=" + _RULE_LEAD + r"[0-9]{3}[/-]))"
    r"(?P<code>[A-Z]{2}[0-9]{1,3})(?!\w)(?!\.[A-Za-z])")


_RULE_HELD = [None, 0.0]
#: Seconds a parse is reused before the checklists' mtimes are looked at again. `_inline` runs
#: once per paragraph, thousands of times per view, so it must not stat the files each time.
_RULE_TTL = 5.0


def rule_codes():
    """{code: box} from the generator, or {} when it cannot be read."""
    if RULECODES is None:
        return {}
    now = time.monotonic()
    if _RULE_HELD[0] is not None and now - _RULE_HELD[1] < _RULE_TTL:
        return _RULE_HELD[0]
    try:
        codes = RULECODES.load()["codes"]
    except Exception:
        codes = {}
    _RULE_HELD[0], _RULE_HELD[1] = codes, now
    return codes


def _rule_sub(s, keep, prefix=""):
    codes = rule_codes()
    if not codes:
        return s

    def one(m):
        c = m.group("code")
        if c is None or c not in codes:
            return m.group(0)
        b = codes[c]
        return keep('<a class="xref rulelink" href="%s#rule/%s" title="%s: %s (%s)">%s</a>'
                    % (html.escape(prefix, quote=True), c, c,
                       html.escape(b["title"], quote=True), html.escape(b["file"], quote=True),
                       c))
    return _RULE_SCAN.sub(one, s)


def render_rules_view(xref=None):
    """`#rule` and `#rule/<CODE>`: every rule box, full text, one article each.

    The client's route() already handles `#<view>/<id>`: it loads /doc/rule and jumps to
    `entry-rule-<CODE>`, so no new client route is needed. Articles and rail buttons carry
    `data-rule`, which the filter treats like a script row: only the search term applies."""
    codes = rule_codes()
    if not codes:
        return ('<div class="count">no rule codes</div>',
                '<div class="empty">The rule boxes could not be read: '
                "no box was found.</div>")
    order = sorted(codes, key=lambda c: (c[:2], int(c[2:])))
    try:
        pnames = RULECODES.load().get("names", {})
    except Exception:
        pnames = {}
    nav, body = ['<div class="count">%d rule codes</div>' % len(order)], []
    body.append('<p class="hint">%d script-rule codes, generated from the checklist boxes. '
                "Each box is shown in full.</p>" % len(order))
    cur = None
    for c in order:
        b = codes[c]
        if c[:2] != cur:
            cur = c[:2]
            label = RULECODES.prefix_label(cur, pnames)
            nav.append('<div class="sec rulesec">%s</div>' % _esc(label))
            body.append('<h2 class="grouphead">%s</h2>' % _esc(label))
        dom = "entry-rule-%s" % c
        hay = _esc((c + " " + b["title"]).lower())
        nav.append('<button type="button" class="ebtn" data-goto="%s" data-rule="%s" '
                   'data-hay="%s"><span class="dot"></span><span class="eid">%s</span>'
                   '<span class="etitle">%s</span></button>'
                   % (dom, c, hay, c, _esc(b["title"])))
        tags = ['<span class="tag">%s</span>' % _esc(b["file"])]
        if b["tag"]:
            tags.append('<span class="tag">%s</span>' % _esc(b["tag"]))
        if not b["checkbox"]:
            tags.append('<span class="tag">no checkbox</span>')
        body.append('<article class="entry rulebox" id="%s" data-doc="rule" data-id="%s" '
                    'data-rule="%s" data-hay="%s">'
                    '<h2 class="et"><span class="eid">%s</span> <span>%s</span></h2>'
                    '<div class="meta">%s</div><div class="md">%s</div></article>'
                    % (dom, c, c, hay, c, _esc(b["title"]), "".join(tags),
                       md_to_html(b["text"], xref)))
    return "".join(nav), "".join(body)


def audit_xrefs(index, between=None):
    """Every reference in every entry body, and what became of it.

    Returns (counts, unresolved): counts keyed 'ok'/'archived'/'blind'/'dead', and unresolved
    as (source doc, source id, target doc, target id, verdict) rows for the ones that did not
    become links. The linked count is what says the transform is ALIVE - zero links across a
    corpus full of references is exactly the shape a dead transform makes, and it would pass
    every check that only asks whether anything broke.
    """
    counts = {"ok": 0, "archived": 0, "blind": 0, "dead": 0}
    unresolved = []
    targets = XrefTargets(index, record=True)
    for d in index:
        for it in d["entries"]:
            if between is not None:
                between()
            del targets.record[:]
            md_to_html(it["md"], targets)
            for verdict, doc, eid in targets.record:
                counts[verdict] += 1
                # 'archived' resolved. Listing it as unresolved would put correct
                # citations on the list of things somebody has to go and fix.
                if verdict not in ("ok", "archived"):
                    unresolved.append((d["slug"], it["id"], doc, eid, verdict))
    return counts, unresolved


def archived_coverage(workspace):
    """Per doc: archived headings in the FILE vs archived ids the reader can actually reach.

    This is NOT a second parser and must never become one - it decides nothing about what an
    entry is. It only asks whether the two numbers match, and says which doc they do not.
    """
    rows = []
    for slug, path in discover_docs(workspace):
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        # Heading lines only. Prose that quotes the marker, and the `ORCHDOC:OVERRIDE`
        # comments that explain it, are not headings - so neither is counted, which is the
        # same distinction parse_entries makes.
        heads = [n for n, ln in enumerate(lines, start=1)
                 if orchdoc.ARCHIVED_HEADING_RE.match(ln)
                 and orchdoc.ARCHIVED_ID_RE.search(ln)]
        try:
            entries, _ = orchdoc.parse_entries(lines)
        except Exception:
            # Every heading is then unreachable, which `unreachable_archived` reports by
            # construction with an empty entry list - the honest answer when the parser
            # could not run at all.
            entries = []
        missing = orchdoc.unreachable_archived(lines, entries)
        rows.append({"slug": slug, "in_file": len(heads),
                     "indexed": len(heads) - len(missing), "missing_lines": missing})
    return rows


def _safe_href(url):
    """Only http(s), mailto and in-page anchors become links. Everything else renders as
    text - `javascript:` is the reason, and a scheme allowlist is the only reliable form."""
    u = html.unescape(url).strip()
    if u.startswith("#") or re.match(r"^(https?://|mailto:)", u, re.I):
        return html.escape(u, quote=True)
    return None


# Where a workspace-relative image path is resolved from. Set by `Reader.__init__` and by
# `main`; None in any caller that has no workspace, and then no image renders at all - plain
# text, never a guess, the same direction `xref=None` takes.
ASSET_ROOT = None

IMG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".gif": "image/gif", ".webp": "image/webp"}


AUDIO_TYPES = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
               ".ogg": "audio/ogg"}


def resolve_asset(rel, root=None, types=None, deny=False):
    """A workspace-relative image path -> (absolute Path, posix relpath, content-type), or a
    (None, None, reason) triple saying why not.
    """
    root = root if root is not None else ASSET_ROOT
    if root is None:
        return None, None, "the reader has no workspace to resolve it against"
    u = html.unescape(rel).strip().replace("\\", "/")
    if not u:
        return None, None, "empty path"
    # a scheme, a UNC path, a drive letter, or a server-absolute path: all refused
    if u.startswith(("/", "//", "#")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", u):
        return None, None, "only a path relative to the workspace is allowed, not %r" % u
    if ":" in u or "\x00" in u:
        return None, None, "a colon or NUL is not allowed in the path"
    types = types if types is not None else IMG_TYPES
    ext = os.path.splitext(u)[1].lower()
    if ext not in types:
        return None, None, "%s is not one of %s" % (ext or "no extension",
                                                    ", ".join(sorted(types)))
    root = Path(root).resolve()
    try:
        p = (root / u).resolve()
    except (OSError, ValueError) as ex:
        return None, None, "unreadable path (%s)" % type(ex).__name__
    if not p.is_relative_to(root):
        return None, None, "resolves outside the workspace"
    if deny:
        relp = p.relative_to(root)
        folders = [part.lower() for part in relp.parts[:-1]]
        if any(part in _VIEW_DENY_DIRS for part in folders) \
                or _VIEW_DENY_NAME.search(relp.name) \
                or (".claude" in folders and _VIEW_DENY_CLAUDE_SETTINGS.match(relp.name)):
            return None, None, "refused: that path is, or is named like, a secret"
    if not p.is_file():
        return None, None, "no file at that path"
    return p, p.relative_to(root).as_posix(), types[ext]


def resolve_audio(rel, root=None):
    return resolve_asset(rel, root, types=AUDIO_TYPES, deny=True)


def _is_audio_path(url):
    u = html.unescape(url or "").strip().replace("\\", "/")
    return os.path.splitext(u)[1].lower() in AUDIO_TYPES


def resolve_media(url):
    """Image or audio, by extension. What `_safe_img_src` and the home cache both call."""
    return resolve_audio(url) if _is_audio_path(url) else resolve_asset(url)


def _audio_src_from_code(code_html):
    """An absolute path counts only when it is under the workspace, decided by a string comparison
    BEFORE anything is resolved (the `FileLinks.target` rule); then `resolve_audio` decides
    as it does for `![](x.mp3)`. A refusal adds nothing: a code span is text, not a request
    to embed."""
    u = html.unescape(code_html or "").strip()
    if ASSET_ROOT is None or not _is_audio_path(u) or len(u) > 400 or "\n" in u:
        return None
    if os.sep == "/":
        u = u.replace("\\", "/")              # a path written on Windows, read here
    if re.match(r"^[A-Za-z]:[\\/]", u) or (os.sep == "/" and u.startswith("/")):
        norm = os.path.normcase(os.path.normpath(u))
        rootn = os.path.normcase(os.path.normpath(str(ASSET_ROOT)))
        if not norm.startswith(rootn + os.sep):
            return None
        u = os.path.relpath(norm, rootn).replace(os.sep, "/")
    elif not looks_like_path(u):
        return None
    src, _why = _safe_img_src(u)
    return src


def _audio_player(src):
    name = urllib.parse.unquote(src.rsplit("/", 1)[-1])
    return ('<span class="audio-embed"><audio controls preload="none" src="%s"></audio>'
            '<span class="audio-name">%s</span></span>'
            % (html.escape(src, quote=True), html.escape(name)))


_IMG_SEEN = threading.local()


def _safe_img_src(url):
    """(url, None) for an image that exists, or (None, the reason it does not render)."""
    p, relp, ctype_or_why = resolve_media(url)
    rec = getattr(_IMG_SEEN, "rec", None)
    if rec is not None:
        rec[url] = relp if p is not None else None
    if p is None:
        return None, ctype_or_why
    return ("/audio/" if _is_audio_path(url) else "/img/") + urllib.parse.quote(relp), None


PASTE_DIR = "orchdoc-images"
PASTE_MAX_BYTES = 8 * 1024 * 1024
PASTE_MAGIC = ((b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"),
               (b"GIF87a", ".gif"), (b"GIF89a", ".gif"))
IMAGE_MARK_RE = re.compile(r"\[image:\s*([^\]\s][^\]]*?)\s*\]")


def paste_ext(raw):
    """The extension the BYTES say this image is, or None. Never the name the page sent."""
    for magic, ext in PASTE_MAGIC:
        if raw.startswith(magic):
            return ext
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp"
    return None


def _note_body_html(text, xref=None):
    """A note's text as HTML: inline markdown, with each image marker as the picture.
    The markers are lifted out BEFORE the markdown runs, so a path can never be read as
    emphasis or a link."""
    marks = []

    def lift(m):
        marks.append(m.group(0))
        return "\x00IMG%d\x00" % (len(marks) - 1)
    esc = html.escape(text or "").replace("&lt;", "\x01LT\x01")
    out = _inline(IMAGE_MARK_RE.sub(lift, esc), xref).replace("\x01LT\x01", "&lt;")
    return re.sub(r"\x00IMG(\d+)\x00",
                  lambda m: _image_marks_html(marks[int(m.group(1))]), out)


def _image_marks_html(escaped_text, root=None):
    """Replace each `[image: path]` in ALREADY-ESCAPED note text with the picture itself.
    A path that is not an image inside the workspace stays as the text it was."""
    root = root if root is not None else ASSET_ROOT

    def one(m):
        raw = html.unescape(m.group(1)).replace("\\", "/")
        rel = raw
        if root is not None:
            r = Path(root).resolve().as_posix().rstrip("/") + "/"
            if raw.lower().startswith(r.lower()):
                rel = raw[len(r):]
        src, _why = _safe_img_src(rel)
        if not src:
            return m.group(0)
        # data-mark: the marker exactly as written, so "Remove image" can take out this one.
        return ('<a class="note-img" href="%s" target="_blank" rel="noopener" data-mark="%s">'
                '<img src="%s" alt="pasted image" loading="lazy"></a>'
                % (src, _esc(html.unescape(m.group(0))), src))
    return IMAGE_MARK_RE.sub(one, escaped_text)



VIEW_TYPES = {".md": "markdown", ".markdown": "markdown",
              ".txt": "text", ".py": "text", ".json": "text", ".jsonl": "text",
              ".sh": "text", ".ps1": "text", ".bat": "text", ".cmd": "text",
              ".js": "text", ".mjs": "text", ".cjs": "text", ".ts": "text", ".tsx": "text",
              ".css": "text", ".yml": "text", ".yaml": "text", ".toml": "text",
              ".ini": "text", ".cfg": "text", ".csv": "text", ".tsv": "text", ".log": "text"}
VIEW_MAX_BYTES = 3_000_000
_VIEW_DENY_DIRS = {".git", "secrets", ".secrets"}
# `^\.env` covers `.env` and every `.env.*`.
_VIEW_DENY_NAME = re.compile(
    r"(?i)(^\.env|secret|credential|password|passwd|private[-_]?key|api[-_]?key|"
    r"(?:^|[-_.])(?:oauth[-_]?)?token(?:[-_.]|$))")
# Claude Code's settings files, at ANY depth: every worktree under `.claude/worktrees/` carries
# its own `.claude/settings.local.json`, with the same webhook URLs in it.
_VIEW_DENY_CLAUDE_SETTINGS = re.compile(r"(?i)^settings.*\.json$")


def resolve_viewable(rel, root=None):
    """A workspace-relative text file -> (absolute Path, posix relpath, "markdown"|"text"), or
    (None, None, reason). ⛔ THE SAME ORDER AS `resolve_asset`: refuse the shapes, resolve, THEN
    check containment - so a symlink pointing out of the workspace fails here."""
    root = root if root is not None else ASSET_ROOT
    if root is None:
        return None, None, "the reader has no workspace to resolve it against"
    u = (rel or "").strip().replace("\\", "/")
    if not u:
        return None, None, "empty path"
    if u.startswith(("/", "//", "#")) or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", u):
        return None, None, "only a path relative to the workspace is allowed, not %r" % u
    ext = os.path.splitext(u)[1].lower()
    if ext not in VIEW_TYPES:
        return None, None, "%s is not a text type this viewer opens (%s)" % (
            ext or "no extension", " ".join(sorted(VIEW_TYPES)))
    root = Path(root).resolve()
    try:
        p = (root / u).resolve()
    except (OSError, ValueError) as ex:
        return None, None, "unreadable path (%s)" % type(ex).__name__
    if not p.is_relative_to(root) or p == root:
        return None, None, "resolves outside the workspace"
    relp = p.relative_to(root)
    folders = [part.lower() for part in relp.parts[:-1]]
    if any(part in _VIEW_DENY_DIRS for part in folders) \
            or _VIEW_DENY_NAME.search(relp.name) \
            or (".claude" in folders and _VIEW_DENY_CLAUDE_SETTINGS.match(relp.name)):
        return None, None, "refused: that path is, or is named like, a secret"
    if not p.is_file():
        return None, None, "no file at that path"
    return p, relp.as_posix(), VIEW_TYPES[ext]


def file_href(relposix, frag=""):
    return "/file/" + urllib.parse.quote(relposix) + (
        "#" + urllib.parse.quote(frag) if frag else "")


# Something written as a path: a drive letter, `~/`, `./`, a UNC share, or a word followed by
# a slash. Deliberately NOT anything with a space before its first slash - `git push origin
# origin/main` is a command, not a path.
_PATHISH_RE = re.compile(r"^(?:[A-Za-z]:[\\/]|~[\\/]|\\\\|\.{1,3}[\\/]|[\w.@-]+[\\/])"
                         r"[^\n`<>|\"*?]*$")


def looks_like_path(s):
    s = (s or "").strip()
    return (0 < len(s) <= 400 and "://" not in s and ("/" in s or "\\" in s)
            and bool(_PATHISH_RE.match(s)))


class FileLinks:
    """Where a path in §1 (or in a viewed file) points. ⭐ THE ANSWER IS `resolve_viewable`'S -
    the same function the `/file/` route runs again - so a path becomes a link only when the
    route would serve it, and never otherwise."""

    def __init__(self, root, base_rel="", doc_slugs=None, href_prefix=""):
        self.root = Path(root).resolve()
        self.base_rel = (base_rel or "").strip("/")
        self.doc_slugs = {k.casefold(): v for k, v in (doc_slugs or {}).items()}
        self.href_prefix = href_prefix

    def target(self, raw, is_link=False):
        """("doc", slug, frag) | ("file", relposix, frag) | ("copy", why) | None."""
        u = html.unescape(raw or "").strip()
        if not u or "\n" in u or len(u) > 400:
            return None
        frag = ""
        absolute = bool(re.match(r"^[A-Za-z]:[\\/]", u)) or u.startswith(("\\\\", "~"))
        if is_link and "#" in u and not absolute:
            u, frag = u.split("#", 1)
        if "%" in u:
            u = urllib.parse.unquote(u)
        if not u:
            return None
        if absolute:
            if u.startswith("\\\\"):
                return ("copy", "a network path - not served here; copy the path")
            norm = os.path.normcase(os.path.normpath(os.path.expanduser(u)))
            rootn = os.path.normcase(os.path.normpath(str(self.root)))
            if not norm.startswith(rootn + os.sep):
                return ("copy", "outside the workspace - not served here; copy the path")
            rels = [os.path.relpath(norm, rootn).replace(os.sep, "/")]
        elif u.startswith("/"):
            return ("copy", "an absolute path - not served here")
        else:
            u = u.replace("\\", "/")
            here = posixpath.normpath(posixpath.join(self.base_rel, u)) if self.base_rel \
                else posixpath.normpath(u)
            top = posixpath.normpath(u)
            # A markdown link resolves against the file it is written in; a bare path in
            # backticks is written workspace-relative in these docs. Both are tried.
            rels = [here, top] if is_link else [top, here]
        for rel in dict.fromkeys(rels):
            if rel.casefold() in self.doc_slugs:
                return ("doc", self.doc_slugs[rel.casefold()], frag)
            p, relp, _kind = resolve_viewable(rel, self.root)
            if p is not None:
                return ("file", relp, frag)
        for rel in dict.fromkeys(rels):
            try:
                q = (self.root / rel).resolve()
            except (OSError, ValueError):
                continue
            if q.is_relative_to(self.root) and q.is_dir():
                return ("copy", "a folder - not served here; copy the path")
            if q.is_relative_to(self.root) and q.exists():
                _p, _r, why = resolve_viewable(rel, self.root)
                return ("copy", why)
        if absolute or is_link:
            return ("copy", "not found in this workspace")
        return None

    def doc_href(self, slug, frag):
        f = frag if re.match(r"^[A-Z]{1,2}[0-9]{1,3}[a-z]?$", frag or "") else ""
        return "%s#%s%s" % (self.href_prefix, slug, "/" + f if f else "")


def _copyable(inner_html, why):
    """A path this page will not serve, shown so it can be COPIED. The button copies the
    code element's own text, so what lands on the clipboard is exactly what is on screen."""
    return ('<span class="cpw"><code title="%s">%s</code><button type="button" class="cpbtn" '
            'data-copy title="Copy this path">copy</button></span>'
            % (html.escape(why or "", quote=True), inner_html))


_FENCED_BLOCK_RE = re.compile(r"<pre(?: [^>]*)?><code>.*?</code></pre>", re.S)


def copy_fenced_blocks(html_text):
    """`html_text` with every rendered fenced block wrapped so it carries a Copy button."""
    if not html_text or "<pre" not in html_text:
        return html_text
    return _FENCED_BLOCK_RE.sub(
        lambda m: ('<div class="cpw fcopy"><button type="button" class="cpbtn" data-copy '
                   'title="Copy this block">copy</button>%s</div>' % m.group(0)),
        html_text)


def _links_ctx(xref=None, base_rel="", href_prefix=""):
    """A render context that ALSO turns workspace paths into viewer links. None when the reader
    has no workspace - then every path stays plain text, the same direction `xref=None` takes."""
    if ASSET_ROOT is None:
        return xref
    slugs = {}
    if isinstance(xref, XrefTargets):
        slugs = {("ORCHESTRATOR-DECISIONS-%s.md" % s): s for s in xref.ids}
    fl = FileLinks(ASSET_ROOT, base_rel, slugs, href_prefix)
    if isinstance(xref, XrefTargets):
        ctx = copy.copy(xref)
        ctx.files = fl
        ctx.href_prefix = href_prefix
        return ctx
    return fl


def _inline(s, xref=None, dd=False):
    """Inline markdown on ALREADY-ESCAPED text. Code spans are lifted out first so their
    contents never get bold/italic applied inside them.
    """
    holes = []
    spans = []

    def keep(frag):
        spans.append(frag)
        return "\x01%d\x01" % (len(spans) - 1)

    def stash(m):
        holes.append(m.group(2).strip())
        return "\x00%d\x00" % (len(holes) - 1)

    files = xref.files if isinstance(xref, XrefTargets) else \
        (xref if isinstance(xref, FileLinks) else None)
    xt = xref if isinstance(xref, XrefTargets) else None
    consumed = set()

    s = _CODE_RE.sub(stash, s)
    s = _xref_sub(s, xt, holes, consumed)
    # Bare rule codes (AB9) become links to #rule/AB9. Code spans are already stashed, so a code
    # inside backticks is never linked; the finished link is held out of reach with `keep`.
    if xt is not None:
        s = _rule_sub(s, keep, getattr(xt, "href_prefix", "") or "")
    # Script dropdowns are FOUND here, once code spans are out of reach, and painted last.
    if dd:
        s = _dd_find(s)

    def _unhole(text):
        """Put each code span back, as the backticks it was written with.
        """
        return re.sub(r"\x00(\d+)\x00",
                      lambda mm: ("`%s`" % holes[int(mm.group(1))]) if int(mm.group(1)) < len(holes) else "", text)

    def path_link(t, text_html):
        """Markup for a resolved path. The href is stashed with `keep`, so no later inline
        rule can read an underscore in `/file/a_b_c.py` as the start of italics."""
        if t[0] == "doc":
            return ('<a class="flink fdoc" href="%s" title="Open %s in the reader">%s</a>'
                    % (keep(html.escape(files.doc_href(t[1], t[2]), quote=True)),
                       html.escape(t[1]), text_html))
        return ('<a class="flink" href="%s" target="_blank" rel="noopener" '
                'title="Open %s (read-only)">%s</a>'
                % (keep(html.escape(file_href(t[1], t[2]), quote=True)),
                   keep(html.escape(t[1], quote=True)), text_html))

    def link(m):
        href = _safe_href(m.group(2))
        if not href and _is_audio_path(m.group(2)):
            asrc, awhy = _safe_img_src(m.group(2))
            if not asrc:
                return keep('<span class="noimg">%s<span class="noimg-why">%s</span></span>'
                            % (_unhole(m.group(0)), html.escape(awhy or "not shown")))
            return '<a href="%s" target="_blank" rel="noopener">%s</a> %s' % (
                keep(html.escape(asrc, quote=True)), m.group(1), keep(_audio_player(asrc)))
        if not href:
            if files is not None:
                t = files.target(m.group(2), is_link=True)
                if t and t[0] in ("doc", "file"):
                    return path_link(t, m.group(1))
                if t:
                    return "%s %s" % (m.group(1), keep(_copyable(m.group(2), t[1])))
            return "%s" % m.group(1)
        return '<a href="%s" target="_blank" rel="noopener">%s</a>' % (href, m.group(1))

    def image(m):
        src, why = _safe_img_src(m.group(2))
        if not src:
            return keep('<span class="noimg">%s<span class="noimg-why">%s</span>'
                        '</span>'
                        % (_unhole(m.group(0)), html.escape(why or "not shown")))
        if src.startswith("/audio/"):
            return keep(_audio_player(src))
        alt = m.group(1) or "screenshot"
        return keep('<a class="shot" href="%s" target="_blank" rel="noopener" title="%s">'
                    '<img src="%s" alt="%s" loading="lazy"></a>'
                    % (src, alt, src, alt))

    s = _IMG_RE.sub(image, s)
    s = _LINK_RE.sub(link, s)
    s = _AUTOLINK_RE.sub(_autolink, s)
    s = _BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = _strike_html(s)
    s = _ITAL_RE.sub(r"<em>\1</em>", s)
    s = _ITAL2_RE.sub(r"<em>\1</em>", s)
    s = _restore_allowed(s)
    for i, c in enumerate(holes):
        code = "<code>%s</code>" % c
        if files is not None and i not in consumed and looks_like_path(html.unescape(c)):
            t = files.target(c)
            if t and t[0] in ("doc", "file"):
                code = path_link(t, code)
            elif t:
                code = _copyable(c, t[1])
        if i not in consumed:
            asrc = _audio_src_from_code(c)
            if asrc:
                code = code + " " + _audio_player(asrc)
        s = s.replace("\x00%d\x00" % i, code)
    # Spans can nest (a path link's stashed href lives inside a stashed fragment), so restore
    # until none are left - bounded by the number of spans, since each pass restores at least one.
    for _ in range(len(spans) + 1):
        if "\x01" not in s:
            break
        for i, frag in enumerate(spans):
            s = s.replace("\x01%d\x01" % i, frag)
    if "\x00" in s:
        s = re.sub(r"\x00(\d+)\x00",
                   lambda mm: ("<code>%s</code>" % holes[int(mm.group(1))]) if int(mm.group(1)) < len(holes) else "", s)
    return _dd_paint(s) if dd else s


_HEAD_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_HR_RE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_ULI_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OLI_RE = re.compile(r"^(\s*)(\d+)[.)]\s+(.*)$")
_BOX_RE = re.compile(r"^\[([ xX])\]\s*(.*)$")
_LABEL_LINE_RE = re.compile(r"^(?:\*\*)?[A-Za-z][A-Za-z ]{0,20}:(?:\*\*)?$")
# A line that opens with Current: or Proposed: is a label line, with or without text after it.
_CUR_PROP_RE = re.compile(r"^(?:\*\*)?(?:Current|Proposed)\b[^:\n]{0,12}:")
_QUOTE_RE = re.compile(r"^\s*&gt;\s?(.*)$")
# An HTML comment is markup, not prose - GitHub and Obsidian both hide it. These docs use it
# for orchdoc's generated-region markers and for provenance notes, so DROPPING it would lose
# real information. It is dimmed instead: still there, visibly not body text.
_CMT_RE = re.compile(r"^\s*&lt;!--(.*?)--&gt;\s*$", re.S)


def md_to_html(text, xref=None, script=False):
    """A focused markdown renderer for what the OrchDocs actually contain.

    Not a general implementation - deliberately. It covers fences, tables, headings, quotes,
    nested lists, task checkboxes, and the inline set, because that is what these documents
    use. Anything it does not recognise falls through as an escaped paragraph, which is the
    safe direction: unrendered markdown is readable, mangled markdown is not.
    """
    if not text:
        return ""
    raw = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    blocks, buf, fence, fbuf = [], [], False, []
    start, fstart = 1, 1
    for n, ln in enumerate(raw, 1):
        m = orchdoc.is_fence_line(ln)
        if not fence and m:
            blocks.append(("md", buf, start)); buf = []
            fence, fbuf, fstart = True, [], n
            continue
        if fence:
            if m:
                blocks.append(("code", fbuf, fstart)); fence = False; fbuf = []
                start = n + 1
            else:
                fbuf.append(ln)
            continue
        buf.append(ln)
    if fence:
        blocks.append(("code", fbuf, fstart))
    blocks.append(("md", buf, start))

    out = []
    for kind, body, first in blocks:
        if kind == "code":
            if body:
                out.append("<pre%s><code>%s</code></pre>"
                           % (_src_attr(first if script else None),
                              html.escape("\n".join(body))))
            continue
        out.append(_render_md_block([html.escape(l) for l in body], xref,
                                    line0=first if script else None, dd=script))
    # Notes last, over the whole page: one can open in one block and close in another.
    return _pn_paint("".join(out)) if script else "".join(out)


def _src_attr(n):
    """The source-line attribute, or nothing - so a render without line numbers is unchanged."""
    return ' data-src-line="%d"' % n if n is not None else ""



_DD_RE = re.compile(r"\[\[((?:(?!\[\[|\]\]).)*)\]\]", re.S)
_DD_OPEN, _DD_CLOSE, _DD_SEP = "\x02", "\x03", "\x04"
_DD_TAG_SPLIT = re.compile(r"(<[^>]*>)")
_DD_TEXT_SPLIT = re.compile("([\x02\x03\x04])")
_DD_MARK = {_DD_OPEN: "[[", _DD_CLOSE: "]]", _DD_SEP: "|"}


def _dd_find(s):
    return _DD_RE.sub(lambda m: _DD_OPEN + m.group(1).replace("|", _DD_SEP) + _DD_CLOSE, s)


def _dd_paint(s):
    if _DD_OPEN not in s:
        return s
    out, inside = [], False
    for part in _DD_TAG_SPLIT.split(s):
        if part.startswith("<"):
            for k, v in _DD_MARK.items():
                part = part.replace(k, v)
            out.append(part)
            continue
        for piece in _DD_TEXT_SPLIT.split(part):
            if piece in _DD_MARK:
                out.append('<span class="dd-mk">%s</span>' % _DD_MARK[piece])
                inside = piece != _DD_CLOSE
            elif piece:
                out.append('<span class="dd-op">%s</span>' % piece if inside else piece)
    return "".join(out)



_PN_MARK_RE = re.compile(r"\{\{\{|\}\}\}")


def _pn_wrap(t):
    return '<span class="pn">%s</span>' % t if t else ""


def _pn_paint(h):
    if "{{{" not in h:
        return h
    parts = _DD_TAG_SPLIT.split(h)          # even indexes are text, odd are tags
    marks, opened = {}, None
    for k in range(0, len(parts), 2):
        for m in _PN_MARK_RE.finditer(parts[k]):
            if m.group(0) == "{{{" and opened is None:
                opened = (k, m.start(), m.end())
            elif m.group(0) == "}}}" and opened is not None:
                marks.setdefault(opened[0], []).append(opened[1:])
                marks.setdefault(k, []).append((m.start(), m.end()))
                opened = None
    if not marks:
        return h
    out, inside = [], False
    for k, part in enumerate(parts):
        if k % 2:
            out.append(part)
            continue
        pos = 0
        for a, b in sorted(marks.get(k, ())):
            out.append(_pn_wrap(part[pos:a]) if inside else part[pos:a])
            out.append(_pn_wrap(part[a:b]))
            inside = part[a:b] == "{{{"
            pos = b
        out.append(_pn_wrap(part[pos:]) if inside else part[pos:])
    return "".join(out)


def script_diff(base, text):
    return TEXT.diff(base, text, paint=_pn_paint)


def _close_to(stack, out, depth):
    while len(stack) > depth:
        out.append("</li></%s>" % stack.pop())


def _render_md_block(lines, xref=None, line0=None, dd=False):
    """`line0` is the 1-based source line of `lines[0]`; given, every block says where it
    starts. `dd` turns on dropdown painting. Both default off, which is the OrchDoc render."""
    out, stack, para, i, blank = [], [], [], 0, False
    pstart = [0]
    sub = [None, "", ""]

    def submark(t, nested=""):
        if not orchdoc.box_asks_for_approval(html.unescape(t), nested):
            if not re.sub(r"~~.*?~~", "", html.unescape(t)).strip():
                return ""
            return '<span class="subdo" data-sub="%s"></span>' % t
        return '<span class="subap" data-sub="%s"></span>' % t

    def at(k):
        return _src_attr(line0 + k if line0 is not None else None)

    def inl(s):
        return _inline(s, xref, dd)

    def flush_para():
        if para:
            pics = _pictures_block(para, inl, at(pstart[0]))
            out.append(pics if pics is not None
                       else "<p%s>%s</p>" % (at(pstart[0]), inl(" ".join(para))))
            del para[:]

    def flush_all():
        flush_para()
        _close_to(stack, out, 0)

    while i < len(lines):
        ln = lines[i]

        if not ln.strip():
            flush_para()
            blank = True
            i += 1
            continue
        was_blank, blank = blank, False

        mc = _CMT_RE.match(ln)
        if mc:
            flush_all()
            out.append('<div class="cmt"%s>%s</div>' % (at(i), mc.group(1).strip()))
            i += 1
            continue

        m = _HEAD_RE.match(ln)
        if m:
            flush_all()
            lvl = min(6, len(m.group(1)) + 2)
            out.append("<h%d%s>%s</h%d>"
                       % (lvl, at(i), inl(m.group(2).strip()), lvl))
            i += 1
            continue

        if _HR_RE.match(ln):
            flush_all()
            out.append("<hr%s>" % at(i))
            i += 1
            continue

        # Tables: a header row followed by a |---|---| separator.
        if "|" in ln and i + 1 < len(lines) and re.match(
                r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$", lines[i + 1]):
            flush_all()
            out.append(_render_table(lines, i, xref, at(i), dd))
            while i < len(lines) and "|" in lines[i]:
                i += 1
            continue

        q = _QUOTE_RE.match(ln)
        if q:
            in_item = (bool(stack) and len(ln) - len(ln.lstrip()) >= 2 and i > 0
                       and bool(lines[i - 1].strip()))
            if not in_item:
                flush_all()
            qb, q0 = [], i
            while i < len(lines):
                qm = _QUOTE_RE.match(lines[i])
                if qm:
                    qb.append(qm.group(1))
                    i += 1
                elif lines[i].strip() and not in_item and not _ULI_RE.match(lines[i]):
                    qb.append(lines[i].strip())
                    i += 1
                else:
                    break
            # Each quoted line was consumed in order, so qb[k] is source line q0 + k.
            out.append("<blockquote%s>%s</blockquote>"
                       % (at(q0), _render_md_block(
                           qb, xref, line0 + q0 if line0 is not None else None, dd)))
            continue

        mu, mo = _ULI_RE.match(ln), _OLI_RE.match(ln)
        if mu or mo:
            flush_para()
            indent = len((mu or mo).group(1).replace("\t", "    "))
            depth = indent // 2 + 1
            tag = "ul" if mu else "ol"
            text = mu.group(2) if mu else mo.group(3)

            while len(stack) > depth:
                _close_to(stack, out, len(stack) - 1)
            if len(stack) == depth and stack and stack[-1] != tag:
                _close_to(stack, out, len(stack) - 1)
            if len(stack) < depth:
                while len(stack) < depth:
                    out.append("<%s%s>" % (tag, at(i)))
                    stack.append(tag)
            else:
                out.append("</li>")
            cls = ""
            b = _BOX_RE.match(text)
            if b:
                checked = b.group(1).lower() == "x"
                cls = ' class="task %s"' % ("on" if checked else "off")
                text = ('<span class="box">%s</span> %s'
                        % ("&#10003;" if checked else "&#9744;",
                           inl(b.group(2))))
                mark = not checked and not dd and b.group(2).strip()
            else:
                text, mark = inl(text), ""
            out.append("<li%s%s>%s" % (cls, at(i), text))
            sub[0] = None
            if mark:
                nested = orchdoc.box_nested_text(lines, i)
                out.append(submark(mark, nested))   # "" for a box that asks nothing; see submark
                sub[0], sub[1], sub[2] = len(out) - 1, mark, nested
            i += 1
            continue

        if stack:
            if was_blank and len(ln) - len(ln.lstrip()) < 2:
                _close_to(stack, out, 0)
                if not para:
                    pstart[0] = i
                para.append(ln.strip())
                i += 1
                continue
            if sub[0] is not None and sub[0] == len(out) - 1:
                # Still the open sub-item's own text: in before its marker, and into its text.
                out.insert(sub[0], " " + inl(ln.strip()))
                sub[0] += 1
                sub[1] += " " + ln.strip()
                out[sub[0]] = submark(sub[1], sub[2])
            else:
                nxt = lines[i + 1] if i + 1 < len(lines) else ""
                is_label = _CUR_PROP_RE.match(ln.strip()) or (
                    _LABEL_LINE_RE.match(ln.strip()) and _QUOTE_RE.match(nxt))
                brk = "<br>" if is_label and not (
                    out and out[-1].endswith("</blockquote>")) else " "
                out.append(brk + inl(ln.strip()))
            i += 1
            continue

        if not para:
            pstart[0] = i
        para.append(ln.strip())
        i += 1

    flush_all()
    return "".join(out)


_PICS_HEAD_RE = orchdoc.PICTURES_HEAD_RE
_PICS_LINE_RE = orchdoc.PICTURES_LINE_RE


def _pictures_block(lines, inl, attr=""):
    """The folded gallery for one paragraph, or None when the paragraph is not one."""
    m = _PICS_HEAD_RE.match(lines[0])
    imgs = lines[1:]
    if not m or not imgs or not all(_PICS_LINE_RE.match(l) for l in imgs):
        return None
    figs = []
    for l in imgs:
        cap = _IMG_RE.match(l).group(1)
        figs.append("<figure>%s%s</figure>"
                    % (inl(l), "<figcaption>%s</figcaption>" % cap if cap else ""))
    what = m.group(1).strip()
    return ('<details class="pics"%s><summary><b>%d picture%s</b>%s'
            '<span class="pics-hint">click to show</span></summary>'
            '<div class="pics-grid">%s</div></details>'
            % (attr, len(imgs), "" if len(imgs) == 1 else "s",
               (": " + inl(what)) if what else "", "".join(figs)))


def _split_row(ln):
    s = ln.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", s)]


def _render_table(lines, i, xref=None, attr="", dd=False):
    head = _split_row(lines[i])
    rows = []
    j = i + 2
    while j < len(lines) and "|" in lines[j]:
        rows.append(_split_row(lines[j]))
        j += 1
    h = "".join("<th>%s</th>" % _inline(c, xref, dd) for c in head)
    body = "".join(
        "<tr>%s</tr>" % "".join("<td>%s</td>" % _inline(c, xref, dd) for c in r)
        for r in rows)
    return ('<div class="tw"%s><table><thead><tr>%s</tr></thead><tbody>%s</tbody>'
            "</table></div>" % (attr, h, body))


# ==========================================================================================
# HTML
# ==========================================================================================

THEME_KEY = "claude-orchdoc-reader-theme"
SIZE_KEY = "claude-orchdoc-reader-textsize"


FS_OLD_BODY_PX = 14.0     # what `body` was, and what step -2 still is
FS_BODY_REM = 0.875       # 14px against the 16px root this stylesheet was written against
PT_PX = 4.0 / 3.0
FS_BUMP_PT = 2.0
FS_STEPS = (-2, -1, 0, 1, 2)   # offsets from the NEW default, which is step 0
FS_DEFAULT = 0


def fs_body_px(step=FS_DEFAULT):
    """Rendered body text, in px, at a step. Step 0 is the old size plus FS_BUMP_PT."""
    return FS_OLD_BODY_PX + (FS_BUMP_PT + step) * PT_PX


def fs_root_px(step=FS_DEFAULT):
    """The root size that puts body text at `fs_body_px(step)`; every rem follows it."""
    return fs_body_px(step) / FS_BODY_REM


def _px(v):
    return ("%.3f" % v).rstrip("0").rstrip(".") + "px"


# The default lives on bare :root so a page with NO stored choice - and a page whose storage
# throws - still gets the new size. The per-step rules only override it.
FS_CSS = (
    ":root{--fs:%s}\n" % _px(fs_root_px(FS_DEFAULT))
    + "html{font-size:var(--fs)}\n"
    + "".join(':root[data-fs="%d"]{--fs:%s}\n' % (s, _px(fs_root_px(s)))
              for s in FS_STEPS))

def _pref_boot_js(key, attr, values):
    """Stamp ONE stored preference onto <html> before anything paints.
    """
    vals = json.dumps(list(values))
    a = json.dumps(attr)
    return ("(function(){var v=null;try{v=window.localStorage.getItem(%s);}catch(e){v=null;}"
            "var r=document.documentElement;"
            "if(%s.indexOf(v)>=0){r.setAttribute(%s,v);}"
            "else{r.removeAttribute(%s);}})();" % (json.dumps(key), vals, a, a))


def _pref_wire_js(key, attr, setter, values, default):
    """Click-to-change plus aria-pressed for ONE preference. Same contract as the boot half.

    Applying the attribute is separate from persisting it, so a storage write that throws
    still leaves the page on the value just picked - it simply will not be remembered.
    `default` is stored as ABSENCE: the attribute is removed and the key deleted, so the
    default always comes from the bare `:root` rule and never from a written value.
    """
    return ("(function(){var K=%s,A=%s,S=%s,V=%s,D=%s;"
            "function cur(){var v=null;try{v=window.localStorage.getItem(K);}catch(e){v=null;}"
            "return V.indexOf(v)>=0?v:D;}"
            "function paint(){var c=cur(),b=document.querySelectorAll(\"[\"+S+\"]\");"
            "for(var i=0;i<b.length;i++){"
            "b[i].setAttribute(\"aria-pressed\",b[i].getAttribute(S)===c?\"true\":\"false\");}}"
            "function set(v){var r=document.documentElement;"
            "if(v===D){r.removeAttribute(A);}else{r.setAttribute(A,v);}"
            "try{if(v===D){window.localStorage.removeItem(K);}"
            "else{window.localStorage.setItem(K,v);}}catch(e){}"
            "paint();}"
            "document.addEventListener(\"click\",function(ev){"
            "var t=ev.target&&ev.target.closest?ev.target.closest(\"[\"+S+\"]\"):null;"
            "if(t){set(t.getAttribute(S));}});"
            "paint();})();"
            % (json.dumps(key), json.dumps(attr), json.dumps(setter),
               json.dumps(list(values)), json.dumps(default)))


THEME_BOOT_JS = _pref_boot_js(THEME_KEY, "data-theme", ["light", "dark"])

# Applying the attribute is separate from persisting it, so a storage write that throws
# still leaves the page on the theme just picked - it simply will not be remembered.
THEME_WIRE_JS = _pref_wire_js(THEME_KEY, "data-theme", "data-theme-set",
                              ["auto", "light", "dark"], "auto")

# The text-size control is the SAME pair, called with a different key, attribute and
# value set. Its steps come from FS_STEPS, so a step can never be offered by a button
# that no CSS rule answers.
SIZE_VALUES = [str(v) for v in FS_STEPS]
SIZE_BOOT_JS = _pref_boot_js(SIZE_KEY, "data-fs", SIZE_VALUES)
SIZE_WIRE_JS = _pref_wire_js(SIZE_KEY, "data-fs", "data-fs-set",
                             SIZE_VALUES, str(FS_DEFAULT))

NOTE_COLOR_KEY = "claude-orchdoc-reader-notecolor"
NOTE_COLOR_DEFAULT = "#FFEBAD"   # the palette's --pnote (dark) and --pnotebg (light)

NOTE_BOOT_JS = (
    "(function(){var v=null;try{v=window.localStorage.getItem(%s);}catch(e){v=null;}"
    "var r=document.documentElement;"
    "if(typeof v===\"string\"&&/^#[0-9A-F]{6}$/.test(v)&&v!==%s){"
    "r.setAttribute(\"data-pn\",\"1\");r.style.setProperty(\"--pn-user\",v);}"
    "else{r.removeAttribute(\"data-pn\");r.style.removeProperty(\"--pn-user\");}})();"
    % (json.dumps(NOTE_COLOR_KEY), json.dumps(NOTE_COLOR_DEFAULT)))
_include("css")


def _esc(s):
    return html.escape(s or "", quote=True)


def render_notes_html(it, xref=None):
    rows = []
    for n in it.get("notes") or ():
        instruct = (n.get("kind") or "NOTE").upper() == "INSTRUCTION"
        seen = ""
        if instruct:
            seen = ('<span class="note-ack hit">%s</span>' % _esc(n["ack"])
                    if (n.get("ack") or "").startswith("deleted by ") else
                    '<span class="note-ack hit">seen by %s</span>' % _esc(n["ack"])
                    if n.get("ack") else
                    '<span class="note-ack wait">not acknowledged yet</span>')
        _fold = instruct and bool(n.get("ack"))
        head = ('<span class="note-id">%s</span><span class="note-who">%s</span>'
                '<span class="note-when">%s</span>'
                '<span class="note-rec">Recorded</span>%s'
                % (_esc(n["nid"]),
                   ("Instruction to %s from %s" % (_esc(it["doc"]), _esc(n["who"])))
                   if instruct else ("Note from %s" % _esc(n["who"])),
                   _esc(n["when"]), seen))
        _real = orchdoc.note_display(n)
        body = '<div class="note-b" data-raw="%s">%s</div>' % (
            _esc(_real), _note_body_html(_real, xref))
        inner = (('<details class="note-fold"><summary class="note-h">%s'
                  '<span class="note-caret" aria-hidden="true">\u25b8</span></summary>%s'
                  '</details>') % (head, body)
                 if _fold else '<div class="note-h">%s</div>%s' % (head, body))
        rows.append('<div class="note%s" data-nid="%s" data-kind="%s">%s</div>'
                    % (" instruct" if instruct else "", _esc(n["nid"]),
                       "instruction" if instruct else "note", inner))
    return ('<section class="notes%s" data-notes-for="%s" data-notes-doc="%s" '
            'data-notes-id="%s">%s</section>'
            % ("" if rows else " empty", _esc(it["dom"]), _esc(it["doc"]), _esc(it["id"]),
               "".join(rows)))


_ATTEST_P = re.compile(
    r"(?s)(<p>(?:(?!</p>).)*?<strong>Attested-by:</strong>(?:(?!</p>).)*?</p>\s*)+")


def fold_attestations(html_text):
    """Wrap each run of rendered Attested-by paragraphs in a collapsed <details>.

    #: failure-value: html_text unchanged   # a run this cannot identify renders exactly as
    #                                         before. An unfolded attestation is verbose; a
    #                                         swallowed one is a lost record, so the fallback
    #                                         direction is deliberate.
    """
    if not html_text:
        return html_text

    def _wrap(m):
        block = m.group(0)
        n = block.count("<strong>Attested-by:</strong>")
        if n < 1:
            return block
        return ('<details class="attest"><summary>%d attestation%s</summary>%s</details>'
                % (n, "" if n == 1 else "s", block))

    return _ATTEST_P.sub(_wrap, html_text)


def plain_title(t):
    """A title with its markdown links shown as their text (a Do-today tag links its item)."""
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", t or "")


def render_header_controls(it):
    """Neither is drawn on an archived item; the Do-today button is not drawn on a §2.0 item, which
    is the list itself."""
    if it.get("archived") or it.get("today"):
        return ""
    import priority as _p
    d, i = _esc(it["doc"]), _esc(it["id"])
    out = []
    if not it.get("today"):
        tagged = it.get("today_tag") or ""
        out.append(
            '<button type="button" class="nbtn dt-btn%s" data-dotag="%s" data-doc="%s" '
            'data-id="%s" data-ntag="%s" data-text="%s" title="%s">%s</button>'
            % (" on" if tagged else "", "remove" if tagged else "add", d, i, _esc(tagged),
               _esc(today_tag_text(it["doc"], it["id"], it["title"][:100])),
               "On your Do today list. Click to take it off." if tagged
               else "Put this item on your Do today list.",
               "Remove from Do today" if tagged else "Do today"))
    out.append(
        '<select class="prio-sel" data-doc="%s" data-id="%s" aria-label="Set priority" '
        'title="Set this item\'s priority. NOW is class A, High B, Medium / Low / Hold for '
        'Review C, Don\'t do D (archives it).">'
        '<option value=""%s>Priority...</option>%s</select>'
        % (d, i, "" if it.get("prio_choice") else " selected",
           "".join('<option value="%s"%s>%s (%s)</option>'
                   % (_esc(c), " selected" if it.get("prio_choice") == c else "", _esc(c),
                      _p.CHOICE_CLASS[c]) for c in _p.CHOICES)))
    import reader_status as _rs
    if _rs.offer(it):
        for ch in _rs.choices(it):
            tip = ("Mark this item %s without asking a session to do it. You are asked to "
                   "confirm first, and can undo it until the page is reloaded." % _rs.LABEL_FOR[ch])
            if ch == "defer":
                tip = ("Take this item off your plate without closing it. It stays where it is, "
                       "marked Deferred. You are asked to confirm first.")
            elif ch == "back":
                tip = ("Set this deferred item to Open again. You are asked to confirm first.")
            left = it.get("todo_left") or 0 if ch == "done" and _rs.is_todo(it["id"]) else 0
            wait = (' title="%d box%s still open. Click to close it anyway."'
                    % (left, " is" if left == 1 else "es are")) if left else ' title="%s"' % tip
            out.append(
                '<button type="button" class="nbtn mk-btn%s" data-mark="%s" data-doc="%s" '
                'data-id="%s" data-title-on="%s"%s>%s'
                "</button>" % (" mk-wait" if left else "", ch, d, i, tip, wait,
                               _rs.LABEL_FOR[ch]))
    return '<span class="hdr-acts">%s</span>' % "".join(out)


def _lv_class(level):
    """CSS class suffix that colours Critical and High (the human's and proposed alike)."""
    return {"Critical": " lv-critical", "High": " lv-high", "NOW": " lv-now"}.get(level or "", "")


def render_proposal_badge(lv):
    """Empty for the human's own mark (the `Priority:` tag covers it) and for an entry with no
    level. A Critical or High proposal with no valid category is shown as unranked, because
    it does not rank."""
    if not lv or lv.get("mine"):
        return ""
    lvl = lv["level"]
    cat = lv.get("category") or ""
    ranks = lvl not in ("Critical", "High") or bool(cat and lv.get("what"))
    text = "%s? proposed by %s%s" % (lvl, lv.get("proposer") or "?",
                                     (", " + cat) if cat else "")
    if not ranks:
        text += ", no category, not ranked"
    title = "%s's proposal, not your mark. %s%s" % (
        lv.get("proposer") or "An orchestrator", (cat + ": ") if cat else "", lv.get("what") or "")
    return ('<span class="tag lv-prop%s" title="%s">%s</span>'
            % (_lv_class(lvl), _esc(title.strip()), _esc(text)))


def render_entry_html(it, show_doc=False, xref=None):
    """One entry, as it appears in the reading pane."""
    tags = []
    if it["plate"]:
        tags.append('<span class="tag plate">ON YOUR PLATE</span>')
        if it.get("prio_mine"):
            tags.append('<span class="tag pnow">\u2b50 YOU MARKED THIS NOW</span>')
        elif it.get("prio_why"):
            tags.append('<span class="tag pwhy">%s</span>' % _esc(it["prio_why"]))
    if it["status"]:
        tags.append('<span class="tag %s">%s</span>' % (it["sclass"], _esc(it["status"])))
        if it.get("open_boxes"):
            tags.append('<span class="tag open">%d BOX%s STILL OPEN</span>'
                        % (it["open_boxes"], "" if it["open_boxes"] == 1 else "ES"))
    else:
        tags.append('<span class="tag">no status field</span>')
    if it["owner"]:
        tags.append('<span class="tag">owner: %s</span>' % _esc(it["owner"]))
    if it["archived"]:
        tags.append('<span class="tag">archived</span>')
    tags.append('<span class="tag">%s</span>' % _esc(it["section"]))
    if show_doc:
        tags.insert(0, '<span class="tag">%s</span>' % _esc(it["doc"]))
    if it.get("today"):
        tags.insert(0, render_today_tags(it["today"]))
    if it.get("prio_choice"):
        tags.append('<span class="tag prio-%s%s" title="Priority class %s, set by you">'
                    "Priority: %s</span>"
                    % (_esc(it["prio_class"].lower()), _lv_class(it["prio_choice"]),
                       _esc(it["prio_class"]), _esc(it["prio_choice"])))
    elif it.get("prio_level"):
        badge = render_proposal_badge(it["prio_level"])
        if badge:
            tags.append(badge)
    tags.append(render_header_controls(it))
    title_html = _esc(plain_title(it["title"]) if it.get("today") or it["kind"] == "N"
                       else it["title"])

    return (
        '<article class="entry" id="%s" data-doc="%s" data-id="%s" data-status="%s" '
        'data-sclass="%s" data-plate="%d" data-kind="%s" '
        'data-today="%d"%s%s%s data-hay="%s">'
        '<h2 class="et"><span class="eid">%s</span> <span>%s</span></h2>'
        '<div class="meta">%s</div>'
        "%s%s"
        '<div class="md">%s</div>'
        "</article>"
        % (_esc(it["dom"]), _esc(it["doc"]), _esc(it["id"]), _esc(it["status"] or ""),
           it["sclass"], 1 if it["plate"] else 0, _esc(it["kind"]),
           1 if it.get("today") else 0,
           # The server's decision that this is an instruction item; the page only reads it.
           (' data-ins-item="1" data-ins-count="%d"' % it.get("ins_count", 0))
           if it.get("ins_item") else "",
           _prio_attr(it), _deferred_attr(it),
           _esc((it["id"] + " " + it["title"]).lower()),
           _esc(it["id"]), title_html or "<em>(untitled)</em>",
           "".join(tags), render_today_buttons(it), render_notes_html(it, xref),
           copy_fenced_blocks(fold_attestations(md_to_html(it["md"], xref)))))


def is_lazy_entry(it):
    """Whether the doc view sends this entry as its heading only, its text drawn when opened."""
    if it.get("archived") or re.match(r"^\W*§\s*99\b", it.get("section") or ""):
        return True
    if (it.get("plate") or it.get("today") or it.get("ins_item") or it.get("todo_left")
            or it.get("open_boxes")):
        return False
    return it.get("sclass") == "done" or it.get("kind") == "F"


def render_entry_stub(it, show_doc=False):
    """`render_entry_html` without the text and the notes: what the doc view sends for an entry
    that `is_lazy_entry`. `data-lazy` tells the page to fetch the rest."""
    full_head = render_entry_html(dict(it, md="", notes=[]), show_doc=show_doc)
    cut = full_head.find('<div class="md">')
    head = full_head[:cut] if cut >= 0 else full_head
    # The notes block of an entry with no notes, which `render_entry_html` made, is dropped too:
    # its Add-note and Instruct buttons come with the full entry.
    nb = head.find('<section class="notes')
    if nb >= 0:
        head = head[:nb]
    head = head.replace('<article class="entry" ', '<article class="entry lazy" data-lazy="1" ', 1)
    head = re.sub(r'<span class="hdr-acts">.*?</span>', "", head, count=1, flags=re.S)
    return (head + '<div class="md lazy-md"><p class="lazy-note"><button type="button" '
            'class="nbtn lz-open" data-lz-open="1" title="Draw the text and notes of this entry '
            'here. Resolved entries, findings and &sect;99 are drawn as headings until opened, '
            'so the page stays fast.">Show the text</button></p></div></article>')


def lazy_plain(text):
    """The text of an entry's markdown as the page would show it, roughly: lower case, runs of
    white space as one, and the marks of bold, code and links taken out, for `/match`."""
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text or "")
    t = re.sub(r"\*\*|__|`|^#+\s*|^\s*[-*]\s+|^\s*>\s?", " ", t, flags=re.M)
    return re.sub(r"\s+", " ", t).lower()


def lazy_match(d, term):
    """Ids of the lazily sent entries of doc model `d` whose text holds `term` (as typed, lower
    case), so the page's filter can show them though it does not hold their text."""
    t = re.sub(r"\s+", " ", (term or "").strip().lower())
    if not t:
        return []
    return [eid for eid, raw, plain in _lazy_hays(d) if t in raw or t in plain]


_PLAIN = {}


def _lazy_hays(d):
    got = _PLAIN.get(id(d))
    if got is not None and got[0] is d:
        return got[1]
    rows = []
    for i, (hay, _lc) in zip(d["entries"], _doc_hays(d)):
        if not is_lazy_entry(i):
            continue
        i = cold_item(d, i)
        notes = " ".join(orchdoc.note_display(n) for n in i.get("notes") or ())
        rows.append((i["id"], hay.lower(),
                     lazy_plain("%s %s %s %s" % (i["id"], i["title"], i["md"], notes))))
    for k in [k for k, v in list(_PLAIN.items()) if v[0].get("slug") == d.get("slug")]:
        _PLAIN.pop(k, None)
    _PLAIN[id(d)] = (d, rows)
    return rows


def render_nav_item(it, show_doc=False):
    lead = ("%s %s" % (it["doc"], it["id"])) if show_doc else it["id"]
    done_today = bool(it.get("today") and it["today"]["done_today"])
    return (
        '<button type="button" class="ebtn%s" data-goto="%s" data-doc="%s" data-id="%s" '
        'data-status="%s" data-sclass="%s" data-plate="%d" '
        'data-kind="%s" data-today="%d"%s%s data-hay="%s">'
        '<span class="dot %s"></span><span class="eid">%s</span>'
        '<span class="etitle">%s</span>%s</button>'
        % (" donetoday" if done_today else "",
           _esc(it["dom"]), _esc(it["doc"]), _esc(it["id"]), _esc(it["status"] or ""),
           it["sclass"], 1 if it["plate"] else 0, _esc(it["kind"]),
           1 if it.get("today") else 0, _prio_attr(it), _deferred_attr(it),
           _esc((it["id"] + " " + it["title"]).lower()),
           "done" if done_today else it["sclass"], _esc(lead),
           _esc(plain_title(it["title"]) if it.get("today") or it["kind"] == "N" else it["title"]),
           _nav_level(it) + ('<span class="pin">YOU</span>' if it["plate"] else "")))


PRIO_FILTERS = (("Critical|High", "Critical/High"), ("NOW", "NOW"), ("Critical", "Critical"),
                ("High", "High"), ("Medium", "Medium"), ("Low", "Low"),
                ("Hold for Review", "Hold for Review"), ("Don't do", "Don't do"),
                ("none", "No priority set"))


def is_deferred(it):
    return not it.get("archived") and (it.get("status") or "").upper() == "DEFERRED"


def _deferred_attr(it):
    """` data-deferred="1"`, left out on every other entry."""
    return ' data-deferred="1"' if is_deferred(it) else ""


def _prio_attr(it):
    """` data-prio="High"` for an entry whose badge shows a level (the human's mark or a proposal), else
    "". Left out rather than sent empty: most entries have no level."""
    lv = it.get("prio_level")
    return ' data-prio="%s"' % _esc(lv["level"]) if lv and lv.get("level") else ""


def _nav_level(it):
    """Only for those levels, so the rail stays quiet for the rest.
    """
    lv = it.get("prio_level")
    if not lv or lv["level"] not in ("Critical", "High", "NOW"):
        return ""
    if not lv["mine"] and lv["level"] in ("Critical", "High") \
            and not (lv.get("category") and lv.get("what")):
        return ""                      # a proposal that does not rank gets no chip
    short = {"Critical": "CRIT", "High": "HIGH", "NOW": "NOW"}[lv["level"]]
    return ('<span class="plv%s%s" title="%s">%s%s</span>'
            % (_lv_class(lv["level"]), "" if lv["mine"] else " lv-prop",
               "Your mark" if lv["mine"] else "Proposed by %s" % _esc(lv.get("proposer") or "?"),
               short, "" if lv["mine"] else "?"))


def render_links_block(model, xref=None):
    """(nav_html, body_html) for the doc's §1, or ("", "") when it has none.
    """
    lk = model.get("links")
    if not lk:
        return "", ""
    dom = "links-%s" % model["slug"]
    inner = copy_fenced_blocks(md_to_html(lk["md"], _links_ctx(xref)))
    n = inner.count("<a ")
    sub = (' <span class="lsub">%s</span>' % _esc(lk["suffix"])) if lk.get("suffix") else ""
    nav = ('<button type="button" class="lbtn" data-links="%s" title="Open this doc\'s §1 '
           'Links and docs">§1 Links and docs<span class="cnt">%d link%s</span></button>'
           % (dom, n, "" if n == 1 else "s"))
    body = ('<details class="links" id="%s"><summary>§1 Links and docs%s '
            '<span class="cnt">&middot; %d link%s &middot; paths open read-only</span></summary>'
            '<div class="md">%s</div></details>'
            % (dom, sub, n, "" if n == 1 else "s",
               inner or '<p class="hint">The section is there and empty.</p>'))
    return nav, body


def render_status_legend():
    members = {}
    for status, cls in STATUS_CLASS.items():
        members.setdefault(cls, []).append(status)
    pills = ['<span class="tag plate" title="%s">ON YOUR PLATE</span>'
             % _esc("Waiting on %s: an OPEN or BLOCKED item they own."
                    % orchdoc.human_name().title()),
             '<span class="lg-sep" aria-hidden="true"></span>']
    for cls, label, meaning in STATUS_GROUPS:
        names = members.get(cls)
        tip = meaning[:1].upper() + meaning[1:] + (
            ". Status: %s" % ", ".join(names) if names else ".")
        pills.append('<span class="tag %s" title="%s">%s</span>'
                     % (cls, _esc(tip), _esc(label)))
    return ('<div class="legend" role="group" aria-label="Status colors">'
            '<span class="lg-lab">Status colors</span>%s</div>' % "".join(pills))


def render_doc_view(model, xref=None, lazy=False):
    """The middle rail and reading pane for ONE doc. Returns (nav_html, body_html).

    `lazy`: entries in §99 are sent as their heading only (see `is_lazy_entry`). The server's
    `/doc/<slug>` asks for it; the phone export and the tests that read a whole doc do not."""
    nav, body = [], []
    lnav, lbody = render_links_block(model, xref)
    if lnav:
        nav.append(lnav)
        body.append(lbody)
    if model["unreadable"]:
        body.append(
            '<div class="note"><b>Cannot determine what is open in this doc.</b><br>'
            "No entry here is in a form the parser can read - an entry needs a "
            "<code>### &lt;ID&gt; - title</code> heading AND a <code>**Status:**</code> "
            "field. <b>This is NOT a claim that nothing is open.</b> "
            "Open the markdown file directly.</div>")
    if not model["entries"]:
        nav.append('<div class="count">0 entries the parser can read</div>')
        body.append('<div class="empty">No parseable entries in this document. '
                    "That is a statement about the parser, not about the document - "
                    "read the file itself at <code>%s</code>.</div>"
                    % _esc(os.path.basename(model["path"])))
        return "".join(nav), "".join(body)

    body.insert(0, render_status_legend())

    has_today = any(it.get("today") for it in model["entries"])
    form = render_today_form(None, fixed=model["slug"])
    if not has_today:
        body.append('<h2 class="grouphead keep">§2.0 Do today</h2>%s'
                    '<div class="empty today-empty">Nothing to do today in %s.</div>'
                    % (form, _esc(model["slug"])))
    cur = None
    for it in model["entries"]:
        if it["section"] != cur:
            cur = it["section"]
            nav.append('<div class="sec">%s</div>' % _esc(cur))
            is_today = bool(re.match(r"^\W*§\s*2\.0\b", cur))
            body.append('<h2 class="grouphead%s">%s</h2>%s'
                        % (" keep" if is_today else "", _esc(cur),
                           form if is_today and has_today else ""))
        nav.append(render_nav_item(it))
        body.append(render_entry_stub(it) if lazy and is_lazy_entry(it)
                    else render_entry_html(cold_item(model, it), xref=xref))
    return "".join(nav), "".join(body)


def render_plate_sort_bar(by_priority):
    """Plain links to `#plate` and `#plate-priority`, so each is a view of its own (and is kept and
    reloaded like any other)."""
    def one(href, label, on):
        return '<a href="#%s">%s</a>' % (href, ("<b>%s</b>" % label) if on else label)
    return ('<div class="psort">Sort: %s &middot; %s</div>'
            % (one("plate", "by document", not by_priority),
               one("plate-priority", "by priority", by_priority)))


def render_plate_view(index, xref=None, by_priority=False):
    """⭐ EVERYTHING WAITING ON THE HUMAN, ACROSS EVERY DOC, IN ONE LIST.

    The reason this tool exists. Neither GitHub nor Obsidian can answer "what needs me"
    without opening every document, so this is the landing view.
    """
    nav, body = [], []
    total = sum(d["plate_count"] for d in index)
    blind = [d["slug"] for d in index if d["unreadable"]]

    if blind:
        body.append(
            '<div class="note"><b>%d document(s) could not be read for this list: %s.</b>'
            "<br>Their entries are not in a form the parser understands, so anything "
            "waiting on you inside them is <b>not counted here</b>. Open them directly."
            "</div>" % (len(blind), _esc(", ".join(blind))))

    body.append('<p class="hint">%d item%s across %d document%s. '
                "Generated from the same entries and the same owner test "
                "<code>orchdoc.py plate</code> uses.</p>"
                % (total, "" if total == 1 else "s",
                   sum(1 for d in index if d["plate_count"]),
                   "" if sum(1 for d in index if d["plate_count"]) == 1 else "s"))

    if not total:
        body.append('<div class="empty">Nothing is waiting on you.</div>')
    else:
        body.append(render_status_legend())

    body.append(render_plate_sort_bar(by_priority))
    if by_priority and total:
        items = [i for d in index for i in d["entries"] if i["plate"]]
        items.sort(key=lambda i: tuple((i.get("prio_rank") or [99, 0, 0, i["id"]])[:3])
                   + (i["doc"], i["id"]))
        nav.append('<div class="sec">by priority &middot; %d</div>' % len(items))
        body.append('<h2 class="grouphead">All documents, by priority <span class="cnt">'
                    "&middot; %d waiting</span></h2>" % len(items))
        for it in items:
            nav.append(render_nav_item(it, show_doc=True))
            body.append(render_entry_html(it, show_doc=True, xref=xref))
        return "".join(nav), "".join(body)

    for d in index:
        items = [i for i in d["entries"] if i["plate"]]
        if not items:
            continue
        items.sort(key=lambda i: i.get("prio_rank") or [99, 0, 0, i["id"]])
        nav.append('<div class="sec">%s &middot; %d</div>' % (_esc(d["slug"]), len(items)))
        body.append('<h2 class="grouphead">%s <span class="cnt">&middot; %d waiting</span>'
                    "</h2>" % (_esc(d["slug"]), len(items)))
        for it in items:
            nav.append(render_nav_item(it, show_doc=True))
            body.append(render_entry_html(it, show_doc=True, xref=xref))
    return "".join(nav), "".join(body)


TODAY_VIEW = "__today__"


def render_today_tags(st):
    """The schedule and today's state of a §2.0 item, as tags."""
    if st["done_today"]:
        state = '<span class="tag done">DONE TODAY</span>'
    elif st["overdue"]:
        state = '<span class="tag open">OVERDUE since %s</span>' % _esc(st["next_due"])
    elif st["due"]:
        state = '<span class="tag open">DUE TODAY</span>'
    else:
        state = '<span class="tag">next: %s</span>' % _esc(st["next_due"] or "-")
    rep = ('<span class="tag">one-off</span>' if st["rule"]["kind"] == "once"
           else '<span class="tag">\U0001f501 %s</span>' % _esc(st["label"]))
    return state + rep


def render_today_buttons(it):
    """Done today / Undo, and Stop for a routine. Rendered only on a live §2.0 item."""
    st = it.get("today")
    if not st:
        return ""
    d, i = _esc(it["doc"]), _esc(it["id"])
    b = ('<button type="button" class="nbtn" data-today-act="undo" data-doc="%s" data-id="%s">'
         "Undo today</button>" % (d, i)) if st["done_today"] else (
        '<button type="button" class="nbtn act" data-today-act="done" data-doc="%s" '
        'data-id="%s">%s</button>' % (d, i, "Done" if st["rule"]["kind"] == "once"
                                      else "Done today"))
    if st["rule"]["kind"] != "once":
        b += ('<button type="button" class="nbtn danger" data-today-act="stop" data-doc="%s" '
              'data-id="%s">Stop this routine</button>' % (d, i))
    return '<div class="today-acts">%s</div>' % b


def today_count(index):
    """Items due today (and not yet done) across every doc - the rail's badge."""
    return sum(1 for d in index for i in d["entries"]
               if i.get("today") and i["today"]["due"] and not i["today"]["done_today"])


def render_today_form(slugs, fixed=None):
    """The add form. `fixed` names the doc it writes to (a doc's own §2.0); otherwise a
    select offers every doc (the cross-doc Do today view)."""
    if fixed:
        where = '<input type="hidden" name="doc" value="%s">' % _esc(fixed)
    else:
        where = ('<select name="doc" title="Which orchestrator\'s OrchDoc it goes in">%s'
                 "</select>" % "".join('<option value="%s">%s</option>' % (_esc(x), _esc(x))
                                       for x in slugs))
    return (
        '<form class="today-add" onsubmit="return false">'
        '<input type="text" name="text" placeholder="Something to do today, or a routine" '
        'maxlength="%d" required>%s'
        '<select name="repeat" title="How often it repeats">'
        '<option value="no">Just once</option><option value="daily">Daily</option>'
        '<option value="every">Every N days</option><option value="weekly">Weekly</option>'
        '<option value="weekly on">Weekly on a day</option>'
        '<option value="monthly on">Monthly on a date</option></select>'
        '<input type="number" name="n" min="1" max="365" value="2" class="today-n" hidden '
        'title="Every how many days">'
        '<select name="wd" class="today-wd" hidden>%s</select>'
        '<input type="number" name="md" min="1" max="31" value="1" class="today-md" hidden '
        'title="Day of the month">'
        '<button type="submit" class="nbtn act">Add</button>'
        '<div class="today-say" aria-live="polite"></div></form>'
        % (orchdoc.NOTE_TEXT_LIMIT, where, "".join('<option value="%s">%s</option>' % (w, w.title())
                          for w in orchdoc.WEEKDAYS)))


def render_today_strip(index):
    """One compact row each, with the same Done / Undo / Stop buttons the Do-today view has. Drawn
    at the top of a doc's page and of the plate."""
    rows = [i for d in index for i in d["entries"] if i.get("today")]
    due = [i for i in rows if i["today"]["due"] and not i["today"]["done_today"]]
    done = [i for i in rows if i["today"]["done_today"]]
    later = [i for i in rows if not i["today"]["due"] and not i["today"]["done_today"]]
    due.sort(key=lambda i: (i["today"]["next_due"], i["doc"], i["id"]))
    later.sort(key=lambda i: (i["today"]["next_due"], i["doc"], i["id"]))

    def row(it):
        m = TODAY_TAG_RE.search(it["raw_title"] + "\n" + it["md"])
        goto = m.group(1) if m else "%s/%s" % (it["doc"], it["id"])
        return ('<div class="ts-row%s" data-doc="%s" data-id="%s">'
                '<a class="ts-link" href="#%s" title="Open it">%s %s</a>'
                '<span class="ts-title">%s</span>%s%s</div>'
                % (" done" if it["today"]["done_today"] else "", _esc(it["doc"]), _esc(it["id"]),
                   _esc(goto), _esc(it["doc"]), _esc(goto.split("/", 1)[1]),
                   _esc(plain_title(it["title"])), render_today_tags(it["today"]),
                   render_today_buttons(it)))
    body = "".join(row(i) for i in due + done + later)
    return ('<section class="today-strip" aria-label="Do today, every document">'
            '<div class="ts-head">Do today <span class="cnt">&middot; %d due &middot; %d done '
            "&middot; %d coming up</span></div>%s</section>"
            % (len(due), len(done), len(later),
               body or '<div class="empty">Nothing on Do today in any document.</div>'))


def render_today_view(index, xref=None):
    """Due first (overdue at the top), then what was done today, then the routines that come up
    later - and a form to add one."""
    nav, body = [], []
    rows = [i for d in index for i in d["entries"] if i.get("today")]
    due = [i for i in rows if i["today"]["due"] and not i["today"]["done_today"]]
    done = [i for i in rows if i["today"]["done_today"]]
    later = [i for i in rows if not i["today"]["due"] and not i["today"]["done_today"]]
    due.sort(key=lambda i: (i["today"]["next_due"], i["doc"], i["id"]))
    later.sort(key=lambda i: (i["today"]["next_due"], i["doc"], i["id"]))
    body.append(render_today_form([d["slug"] for d in index]))
    for label, group in (("Due today", due), ("Done today", done), ("Coming up", later)):
        if not group:
            continue
        nav.append('<div class="sec">%s &middot; %d</div>' % (label, len(group)))
        body.append('<h2 class="grouphead">%s <span class="cnt">&middot; %d</span></h2>'
                    % (label, len(group)))
        for it in group:
            nav.append(render_nav_item(it, show_doc=True))
            body.append(render_entry_html(it, show_doc=True, xref=xref))
    if not rows:
        body.append('<div class="empty">Nothing in any §2.0 yet. Add the first item above.</div>')
    return "".join(nav), "".join(body)


def doc_badge(d):
    """(class, text, hover text) of one document's badge in the left list. The one place it is
    decided: GET / renders it into the page and GET /doc-counts sends it to an open page."""
    n = d["plate_count"]
    if d["unreadable"]:
        return "warn", "?", "entries not parseable - count unknown"
    return ("zero" if not n else ""), str(n), "%d waiting on you" % n


def rail_counts(index):
    """Every badge in the document list: {"docs": {slug: [class, text, hover text]},
    "plate": the Everything-waiting total, "today": the Do-today count}."""
    return {"docs": {d["slug"]: list(doc_badge(d)) for d in index},
            "plate": sum(d["plate_count"] for d in index),
            "today": today_count(index)}


def render_doc_rail(index, active, scripts=None, collections=None):
    """`scripts` is the number of script folders, or None to leave the Scripts entry out -
    which is what a caller with no corpus (a test fixture, `--once`) gets."""
    out = ['<button type="button" class="dbtn" data-doc="__plate__" aria-current="%s">'
           '<span class="nm">Everything waiting</span>'
           '<span class="badge %s">%d</span></button>'
           % ("true" if active == "__plate__" else "false",
              "zero" if not sum(d["plate_count"] for d in index) else "",
              sum(d["plate_count"] for d in index)),
           '<button type="button" class="dbtn" data-doc="__plateprio__" aria-current="%s" '
           'title="Everything waiting on you, across every document, strongest priority first">'
           '<span class="nm">By priority</span></button>'
           % ("true" if active == "__plateprio__" else "false"),
           '<button type="button" class="dbtn" data-doc="%s" aria-current="%s">'
           '<span class="nm">Do today</span>'
           '<span class="badge %s" id="today-badge">%d</span></button>'
           % (TODAY_VIEW, "true" if active == TODAY_VIEW else "false",
              "zero" if not today_count(index) else "", today_count(index)),
           # A plain link, not a data-doc button: /done is its own page, not a view of a doc.
           '<a class="dbtn rgap" href="/done" title="What the orchestrators finished, newest first">'
           '<span class="nm">Completed work</span></a>',
           ('<a class="dbtn" href="/orders" title="The toggles you set for the orchestrators: '
            'go, hold or the usual rules">'
            '<span class="nm">Orders</span></a>'
            if ORDERS_PAGE is not None and not _another_project(ASSET_ROOT) else ""),
           # The folders the user named in the `doc_folders` setting, listed for review. Absent
           # until they name one.
           ('<a class="dbtn" href="/documents" title="The Markdown and text files in the folders '
            'you chose">'
            '<span class="nm">Review documents</span></a>' if documents_folders() else ""),
           # (the two pieces above and below were one string before; the HTML is the same)
           # The #rule view: a data-doc button so it highlights like the others.
           ('<button type="button" class="dbtn" data-doc="rule" aria-current="%s" '
            'title="The script rule codes (AB9, CD7 ...) in full">'
            '<span class="nm">Writing Rules</span></button>'
            % ("true" if active == "rule" else "false") if RULECODES is not None else ""),
           '<div class="railhead">Documents</div>']
    for d in index:
        cls, label, title = doc_badge(d)
        out.append(
            '<button type="button" class="dbtn" data-doc="%s" aria-current="%s">'
            '<span class="nm">%s</span><span class="badge %s" title="%s">%s</span></button>'
            % (_esc(d["slug"]), "true" if active == d["slug"] else "false",
               _esc(d["slug"]), cls, title, label))
    if scripts is not None:
        out.append('<div class="railhead">Scripts</div>'
                   '<button type="button" class="dbtn" data-doc="%s" aria-current="%s">'
                   '<span class="nm">Read and edit scripts</span>'
                   '<span class="badge zero" title="%d scripts">%d</span></button>'
                   % (SCRIPTS_VIEW, "true" if active == SCRIPTS_VIEW else "false",
                      scripts, scripts))
    if collections and CVIEW is not None:
        out.append(CVIEW.rail_html(collections))
    return "".join(out)



SCRIPTS_VIEW = "__scripts__"
PROD_BULK_BAR = ('<div class="prod-bulk"><button type="button" class="nbtn" data-prod-bulk>'
                 'Approve all final scripts for Production&hellip;</button></div>')
_KB = {k: (_KIND_LETTER.get(k, v[:1].upper()), v) for k, v in LABELS["kinds"].items()}


def _srel_key(relroot):
    k = SCRIPTS.rename_key(relroot or "")
    return ' data-snk="%s" data-srest="%s"' % (_esc(k[0]), _esc(k[1])) if k else ""


def _same_text_badge(f):
    """Every name is escaped.
    """
    st = f.get("same_text")
    if not st:
        return ""
    m = re.search(r"\bv\d+\b", st["label"], re.I)
    short = m.group(0) if m else st["label"]
    return ('<span class="sbadge sb-same" title="%s">same text as %s</span>'
            % (_esc("Same text as " + (st.get("file") or st["name"])), _esc(short)))


def _sid_span(f):
    """Omitted when the file name already starts with it.
    """
    sid = SCRIPTS.script_id_of(f.get("name"), f.get("folder"))
    if not sid or sid.lower() in (f.get("name") or "").lower():
        return ""
    return '<span class="sidtag">%s</span>' % _esc(sid)


def _script_btn(f, sub=False):
    k, label = _KB[f["kind"]]
    same = f.get("same") or []
    return ('<button type="button" class="ebtn%s" data-script="%s" data-hay="%s" data-srel="%s"%s '
            'title="%s - %s"><span class="kb k-%s">%s</span>'
            '<span class="sp-col"><span class="etitle">%s</span>%s%s%s%s</span></button>'
            % (" sub" if sub else "", _esc(f["id"]),
               _esc(" ".join(["%s/%s" % (f.get("folder") or "", f["name"])]
                             + [s["label"] for s in same]).lower()),
               _esc(f.get("relroot") or ""), _srel_key(f.get("relroot")),
               _esc(label), _esc(f["name"]), f["kind"], k, _esc(f["name"][:-3]),
               "".join(('<span class="sbadge sb-older" title="%s">%s</span>'
                        % (_esc("Older draft: " + f["older_draft"]), _esc(b))
                        if b == "older draft" and f.get("older_draft")
                        else '<span class="sbadge">%s</span>' % _esc(b))
                       for b in f.get("badges") or []) + _same_text_badge(f),
               render_prov_chip(f.get("prov")), _sid_span(f),
               "".join('<span class="snote" data-script="%s" data-srel="%s"%s '
                       'title="Open this copy">%s</span>'
                       % (_esc(s["id"]), _esc(s.get("relroot") or ""),
                          _srel_key(s.get("relroot")),
                          _esc(SCRIPTS.SAME_NOTE % s["label"]))
                       for s in same)))


def _script_link(f):
    return ('<button type="button" class="slink" data-script="%s">%s</button>%s'
            % (_esc(f["id"]), _esc(f["name"][:-3]), render_prov_chip(f.get("prov"))))



def _prov_part(fld, cls):
    """One value as a span, with where it came from on hover - or a muted 'unknown'."""
    fld = fld or {}
    if not fld.get("value"):
        return ('<span class="sp-unk" title="%s">unknown</span>'
                % _esc(fld.get("title") or "not worked out for this file"))
    return ('<span class="%s" title="%s">%s</span>'
            % (cls, _esc(fld.get("title") or ""), _esc(fld["value"])))


def render_prov_chip(prov):
    if not prov:
        return ""
    return ('<span class="sp-chip">%s<span class="sp-dot"> &middot; </span>%s</span>'
            % (_prov_part(prov.get("authored"), "sp-date"),
               _prov_part(prov.get("model"), "sp-model")))


def render_prov_line(prov):
    """'' for a process log.
    """
    if not prov:
        return ""
    a, m, c = (prov.get(k) or {} for k in ("authored", "model", "changed"))

    def src(fld):
        return (' <span class="sp-src">(%s)</span>' % _esc(fld["label"])
                if fld.get("value") and fld.get("label") else "")

    parts = ["Authored %s%s" % (_prov_part(a, "sp-date"), src(a)),
             "Model: %s%s" % (_prov_part(m, "sp-model"), src(m))]
    if prov.get("by"):
        parts.append('%s: <span class="sp-by" title="from the file\'s own provenance line">'
                     "%s</span>" % ("Rewrite By" if prov.get("rewrite") else "By",
                                    _esc(prov["by"])))
    when = (' <span class="sp-time" title="%s">%s</span>'
            % (_esc(c.get("title") or ""), _esc(c["time"]))
            if c.get("value") and c.get("time") else "")
    parts.append("Last changed %s%s%s" % (_prov_part(c, "sp-date"), when,
                                          src(c) if c.get("src") == "mtime" else ""))
    return '<div class="sp-line">%s</div>' % '<span class="sp-sep"> - </span>'.join(parts)


def render_scripts_view(listing, fr_marks=None, workspace=None):
    """(nav_html, body_html) for the Scripts list. Every file is listed exactly once in the
    rail, drafts each followed by the rewrite paired with them, so the pairing is visible
    before anything is opened."""
    nav, body = [], []
    tree = {"html": "", "kids": {}}
    folders = SCRIPTS.display_folders(listing["folders"])
    nfiles = sum(len(fo["files"]) + len(fo.get("folded") or []) for fo in folders)
    if not listing["exists"]:
        body.append('<div class="empty">No library at <code>%s</code> in this '
                    "workspace.</div>" % _esc(listing["root_rel"]))
        return '<div class="count">no scripts found</div>', "".join(body)
    body.append('<h2 class="shead">Scripts <span class="cnt">&middot; %d script%s, %d '
                "files</span></h2>" % (len(folders), "" if len(folders) == 1 else "s", nfiles))
    body.append(
        '<div class="sintro">'
        "<p><b>Open any file to read it.</b> From a draft or a rewrite, <b>Edit</b> opens the "
        "markdown source beside a live preview and a list of your additions and deletions.</p>"
        "<p><b>Saving never changes an agent draft.</b> A save made while editing a draft goes "
        "to <i>your rewrite of it</i> - the existing one if there is one, otherwise a new "
        "rewrite file beside it. Saving over a rewrite first keeps "
        "a copy of what it said, in <code>.edit-history/</code> next to it. Nothing is ever "
        "deleted. Every save is then committed and pushed to <code>origin/main</code> on its "
        "own, and the editor says whether that worked.</p>"
        "<p><b>Compare</b> shows a draft and your rewrite of it change by change, with a box "
        "against each change for why you made it. Each note is saved on its own, beside the "
        "pair, and committed the same way.</p></div>")
    body.append('<div class="md">')
    for fo in folders:
        files = fo["files"]
        folded = fo.get("folded") or []
        by_id = {f["id"]: f for f in files + folded}
        # A folded copy is not a row, except a draft that a rewrite pairs with: its Compare
        # row stays, because the why-notes of that pair are kept under the copy's name.
        shown_ids = {f["id"] for f in files}
        drafts = [f for f in files + folded if f["kind"] == "draft"
                  and (f["id"] in shown_ids or f.get("exact") or f.get("variants"))]
        rewrites = [f for f in files if f["kind"] == "rewrite"]
        logs = [f for f in files if f["kind"] in ("log", "note")]
        newstyle = any(f.get("ver") is not None for f in files)
        paired = set()
        nav = []
        rows = []
        if newstyle:
            # one list, already in order (version, newest first; logs; notes; legacy names)
            nav.extend(_script_btn(f) for f in files)
        for d in drafts:
            if not newstyle:
                nav.append(_script_btn(d))
            mine = [by_id[x] for x in (d.get("exact") or []) + (d.get("variants") or [])
                    if x in by_id]
            for r in mine:
                if not newstyle:
                    nav.append(_script_btn(r, sub=True))
                paired.add(r["id"])
            cmp_btn = ('<button type="button" class="nbtn cv-open" data-script-cmp="%s" '
                       'title="The draft and your rewrite, change by change, with a box for '
                       'why you made each change">Compare</button>' % _esc(d["id"])
                       if d.get("pair") else "")
            rows.append("<tr><td>%s</td><td>%s%s</td></tr>" % (
                _script_link(d),
                "".join("<div>%s</div>" % _script_link(r) for r in mine)
                or '<span class="snone">no rewrite yet</span>', cmp_btn))
        for r in rewrites:
            if r["id"] in paired:
                continue
            if not newstyle:
                nav.append(_script_btn(r))
            rows.append('<tr><td><span class="snone">no draft here with that name</span></td>'
                        "<td>%s</td></tr>" % _script_link(r))
        for lg in logs:
            if not newstyle:
                nav.append(_script_btn(lg))
        node = tree
        for part in fo["name"].split("/"):
            node = node["kids"].setdefault(part, {"html": "", "kids": {}})
        node["html"] += "".join(nav)
        body.append('<h3>%s</h3>' % _esc(fo["name"]))
        if rows:
            body.append('<div class="tw"><table><thead><tr><th>%s</th>'
                        "<th>%s</th></tr></thead><tbody>%s</tbody></table></div>"
                        % (_esc(LABELS["draft_head"]), _esc(LABELS["rewrite_head"]),
                           "".join(rows)))
        if logs:
            body.append('<p class="slogs">Process log%s: %s</p>'
                        % ("" if len(logs) == 1 else "s",
                           " &middot; ".join(_script_link(x) for x in logs)))
    body.append("</div>")
    _add_new_drafts(tree, listing)
    if fr_marks is not None and workspace is not None:
        _add_full_rewrite(tree, listing, fr_marks, workspace)
    return render_scripts_tree(tree), "".join(body)


def _new_draft_btn(d):
    """One row of "0 - New Drafts": the same button the tree gives that file (so a click opens
    it the same way), with the script's title and, small and grey, its real folder path."""
    f = d["file"]
    return ('<button type="button" class="ebtn" data-script="%s" data-hay="%s" data-srel="%s"%s '
            'data-nd="1" title="Opens %s (in %s)"><span class="kb k-%s">%s</span>'
            '<span class="sp-col"><span class="etitle">%s</span>'
            '<span class="ndpath">%s</span>%s</span></button>'
            % (_esc(f["id"]),
               _esc(("%s/%s" % (f.get("folder") or "", f["name"])).lower()),
               _esc(f.get("relroot") or ""), _srel_key(f.get("relroot")),
               _esc(f["name"]), _esc(d["folder"]), f["kind"], _KB[f["kind"]][0],
               _esc(d["title"]), _esc(d["folder"]), _sid_span(f)))


def _add_new_drafts(tree, listing):
    items = SCRIPTS.new_drafts(listing["folders"])
    node = {"html": "".join(_new_draft_btn(d) for d in items)
            or '<div class="snone ndempty">No new drafts waiting for you.</div>',
            "kids": {}, "label": "%s (%d)" % (SCRIPTS.NEW_DRAFTS_NAME, len(items))}
    old = tree["kids"]
    tree["kids"] = {SCRIPTS.NEW_DRAFTS_NAME: node}
    tree["kids"].update(old)


def _fr_row(r):
    """One row of the rewrite list: a reviewed toggle, the newest version (the same
    button the tree gives that file), and its review note. A script not filed yet is a grey
    line with a disabled toggle."""
    on = r["reviewed"]
    chk = ('<button type="button" class="frchk" role="checkbox" aria-checked="%s" '
           'data-fr-key="%s" data-fr-ver="%s"%s title="%s"><span class="frtick">%s</span>'
           '</button>'
           % ("true" if on else "false", _esc(r["key"]),
              "" if r["ver"] is None else int(r["ver"]),
              "" if r["filed"] else " disabled",
              "Reviewed - click to mark not reviewed" if on
              else "Not reviewed - click to mark reviewed",
              "&#10003;" if on else ""))
    if not r["filed"]:
        return ('<div class="frrow frgrey">%s<span class="frlab">%s</span> '
                '<span class="frtitle">%s</span> <span class="snone">not yet rewritten</span>'
                '</div>' % (chk, _esc(r["label"]), _esc(r["title"])))
    rv = r["review"]
    if rv is None:
        link = ""
    elif "rel" in rv:
        link = ('<a class="frrev" href="/file/%s" target="_blank" rel="noopener" '
                'title="Opens the review note in a new tab">review</a>'
                % _esc(urllib.parse.quote(rv["rel"])))
    else:
        link = ('<button type="button" class="slink frrev" data-script="%s" '
                'title="Opens the review note">review</button>' % _esc(rv["id"]))
    newer = ('<span class="frnewer" title="A newer version was filed after you marked this '
             'reviewed">newer than reviewed</span>' if r["newer"] else "")
    return '<div class="frrow%s">%s%s%s%s</div>' % (
        " frdone" if on else "", chk, _script_btn(r["file"]), link, newer)


def _add_full_rewrite(tree, listing, marks, workspace):
    """Nothing moves on disk. One sub-folder per source (FRW.SOURCES); a source with nothing yet is
    a note."""
    secs = FRW.build(listing, workspace, marks.load())
    kids, html_top, nr, nt = {}, [], 0, 0
    for sc in secs:
        nr += sc["reviewed"]
        nt += sc["total"]
        if sc["pending"]:
            html_top.append('<div class="snone frpend">%s</div>' % _esc(sc["pending"]))
            continue
        kids[sc["title"]] = {"html": "".join(_fr_row(r) for r in sc["rows"]), "kids": {},
                             "label": "%s (%d of %d reviewed)" % (
                                 sc["title"], sc["reviewed"], sc["total"]),
                             "fr": sc["id"], "frbase": sc["title"]}
    node = {"html": "".join(html_top), "kids": kids, "fr": "all", "frbase": FRW.LIST_NAME,
            "label": "%s (%d of %d reviewed)" % (FRW.LIST_NAME, nr, nt)}
    old = tree["kids"]
    tree["kids"] = {FRW.LIST_NAME: node}
    tree["kids"].update(old)


def render_scripts_tree(tree):
    """All folders render closed; the page script opens the ones remembered in this browser, and
    the first time opens the top level."""
    def walk(name, node, path, depth):
        kids = "".join(walk(k, v, path + "/" + k, depth + 1)
                       for k, v in node["kids"].items())
        fr = (' data-fr="%s" data-frbase="%s"' % (_esc(node["fr"]), _esc(node["frbase"]))
              if node.get("fr") else "")
        return ('<div class="tdir" data-tpath="%s" data-tdepth="%d"%s>'
                '<button type="button" class="tog" data-tog aria-expanded="false" '
                'title="Open or close this folder"><span class="car"></span>'
                '<span class="tname">%s</span></button>'
                '<div class="tkids">%s%s</div></div>'
                % (_esc(path), depth, fr, _esc(node.get("label") or name), node["html"], kids))
    return '<div class="stree">%s</div>' % "".join(
        walk(k, v, k, 0) for k, v in tree["kids"].items())


FILE_NOTE_JS = r"""
(function(){
var bar=document.getElementById("fnote"); if(!bar){return;}
var btn=bar.querySelector("button.fn-open"), box=bar.querySelector(".fn-box");
var ta=bar.querySelector("textarea"), send=bar.querySelector("button.fn-send");
var out=bar.querySelector(".fn-out");
btn.addEventListener("click",function(){ box.hidden=!box.hidden; if(!box.hidden){ta.focus();} });
send.addEventListener("click",function(){
  var t=ta.value.trim(); if(!t){out.textContent="Write something first.";return;}
  send.disabled=true; out.textContent="Sending...";
  
  function tokenFrom(h){ var m=/var NOTE_TOKEN=("(?:[^"\\]|\\.)*");/.exec(h||"");
    if(!m){return "";} try{var v=JSON.parse(m[1]); return typeof v==="string"?v:"";}catch(e){return "";} }
  function fresh(stale,ok,bad){
    var cur=bar.getAttribute("data-token");
    if(cur&&cur!==stale){ ok(cur); return; }
    var left=window.__tokenTries||7, gap=window.__tokenGapMs||3000;
    function ask(){ fetch("/",{cache:"no-store"}).then(function(r){return r.text();})
      .then(function(h){ var v=tokenFrom(h); if(v){ ok(v); } else{ again(); } },function(){ again(); }); }
    function again(){ if(--left<=0){ bad(); return; } setTimeout(ask,gap); }
    ask();
  }
  function post(tok,retried){
    return fetch("/file-note",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({token:tok,file:bar.getAttribute("data-file"),text:t})})
    .then(function(r){return r.json();}).then(function(j){
      if(!retried&&j&&!j.ok&&/bad or missing token/.test(j.error||"")){
        return new Promise(function(res){ fresh(tok,function(v){ bar.setAttribute("data-token",v);
          res(post(v,true)); },function(){ res(j); }); }); }
      return j; });
  }
  post(bar.getAttribute("data-token"),false)
  .then(function(j){
    send.disabled=false;
    if(j&&j.ok){ ta.value=""; out.textContent="Sent to "+(j.role||"the orchestrator")+
      (j.id?" as "+j.id:"")+". It will see this note."; }
    else{ out.textContent="Not sent: "+((j&&j.error)||"the reader refused it")+" Your text is kept."; }
  }).catch(function(e){ send.disabled=false; out.textContent="Not sent: "+e+" Your text is kept."; });
});
})();
"""

FILE_NOTE_CSS = r"""
#fnote{margin:1.2rem 1.6rem 4rem;max-width:62rem}
#fnote .fn-box{margin-top:.5rem}
#fnote textarea{width:100%;min-height:6rem;font:inherit}
#fnote .fn-out{margin-left:.6rem;color:var(--mut);font-size:.85rem}
"""


def render_file_page(relposix, text, kind, ctx=None, token=None):
    """A standalone page for one workspace file, opened in its own tab from §1."""
    note = ""
    if token:
        note = ('<section id="fnote" data-token="%s" data-file="%s">'
                '<button type="button" class="fn-open">Leave a note on this file</button>'
                '<span class="fn-out"></span>'
                '<div class="fn-box" hidden><textarea aria-label="Your note on this file"></textarea>'
                '<button type="button" class="fn-send">Send note</button></div></section>'
                % (_esc(token), _esc(relposix)))
    if kind == "markdown":
        content = '<div class="md fileview">%s</div>' % copy_fenced_blocks(md_to_html(text, ctx))
    else:
        content = ('<pre class="fileraw"><code>%s</code></pre>' % html.escape(text))
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>%s - read-only</title><style>%s</style></head><body class=\"filepage\">"
        "<script>%s</script>"
        '<header class="top"><a class="brand" href="/" title="Back to the OrchDoc reader">'
        "Orch<b>Docs</b></a>"
        '<div class="fpath"><span class="cpw"><code>%s</code><button type="button" '
        'class="cpbtn" data-copy title="Copy this path">copy</button></span></div>'
        '<span class="tag">read-only</span></header>'
        '<main class="pane filepane">%s</main>%s'
        "<script>%s</script><script>%s</script><script>%s</script><script>%s</script></body></html>"
        % (_esc(relposix.rsplit("/", 1)[-1]), CSS + FILE_NOTE_CSS, THEME_BOOT_JS + SIZE_BOOT_JS,
           _esc(relposix), content, note, COPY_JS, THEME_WIRE_JS, SIZE_WIRE_JS, FILE_NOTE_JS))


DOCUMENTS_CSS = r"""
body.docspage{display:block}
body.docspage .brand{text-decoration:none;color:var(--ink)}
.docspane{padding:1rem 1.4rem 5rem;overflow:visible;max-width:60rem}
.docspane h2{font-size:1.05rem;margin:1.4rem 0 .3rem}
.docspane ul{list-style:none;padding:0;margin:.2rem 0}
.docspane li{padding:.28rem 0;border-bottom:1px solid var(--line,rgba(128,128,128,.25));
  display:flex;gap:.8rem;align-items:baseline}
.docspane li a{flex:1}
.docspane .dsub,.docspane .dwhen,.docspane .dnote{color:var(--mut);font-size:.8rem}
"""


def render_documents_page(workspace):
    """The /documents page: the files in the folders the user named, each linking to the
    read-only file page. ⛔ READ-ONLY, NO TOKEN, NO WRITE UI: the notes box writes into an
    OrchDoc entry, and a document in a folder has none (see reader_docs.py)."""
    names = documents_folders()

    def _ok(rel):
        p, _r, _k = resolve_viewable(rel, workspace)
        return p is not None
    got = DOCS.listing(workspace, names, accept=_ok) if (DOCS is not None and names) else \
        {"folders": []}
    parts = []
    if not names:
        parts.append(
            '<p class="dnote">No folders are chosen yet. Choose them with '
            '<code>python orchdoc_config.py set doc_folders proposals,reports</code> '
            "(folders inside your workspace, separated by commas), then reload this page.</p>")
    for f in got["folders"]:
        parts.append("<h2>%s</h2>" % _esc(f["name"]))
        if not f["ok"]:
            parts.append('<p class="dnote">Not listed: %s.</p>' % _esc(f["why"]))
            continue
        if not f["files"]:
            parts.append('<p class="dnote">No Markdown or text files in this folder.</p>')
            continue
        rows = []
        for r in f["files"]:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["mtime"]))
            sub = "" if r["dir"] in ("", ".") else '<span class="dsub">%s/</span>' % _esc(r["dir"])
            rows.append('<li><a href="%s" target="_blank" rel="noopener">%s</a>%s'
                        '<span class="dwhen">%s</span></li>'
                        % (_esc(file_href(r["rel"])), _esc(r["name"]), sub, _esc(when)))
        parts.append("<ul>%s</ul>" % "".join(rows))
        if f["more"]:
            parts.append('<p class="dnote">%d older file(s) are not listed.</p>' % f["more"])
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>Review documents</title><style>%s%s</style></head><body class=\"docspage\">"
        "<script>%s</script>"
        '<header class="top"><a class="brand" href="/" title="Back to the OrchDoc reader">'
        'Orch<b>Docs</b></a><span class="tag">review documents - read-only</span></header>'
        '<main class="pane docspane">%s</main>'
        "<script>%s</script><script>%s</script></body></html>"
        % (CSS, DOCUMENTS_CSS, THEME_BOOT_JS + SIZE_BOOT_JS, "".join(parts), THEME_WIRE_JS,
           SIZE_WIRE_JS))



DONE_WINDOWS = ("6h", "24h", "48h", "7d")
_include("done")


def render_done_page():
    """The /done shell. The rows arrive from /done/data, so the page itself holds no content
    and no write token."""
    themer = "".join(
        '<button type="button" class="tbtn" data-theme-set="%s" aria-pressed="false">%s'
        "</button>" % (v, lab)
        for v, lab in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")))
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>Completed work</title><style>%s%s</style></head><body class=\"donepage\">"
        "<script>%s</script>"
        '<header class="top"><a class="brand" href="/" title="Back to the OrchDoc reader">'
        "Orch<b>Docs</b></a><span class=\"tag\">completed work</span>"
        '<div class="grow"></div>'
        '<div class="themer" role="group" aria-label="Colour theme">'
        '<span class="tlab">Theme</span>%s</div></header>'
        '<main class="pane donepane">'
        '<div class="dn-bar" id="dn-win" role="group" aria-label="Window"></div>'
        '<div class="dn-bar" id="dn-orch" role="group" aria-label="Orchestrator"></div>'
        '<div class="dn-bar" id="dn-kind" role="group" aria-label="Kind"></div>'
        '<div class="dn-stat" id="dn-stat" aria-live="polite"></div>'
        '<div id="dn-list"></div></main>'
        "<script>%s</script><script>%s</script><script>%s</script></body></html>"
        % (CSS, DONE_CSS, THEME_BOOT_JS + SIZE_BOOT_JS, themer, DONE_JS, THEME_WIRE_JS,
           SIZE_WIRE_JS))
_include("js")


def render_orders_page(token):
    themer = "".join(
        '<button type="button" class="tbtn" data-theme-set="%s" aria-pressed="false">%s'
        "</button>" % (v, lab)
        for v, lab in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")))
    return ORDERS_PAGE.render_page(token, CSS, THEME_BOOT_JS + SIZE_BOOT_JS,
                                   THEME_WIRE_JS + SIZE_WIRE_JS, themer, FETCH_WITHIN_JS,
                                   TOKEN_JS.TOKEN_REFRESH_JS)


def render_page(index, boot_nav, boot_body, active="__plate__", token="", scripts=None,
                collections=None):
    """The shell, with the cross-doc view already in it so the landing is instant.
    """
    flat = []
    for d in index:
        for i in d["entries"]:
            flat.append({"d": i["doc"], "i": i["id"], "t": i["title"],
                         "c": i["sclass"], "p": 1 if i["plate"] else 0,
                         "h": (i["id"] + " " + i["title"]).lower()})
            if is_deferred(i):            # left out on the rest, to keep the page small
                flat[-1]["df"] = 1
    filters = "".join(
        '<button type="button" class="fbtn" data-filter="%s" aria-pressed="%s">%s</button>'
        % (v, "true" if v == "all" else "false", lab)
        for v, lab in (("all", "All"), ("plate", "On your plate"), ("deferred", "Deferred"),
                       ("open", "Open"),
                       ("resolved", "Resolved"), ("findings", "Findings"),
                       ("today", "Do today"), ("starred", "\u2605 Starred")))
    themer = "".join(
        '<button type="button" class="tbtn" data-theme-set="%s" aria-pressed="false">%s'
        "</button>" % (v, lab)
        for v, lab in (("auto", "Auto"), ("light", "Light"), ("dark", "Dark")))
    sizer = "".join(
        '<button type="button" class="tbtn szbtn z%d" data-fs-set="%d" aria-pressed="false"'
        ' aria-label="Text size %s" title="Text size %s - body text %s">A</button>'
        % (i, s,
           "default" if s == FS_DEFAULT else "%+d" % s,
           "default" if s == FS_DEFAULT else "%+d" % s,
           _px(fs_body_px(s)))
        for i, s in enumerate(FS_STEPS))
    mob = "".join(
        '<button type="button" class="tbtn" data-col-set="%s" aria-pressed="%s">%s</button>'
        % (v, "true" if v == "list" else "false", lab)
        for v, lab in (("docs", "Docs"), ("list", "Entries"), ("read", "Reading")))
    page_js, extra_js = JS, ""
    if collections and CVIEW is not None:
        got = _collection_page_js()
        if got is None:
            collections = None
        else:
            page_js, extra_js = got

    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
        "<title>OrchDoc reader</title><style>%s</style></head><body data-col=\"list\">"
        "<script>%s</script>"
        '<header class="top">'
        '<div class="brand">Orch<b>Docs</b></div>'
        '<div class="grow"><input id="q" type="search" '
        'placeholder="Search ids, titles and text  (press \\ )" autocomplete="off"></div>'
        '<div class="scope"><button type="button" class="tbtn" id="scope-all" '
        'aria-pressed="false" title="Search every document, not just this one">'
        "Search all docs</button></div>"
        '<div class="sizer" role="group" aria-label="Text size">'
        '<span class="tlab">Text</span>%s</div>'
        '<div class="themer" role="group" aria-label="Colour theme">'
        '<span class="tlab">Theme</span>%s</div>'
        '</header>'
        '<div class="mob" role="group" aria-label="Column">%s</div>'
        '<div class="app">'
        '<aside class="rail rail-docs" id="rail-docs">%s</aside>'
        '<div class="rail rail-mid">'
        '<div class="filters">%s'
        '<select id="prio" title="Show one priority level. It applies to the list you are in: '
        'every document in Everything waiting, or the one document you opened.">'
        '<option value="">Any priority</option>%s</select></div>'
        '<div class="count" id="count"></div>'
        '<nav class="rail-entries" id="rail-entries"><template id="boot-nav">%s</template></nav>'
        "</div>"
        '<main class="pane" id="pane"><template id="boot-body">%s</template></main>'
        "</div>"
        "<script>%s</script>"
        "<script>var IDX=%s;var NOTE_TOKEN=%s;</script><script>%s</script>"
        "<script>%s</script><script>%s</script>"
        "<script>%s</script><script>%s</script>"
        "<script>%s</script>"
        "</body></html>"
        % (CSS, PERF_JS + THEME_BOOT_JS + SIZE_BOOT_JS + NOTE_BOOT_JS, sizer, themer, mob,
           render_doc_rail(index, active, scripts, collections), filters,
           "".join('<option value="%s">%s</option>' % (_esc(v), _esc(lab))
                   for v, lab in PRIO_FILTERS),
           boot_nav, boot_body, BOOT_PLATE_JS,
           json.dumps(flat, ensure_ascii=False), json.dumps(token or ""),
           SCRIPTS_JS, page_js, COPY_JS, THEME_WIRE_JS, SIZE_WIRE_JS,
           NOTE_COLOR_JS + extra_js))



NOTE_MAX_CHARS = orchdoc.NOTE_TEXT_LIMIT



SCRIPT_MAX_BODY = 2_000_000
SCRIPT_MAX_CHARS = 800_000
# /script/why carries one note: the gate's own default, the same cap /note has.
WHY_MAX_BODY = GATE.MAX_BODY

# Keys that NAME A PLACE. A script route refuses them outright, the way `/note` refuses `path`
# and `doc_path`: silently ignoring one would let a page (or a bug) send it forever while
# believing it chose where the file went.
_PATH_KEYS = {"path", "paths", "file", "files", "filename", "filepath", "file_path", "dest",
              "destination", "target", "target_path", "dir", "directory", "folder", "rel",
              "relpath", "abs", "abspath", "doc_path", "to", "src", "source", "out", "output",
              "name", "root", "snapshot"}
#: Every route that belongs to the script features. Without them the Reader answers 404 here.
SCRIPT_ROUTES = ("/script", "/library-sync-status", "/full-rewrite")
_SCRIPT_KEYS = {"/script/preview": {"token", "text", "base"},
                "/script/save": {"token", "id", "text", "expect"},
                # ONE note: the pair's id, the change's key (or "overall"), and its text.
                "/script/why": {"token", "id", "k", "text"},
                "/script/note": {"token", "id", "text"},
                "/script/approve-plan": {"token", "id"},
                "/script/approve": {"token", "id"},
                "/script/production-plan": {"token", "id", "action"},
                "/script/production": {"token", "id", "action"},
                "/script/production-bulk-plan": {"token"},
                "/script/production-bulk": {"token", "ids"}}


INLINE_LANDING = "inline"
LANDING_OFF_TEXT = "landing off (--no-land)"

WRITER_ANSWER_WAIT = 20.0
WRITER_BG_WAIT = 0.0
#: ...and a writer is stopped only after this long. It runs no git push any more, so this is a
#: guard against a hung process, not a deadline a busy machine can reach.
WRITER_HARD_CAP = 600
#: A writer that found the doc locked by another tool wrote nothing; it is run again this many
#: times, a second or two apart, before the page is told.
WRITER_LOCK_RETRIES = 3
CID_REFUSAL = "bad request shape: cid is 8 to 64 letters, digits, - or _"


READER_LOG_REL = ".shared/state/reader-log/reader.log"
READER_LOG_MAX = 2 * 1024 * 1024
#: Lines the echo may fall behind before newer ones are not echoed (the file keeps them all).
READER_LOG_ECHO_BACKLOG = 1000

_REQ = threading.local()      # this thread's request being timed: see `make_handler`


def _req_add(key, ms):
    """Add `ms` to phase `key` of the request this thread is answering, if one is timed."""
    t = getattr(_REQ, "t", None)
    if t is not None:
        t[key] = t.get(key, 0.0) + ms


class _timed:
    """`with _timed("render"):` adds the block's time to that phase of this thread's request."""

    def __init__(self, key):
        self.key = key

    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        _req_add(self.key, (time.perf_counter() - self.t0) * 1000.0)
        return False


def reader_log_path(workspace):
    """`<workspace>/.shared/state/reader-log/reader.log` in a workspace that has `.shared/scripts`.
    """
    ws = Path(workspace)
    if (ws / ".shared" / "scripts").is_dir():
        return ws / READER_LOG_REL
    import hashlib
    import shared_state
    tag = hashlib.sha1(str(ws.resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return shared_state.home_state_dir() / "reader-log" / tag / "reader.log"


CLIENT_PERF_MAX_BYTES = 2 * 1024 * 1024
CLIENT_PERF_BODY_MAX = 32 * 1024
_CLIENT_PERF_LOCK = threading.Lock()


def client_perf_file():
    import shared_state
    return shared_state.home_state_dir() / "reader-client-perf.jsonl"


def client_perf_append(raw, path=None, max_bytes=None):
    """Append one JSON record (bytes) as one line. Returns True if a line was written.

    The page's long-task reports. Nothing here raises: a bad body is dropped. When the file
    passes `max_bytes` (2 MB) the oldest half of its lines is cut, so it never grows without
    limit. The record holds counts and function names only, never entry text.
    """
    try:
        rec = json.loads(raw.decode("utf-8"))
        if not isinstance(rec, dict):
            return False
        rec["server_time"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        line = json.dumps(rec, ensure_ascii=True, separators=(",", ":")) + "\n"
        f = Path(path) if path else client_perf_file()
        limit = max_bytes or CLIENT_PERF_MAX_BYTES
        with _CLIENT_PERF_LOCK:
            f.parent.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(line)
            if f.stat().st_size > limit:
                lines = f.read_text(encoding="utf-8", errors="replace").splitlines(True)
                keep = lines[len(lines) // 2:]
                tmp = f.with_name(f.name + ".tmp")
                tmp.write_text("".join(keep), encoding="utf-8", newline="\n")
                os.replace(str(tmp), str(f))
        return True
    except Exception:
        return False


def log_time(at=None):
    """The date and time each line of reader.log carries after its first word: this
    computer's local clock to the millisecond, as ONE token, `2026-10-03T18:52:01.123`."""
    at = time.time() if at is None else at
    return "%s.%03d" % (time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(at)),
                        int(at * 1000) % 1000)


class StampedLog:
    """For the landing worker and its copy watcher, which write their lines without a time. Never
    raises: the line goes as it came if it cannot be stamped."""

    def __init__(self, log):
        self.log = log

    def __call__(self, line):
        try:
            head, sep, rest = " ".join(str(line).splitlines()).strip().partition(" ")
            line = head + " " + log_time() + (" " + rest if sep else "")
        except Exception:
            pass
        self.log(line)


class ReaderLog:
    """The Reader's log: each line is printed, and appended to a file of at most `max_bytes`
    that is renamed to `<name>.old.log` when full (one old file kept). Never raises: a log that
    cannot be written must not take a request down with it. Never waits on stdout either: the
    printing is done by a thread of its own (see `_echo`).

    `own_dir=True`: the folder is the log's own, and a `.gitignore` of `*` in it keeps the log
    out of git in any workspace. The real repo ignores `*.log` already; a workspace that does
    not (a test's fixture repo) would otherwise show the log as a change on disk."""

    def __init__(self, path, max_bytes=READER_LOG_MAX, echo=True, own_dir=False):
        self.path = Path(path) if path else None
        self.old = self.path.with_name(self.path.stem + ".old" + self.path.suffix) \
            if self.path else None
        self.max_bytes = max_bytes
        self.echo = echo
        self.own_dir = own_dir
        self._mx = threading.Lock()
        self._echo_q = queue.Queue(maxsize=READER_LOG_ECHO_BACKLOG) if echo else None
        self._echo_mx = threading.Lock()
        self._echo_thread = None
        self.echo_dropped = 0

    def __call__(self, line):
        line = " ".join(str(line).splitlines())
        if self.echo:
            self._echo(line)
        if self.path is None:
            return
        with self._mx:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.own_dir:
                    gi = self.path.parent / ".gitignore"
                    if not gi.exists():
                        gi.write_text("*\n", encoding="utf-8")
                try:
                    full = self.path.stat().st_size >= self.max_bytes
                except OSError:
                    full = False
                if full:
                    try:
                        os.replace(str(self.path), str(self.old))
                    except OSError:
                        pass
                # `backslashreplace`: a character UTF-8 cannot encode (a lone surrogate) is
                # written as its escape rather than raising out of a writer that must not.
                with open(str(self.path), "a", encoding="utf-8", errors="backslashreplace",
                          newline="\n") as fh:
                    fh.write(line + "\n")
            except (OSError, ValueError):
                pass

    def _echo(self, line):
        """Hand the line to the echo's thread and return at once."""
        try:
            self._echo_q.put_nowait(line)
        except queue.Full:
            self.echo_dropped += 1
            return
        if self._echo_thread is None:
            with self._echo_mx:
                if self._echo_thread is None:
                    try:
                        t = threading.Thread(target=self._echo_loop, name="reader-log-echo",
                                             daemon=True)
                        t.start()
                        self._echo_thread = t
                    except Exception:
                        pass

    def _echo_loop(self):
        while True:
            line = self._echo_q.get()
            try:
                print(line, flush=True)
            except (OSError, ValueError):
                pass


def _landing_brief(landing):
    """(state, queued) for the line: "running" or "idle" and how many changes are queued, from
    `LandingWorker.brief()` (one folder listing); "off" for --no-land, "inline" without one."""
    if landing is None:
        return "off", 0
    if landing == INLINE_LANDING:
        return "inline", 0
    try:
        running, waiting = landing.brief()
    except Exception:
        return "?", 0
    return ("running" if running else "idle"), int(waiting)


class Reader:
    def __init__(self, workspace, token="", port=0, lander=None, landing=None, reqlog=None):
        self.workspace = workspace
        # The renderer resolves image paths against this. Set here rather than passed down
        # because `_inline` is reached through six frames of pure markdown rendering.
        global ASSET_ROOT
        ASSET_ROOT = Path(workspace).resolve()
        self.lock = threading.Lock()
        self.token = token
        self.port = port
        # The library under this workspace. Its ids are minted per run too.
        # All six are None when the script files are not installed (HAS_SCRIPTS is False).
        self.scripts = SCRIPTS.Corpus(workspace) if HAS_SCRIPTS else None
        self.fr_marks = FRW.Marks() if HAS_SCRIPTS else None
        self.script_notes = SNOTES.Store() if HAS_SCRIPTS else None
        # The text of every script file for the search box; built in the background (see
        # `ScriptTextIndex`), started by `scripts.warm()`'s caller and on the first search.
        self.script_text = SCRIPTS.ScriptTextIndex(self.scripts) if HAS_SCRIPTS else None
        self.compare = COMPARE.Compare(self.scripts) if HAS_SCRIPTS else None
        self.cview = CVIEW.Views(
            workspace,
            store_factory=(lambda c: SNOTES.Store(collection=c)) if HAS_SCRIPTS else None,
            compare_factory=(lambda corpus, c: COMPARE.Compare(corpus, collection=c))
            if HAS_SCRIPTS else None,
            md=lambda t: md_to_html(t),
            viewable=lambda rel: resolve_viewable(rel, workspace)[0] is not None,
            change_body=COMPARE._change_body if HAS_SCRIPTS else None,
            find_credential=secret_patterns.find_credential) if CVIEW is not None else None
        self.lander = lander
        self.runner = (RUNNER.Runner(root=self.workspace if _another_project(self.workspace) else None)
                       if HAS_SCRIPTS else None)
        self.landing = landing
        self.orders_mirror = None
        self._sent = {}
        self._sent_mx = threading.Lock()
        self.reqlog = reqlog
        self._flight_mx = threading.Lock()
        self._flight = None
        self._flight_seq = 0
        self._home_cache = None
        self._doc_mx = threading.Lock()
        self._doc_cache = {}
        self._revs_cache = {}

    DOC_CACHE_MAX = 12

    def doc_view_kept(self, slug):
        """The kept /doc/<slug> text when every input is unchanged, else None."""
        hit = self._doc_cache.get(slug)
        if hit is None:
            return None
        with self._doc_mx:
            hit = self._doc_cache.get(slug)
            if hit is not None and hit[0] == self.home_key() and self._images_unchanged(hit[2]):
                return hit[1]
        return None

    def doc_view_json(self, slug, build):
        with self._doc_mx:
            key = self.home_key()
            hit = self._doc_cache.get(slug)
            if hit is not None and hit[0] == key and self._images_unchanged(hit[2]):
                return 200, hit[1]
            _IMG_SEEN.rec = {}
            try:
                code, text = build()
                seen = _IMG_SEEN.rec
            finally:
                _IMG_SEEN.rec = None
            if code == 200:
                if len(self._doc_cache) >= self.DOC_CACHE_MAX and slug not in self._doc_cache:
                    self._doc_cache.pop(next(iter(self._doc_cache)))
                self._doc_cache[slug] = (key, text, seen)
            return code, text

    def single_flight(self, build):
        arrived = self._flight_seq       # one int read; renders bump it only under the mutex
        with self._flight_mx:
            hit = self._flight
            if hit is not None and hit[0] > arrived:
                if hit[2] is not None:
                    raise hit[2]
                return hit[1]
            self._flight_seq += 1
            seq = self._flight_seq
            try:
                result = build()
            except Exception as e:
                self._flight = (seq, None, e)
                raise
            self._flight = (seq, result, None)
            return result

    def home_key(self):
        scripts = self.scripts_stamp()
        return (tuple(sorted(self.doc_revs().items())),
                orchdoc._dt.date.today().isoformat(), scripts, self.token,
                orchdoc.human_name(), self.cview.stamp() if self.cview is not None else None)

    @staticmethod
    def _images_unchanged(seen):
        """One `resolve_asset` per picture on the home page.
        """
        for url, relp in (seen or {}).items():
            try:
                p, now, _x = resolve_media(url)
            except Exception:
                return False
            if (now if p is not None else None) != relp:
                return False
        return True

    def scripts_stamp(self):
        """The count changes only when a folder, or a `.md` file in one, is added or removed, and
        either changes that folder's own time. `scripts_count()` itself costs about 0.9
        s on the live corpus (it models every file); this is one `scandir` per folder."""
        if not HAS_SCRIPTS:
            return None
        try:
            root = self.scripts._root_resolved()
            if root is None or not root.is_dir():
                return None
            out = []

            def walk(d, depth):
                out.append((str(d), d.stat().st_mtime_ns))
                if depth >= SCRIPTS.MAX_DEPTH:
                    return
                with os.scandir(str(d)) as it:
                    subs = [e for e in it if not e.name.startswith((".", "_"))
                            and e.is_dir()]
                for e in sorted(subs, key=lambda e: e.name):
                    walk(Path(e.path), depth + 1)
            walk(root, 0)
            return tuple(out)
        except Exception:
            # A walk that failed must never match the one before it.
            return ("unreadable", time.time_ns())

    def home_page(self):
        key = self.home_key()
        hit = self._home_cache
        if hit is not None and hit[0] == key and self._images_unchanged(hit[2]):
            return hit[1]
        idx = self.index()
        _IMG_SEEN.rec = {}
        try:
            with _timed("render"):
                nav, body = render_plate_view(idx, XrefTargets(idx))
                page = render_page(idx, nav, body, token=self.token,
                                   scripts=self.scripts_count(),
                                   collections=self.cview.rail() if self.cview is not None
                                   else None)
            seen = _IMG_SEEN.rec
        finally:
            _IMG_SEEN.rec = None
        self._home_cache = (key, page, seen)
        return page

    def scripts_count(self):
        """Folders in the corpus, or None when there is no corpus (then the rail omits it)."""
        if not HAS_SCRIPTS:
            return None
        try:
            listing = self.scripts.discover()
        except Exception:
            return None
        return len(listing["folders"]) if listing["exists"] else None

    def has_orders(self):
        return ORDERS_PAGE is not None and not _another_project(self.workspace)

    def orders_live(self):
        """True for the Reader of the main workspace that lands its saves.
        """
        return (self.landing is not None
                and Path(self.workspace).resolve() == Path(orchdoc.PROJECTS).resolve())

    def orders_data(self):
        return ORDERS_PAGE.data(
            orchs=[slug for slug, _ in discover_docs(self.workspace)],
            mirror=ORDERS_MIRROR.status(self.orders_mirror) if ORDERS_MIRROR else None,
            blocked=ORDERS_PAGE.write_blocked(self.orders_live()))

    def set_order(self, payload, headers):
        return ORDERS_PAGE.handle_set(
            payload, headers, blocked=ORDERS_PAGE.write_blocked(self.orders_live()),
            on_saved=(lambda row: self.orders_mirror.kick()) if self.orders_mirror else None)

    def viewable(self, rel):
        """(text, relposix, kind) for a text file under the workspace, or (None, why).
        ⛔ RE-RESOLVED FROM SCRATCH, exactly as `asset` is - the path the browser sends back is
        never trusted to be one this server put in a link."""
        p, relp, kind_or_why = resolve_viewable(rel, self.workspace)
        if p is None:
            return None, kind_or_why
        try:
            if p.stat().st_size > VIEW_MAX_BYTES:
                return None, "larger than %d bytes - not rendered here" % VIEW_MAX_BYTES
            text = p.read_bytes().decode("utf-8", errors="replace")
        except OSError as ex:
            return None, "could not read it (%s)" % type(ex).__name__
        kind = secret_patterns.find_credential(text)
        if kind:
            return None, ("refused: this file holds what looks like %s, so the viewer will "
                          "not show it" % kind)
        return (text, relp, kind_or_why), None

    def index(self):
        t0 = time.perf_counter()
        with self.lock:
            t1 = time.perf_counter()
            _req_add("lock", (t1 - t0) * 1000.0)
            try:
                return build_index(self.workspace)
            finally:
                _req_add("build", (time.perf_counter() - t1) * 1000.0)

    def doc_model(self, slug, fresh=False):
        """One doc's model, for the checks a save makes, or None for no such doc.
        """
        path = self.doc_path(slug)
        if path is None:
            return None
        if not fresh:
            hit = _MODEL_CACHE.get(str(path))
            if hit:
                return hit[1]
        return build_doc_model_cached(slug, path)

    def entry_context(self, slug):
        """For `GET /entry/`, which shows what a save just wrote and so needs the doc's CURRENT
        model - but only that doc's, and without `index()`'s lock. Nothing here waits on
        another request: the models are cached by file time and size, and the other
        docs' are the ones this process last built."""
        found = list(discover_docs(self.workspace))
        mine = next((p for s, p in found if s == slug), None)
        if mine is None:
            return None, []
        model = build_doc_model_cached(slug, mine)
        idx = []
        for s, p in found:
            if s == slug:
                idx.append(model)
                continue
            hit = _MODEL_CACHE.get(str(p))
            idx.append(hit[1] if hit else build_doc_model_cached(s, p))
        return model, idx

    def doc_path(self, slug):
        """The file for `slug`, or None. ⛔ THE ONLY WAY A CLIENT NAMES A DOCUMENT.

        The browser sends a slug and it is resolved against the docs this server DISCOVERED -
        never joined onto a path. `orchdoc.resolve_doc_arg` would also refuse an escape, but a
        server that can write must not rely on the tool it calls to be the boundary.
        """
        for found, path in discover_docs(self.workspace):
            if found == slug:
                return path
        return None

    def asset(self, rel):
        """Bytes for an image under the workspace, or None. ⛔ RE-RESOLVED FROM SCRATCH.

        The page sends back a path this server put in an `<img src>`, and it is resolved
        again here rather than trusted - exactly as `doc_path` resolves a slug against the
        documents it discovered instead of joining it onto a directory. A server that can
        write these documents must not let the browser name a file.
        """
        p, _relp, ctype = resolve_asset(rel, self.workspace)
        if p is None:
            return None
        try:
            return p.read_bytes(), ctype
        except OSError:
            return None

    def audio(self, rel):
        p, _relp, ctype = resolve_audio(rel, self.workspace)
        if p is None:
            return None
        try:
            return p, p.stat().st_size, ctype
        except OSError:
            return None

    def write_note(self, slug, eid, nid, text, delete, kind=None, cid=None, wait=None):
        """Shell out to `orchdoc.py note`. Returns the command's own JSON verdict.
        """
        path = self.doc_path(slug)
        if path is None:
            return {"ok": False, "error": "no such document on this page"}
        cmd = [sys.executable, str(Path(orchdoc.__file__).resolve()), "note",
               "--doc", str(path), "--json"]
        if eid:
            cmd += ["--id", eid]
        if nid:
            cmd += ["--note", nid]
        if kind:
            cmd += ["--kind", kind]
        if delete:
            cmd += ["--delete"]
        else:
            cmd += ["--text", text]
        return self._run_writer(cmd, cid, wait)

    def save_pasted_image(self, slug, raw):
        """Write one pasted image under `orchdoc-images/<doc>/`. -> {"ok", "path"} or error.
        ⛔ THE NAME IS OURS: a timestamp and random hex, the extension from the bytes."""
        import secrets as _secrets
        import time as _time
        if self.doc_path(slug) is None:
            return {"ok": False, "error": "no such document on this page"}
        ext = paste_ext(raw)
        if not ext:
            return {"ok": False, "error": "that is not a PNG, JPEG, GIF or WebP image"}
        if len(raw) > PASTE_MAX_BYTES:
            return {"ok": False, "error": "the image is over %d MB"
                                          % (PASTE_MAX_BYTES // (1024 * 1024))}
        d = Path(self.workspace).resolve() / PASTE_DIR / slug
        try:
            d.mkdir(parents=True, exist_ok=True)
            p = d / ("%s-%s%s" % (_time.strftime("%Y%m%d-%H%M%S"), _secrets.token_hex(3), ext))
            p.write_bytes(raw)
        except OSError as ex:
            return {"ok": False, "error": "could not save the image (%s)" % type(ex).__name__}
        return {"ok": True, "path": p.as_posix()}

    def write_doc_instruction(self, slug, text, cid=None, wait=None):
        """Shell out to `orchdoc.py instruct`: the human's instruction for the WHOLE doc, written as
        a new §3 W item carrying it as an INSTRUCTION note. Same single writer as a note."""
        path = self.doc_path(slug)
        if path is None:
            return {"ok": False, "error": "no such document on this page"}
        return self._run_writer([sys.executable, str(Path(orchdoc.__file__).resolve()),
                                 "instruct", "--doc", str(path), "--json", "--text", text], cid,
                                wait)

    def _land_args(self):
        if self.landing is None:
            return ["--no-land"]
        if self.landing == INLINE_LANDING:
            return []
        return ["--queue-landing"]

    def landing_status(self, cids=()):
        """GET /landing: what the indicator at the bottom of the page shows, each queued change
        with its doc's slug and note id (`jobs`), the ones landed lately (`done`), and, for each
        of `cids`, what became of that save. Waits on nothing."""
        if self.landing is None:
            out = {"ok": True, "enabled": False, "text": LANDING_OFF_TEXT}
        elif self.landing == INLINE_LANDING:
            out = {"ok": True, "enabled": True, "inline": True, "pending": 0, "running": False,
                   "failing": [], "unreadable": [], "stuck": [], "landed": 0, "last": None,
                   "alive": False, "jobs": [], "done": []}
        else:
            out = dict(self.landing.status(), ok=True)
            for j in list(out.get("jobs") or ()) + list(out.get("done") or ()) + \
                    list(out.get("copies") or ()):
                m = DOC_RE.match(Path(j.get("doc") or "").stem)
                j["slug"] = m.group(1) if m else ""
        if cids:
            out["cids"] = self.sent_status(cids)
        out["revs"] = self.doc_revs()
        return out

    def doc_revs(self):
        """The page compares it with what it holds and, for the doc on screen, asks `/revs/<slug>`
        which entries changed (a save made by another session) and draws only those
        again."""
        out = {}
        for slug, path in discover_docs(self.workspace):
            try:
                st = path.stat()
                out[slug] = "%x-%x" % (st.st_mtime_ns, st.st_size)
            except OSError:
                pass
        return out

    def entry_hashes(self, slug):
        """The model is the per-doc cached one: no lock.
        """
        path = self.doc_path(slug)
        if path is None:
            return None
        rev = self.doc_rev(path)
        if rev is None:
            return None
        return rev, self.hashes_of_model(slug, rev, None, path)[0]

    def entry_revs(self, slug):
        """`entry_hashes` plus the ids whose picture or audio file is missing now: (rev, ids, miss)
        or None."""
        path = self.doc_path(slug)
        rev = self.doc_rev(path) if path is not None else None
        if rev is None:
            return None
        ids, miss = self.hashes_of_model(slug, rev, None, path)
        return rev, ids, miss

    @staticmethod
    def doc_rev(path):
        """The doc file's time and size as `/landing` and `/revs` name them, or None."""
        try:
            st = Path(path).stat()
            return "%x-%x" % (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def hashes_of_model(self, slug, rev, model, path=None):
        """({entry id: hash}, [ids with a picture or audio file missing now]) for the doc at `rev`."""
        hit = self._revs_cache.get(slug)
        if hit is None or hit[0] != rev:
            if model is None:
                model = build_doc_model_cached(slug, path)
            bases, refs = {}, {}
            for i in model.get("entries") or ():
                bases[i["id"]] = entry_hash_base(i)
                r = entry_media_refs(i)
                if r:
                    refs[i["id"]] = r
            hit = (rev, bases, refs)
            self._revs_cache[slug] = hit
        bases, refs = hit[1], hit[2]
        ids, miss = {}, []
        for eid, b in bases.items():
            h = entry_hash_with_media(b, refs.get(eid))
            ids[eid] = h
            if h != b:
                miss.append(eid)
        return ids, miss

    def sent_status(self, cids):
        """{client id: {"state": "sending" | "done" | "saved" | "unknown", "reply"}}.

        "sending": its write is running now. "done": this run of the Reader answered it, and
        `reply` is that answer. "saved": a record on disk says a save with this id was written
        (the Reader restarted since). "unknown": no save with this id reached the writer."""
        out = {}
        for cid in list(cids)[:50]:
            if not isinstance(cid, str) or not orchdoc.CLIENT_ID_RE.match(cid):
                continue
            with self._sent_mx:
                hit = self._sent.get(cid)
            if hit is not None:
                out[cid] = {"state": hit["state"], "reply": hit.get("reply")}
                continue
            rec = self._sent_on_disk(cid)
            out[cid] = {"state": "saved", "reply": rec} if rec else {"state": "unknown"}
        return out

    def _sent_on_disk(self, cid):
        """The answer `orchdoc.py` recorded for the newest save with this client id, or None."""
        rec, newest = None, -1.0
        try:
            for p in (Path(self.workspace) / orchdoc.READER_SENT_REL).glob(cid + ".*.json"):
                try:
                    t = p.stat().st_mtime
                    if t > newest:
                        got = json.loads(p.read_text(encoding="utf-8"))
                        if isinstance(got, dict):
                            rec, newest = got, t
                except (OSError, ValueError):
                    continue
        except OSError:
            pass
        return dict(rec.get("reply") or {}, ok=True, duplicate=True) if rec else None

    def _run_writer(self, cmd, cid=None, wait=None):
        """Run one `orchdoc.py` write and return its own JSON verdict.

        With `cid` (the page's id for this save) a repeat of it writes nothing, the answer is
        kept for GET /landing?cid=, and a writer still running after WRITER_ANSWER_WAIT seconds
        is NOT a failure: the answer is {"ok": null, "pending": true}, the writer goes on, and
        the page asks for its verdict until it has one. The same save sent again while its
        writer runs waits for that writer instead of starting a second one.

        `wait` (seconds) replaces WRITER_ANSWER_WAIT: WRITER_BG_WAIT for a save the page sent
        from its outbox, which is answered "pending" at once.
        """
        with _timed("write"):
            return self._run_writer_timed(cmd, cid, wait)

    def _run_writer_timed(self, cmd, cid=None, wait=None):
        import time as _time
        cmd = list(cmd) + self._land_args() + (["--client-id", cid] if cid else [])
        if not cid:
            return self._writer_finish(self._run_writer_raw(cmd), None)
        now = _time.time()
        with self._sent_mx:
            hit = self._sent.get(cid)
            if hit is not None and hit["state"] == "sending" and hit.get("cmd") == cmd:
                ev = hit["event"]
            else:
                for k in [k for k, v in self._sent.items()
                          if v["state"] != "sending" and now - v["at"] > 3600]:
                    del self._sent[k]
                ev = threading.Event()
                self._sent[cid] = {"state": "sending", "reply": None, "at": now, "cmd": cmd,
                                   "event": ev}
                threading.Thread(target=self._writer_thread, args=(cmd, cid, ev),
                                 name="reader-writer", daemon=True).start()
        if ev.wait(WRITER_ANSWER_WAIT if wait is None else wait):
            with self._sent_mx:
                hit = self._sent.get(cid)
            if hit is not None and hit["state"] == "done":
                return dict(hit["reply"] or {})
        return {"ok": None, "pending": True, "cid": cid,
                "detail": "the writer on this computer has not answered yet; the page shows "
                          "the save as soon as it is on disk"}

    def _writer_thread(self, cmd, cid, ev):
        """Runs one writer for `_run_writer`, and records its verdict for GET /landing?cid=."""
        import time as _time
        try:
            got = self._writer_finish(self._run_writer_raw(cmd), cid)
        except BaseException:
            got = {"ok": False, "error": "the Reader failed while running the writer"}
        with self._sent_mx:
            self._sent[cid] = {"state": "done", "reply": got, "at": _time.time()}
        ev.set()

    def _writer_finish(self, got, cid):
        """What the page is told about one writer's verdict `got`."""
        if got.get("no_answer") and cid:
            # A writer that was stopped, or gave no answer, after it wrote: its record says the
            # change is on disk, so this is a save, not a failure. (A writer that answered "no"
            # wrote nothing, or deleted its record, so it is not asked.)
            got = self._sent_on_disk(cid) or got
        if got.get("ok") and got.get("queued") and self.landing not in (None, INLINE_LANDING):
            self.landing.notify()
        if got.get("ok") and self.landing is None and got.get("landed") is False:
            got["land_detail"] = ("landing is off on this reader (--no-land), so the change is "
                                  "saved on this computer and was NOT committed or pushed")
        return got

    def _run_writer_raw(self, cmd):
        import time as _time
        env = dict(os.environ, ORCHDOC_WORKSPACE=str(self.workspace),
                   ORCHDOC_REF=os.environ.get("ORCHDOC_REF") or orchdoc.CANONICAL_REF)
        env[orchdoc.READER_WRITE_ENV] = "1"
        env["ORCHDOC_READER_PORT"] = str(self.port or "")
        env = orchdoc.owner_writer_env(env)
        for attempt in range(WRITER_LOCK_RETRIES + 1):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=WRITER_HARD_CAP,
                                   encoding="utf-8", errors="replace", env=env,
                                   creationflags=NO_WINDOW)
            except subprocess.TimeoutExpired:
                return {"ok": False, "no_answer": True,
                        "error": "the writer on this computer ran for %d minutes without "
                                 "answering and was stopped; nothing it did was confirmed"
                                 % (WRITER_HARD_CAP // 60)}
            except Exception as ex:
                return {"ok": False, "no_answer": True,
                        "error": "the writer could not be run (%s)" % type(ex).__name__}
            out = (r.stdout or "").strip().splitlines()
            for line in reversed(out):
                try:
                    got = json.loads(line)
                except ValueError:
                    continue
                if isinstance(got, dict) and "ok" in got:
                    return got
            err = [ln.strip() for ln in (r.stderr or "").splitlines() if ln.strip()]
            # `orchdoc._lock` gave up before anything was read or written: run it again.
            if err and "is locked by another orchestrator" in err[-1] \
                    and attempt < WRITER_LOCK_RETRIES:
                _time.sleep(1.0 + attempt)
                continue
            break
        return {"ok": False, "no_answer": True,
                "error": "the writer gave no verdict (exit %d)%s - nothing was confirmed"
                         % (r.returncode, (": " + err[-1][:200]) if err else "")}


def make_handler(reader):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle_one_request(self):
            """⛔ A CLIENT THAT GOES AWAY IS ORDINARY, NOT AN ERROR.

            HTTP/1.1 keep-alive means a browser holds this connection open between requests,
            and it drops it whenever it likes - a closed tab, a reload, a navigation, or the
            server being stopped underneath it. The read then raises out of the handler
            THREAD, which prints a traceback nobody can act on next to a page that worked
            perfectly. `_send` has tolerated this on the WRITE side since the reader was
            built; the read side was simply never hit until a test started and stopped the
            server in the same process.
            """
            self._t0 = None
            try:
                BaseHTTPRequestHandler.handle_one_request(self)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError,
                    TimeoutError):
                self.close_connection = True
            finally:
                if getattr(self, "_counted", False):
                    self._counted = False
                    _flight_add(-1)
                if self._t0 is not None:
                    self._timing_line()
                _REQ.t = None

        def parse_request(self):
            self._t0 = time.perf_counter()
            self._at = time.time()
            self._code = None
            self._bytes = 0
            _REQ.t = {}
            self._land0 = _landing_brief(reader.landing)
            _flight_add(1)
            self._counted = True
            return BaseHTTPRequestHandler.parse_request(self)

        def send_response(self, code, message=None):
            self._code = code
            BaseHTTPRequestHandler.send_response(self, code, message)

        def _timing_line(self):
            """One line for the request just answered. ⛔ The path without its query string
            and fragment, and nothing the page sent."""
            if reader.reqlog is None:
                return
            try:
                t = _REQ.t or {}
                land1 = _landing_brief(reader.landing)
                states = (self._land0[0], land1[0])
                landing = "running" if "running" in states else land1[0]
                route = urllib_path(getattr(self, "path", "") or "")[:200] or "-"
                line = ("req %s %s %s %s total=%dms lock=%dms build=%dms render=%dms "
                        "write=%dms send=%dms bytes=%d landing=%s waiting=%d"
                        % (log_time(self._at),
                           re.sub(r"[^A-Z]", "", str(getattr(self, "command", "") or ""))[:10]
                           or "-", re.sub(r"\s", "", route) or "-",
                           self._code if self._code is not None else "-",
                           (time.perf_counter() - self._t0) * 1000.0, t.get("lock", 0),
                           t.get("build", 0), t.get("render", 0), t.get("write", 0),
                           t.get("send", 0), self._bytes, landing,
                           max(self._land0[1], land1[1])))
                reader.reqlog(line)
            except Exception:
                pass      # the log must never be the reason a request fails

        def _write_body(self, raw):
            self._bytes = getattr(self, "_bytes", 0) + len(raw)
            with _timed("send"):
                try:
                    self.wfile.write(raw)
                    return True
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                    return False

        def _send(self, body, ctype="text/html; charset=utf-8", code=200, extra=()):
            raw = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            for _k, _v in tuple(GATE.SAFE_HEADERS) + tuple(extra):
                self.send_header(_k, _v)
            self.end_headers()
            self._write_body(raw)

        def _send_bytes(self, raw, ctype, code=200):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            for _k, _v in GATE.SAFE_HEADERS:
                self.send_header(_k, _v)
            self.end_headers()
            self._write_body(raw)

        def _send_audio(self, p, size, ctype):
            """Read and written 64 KB at a time.
            """
            start, end, code = 0, size - 1, 200
            m = re.match(r"^bytes=(\d*)-(\d*)$", (self.headers.get("Range") or "").strip())
            if m and (m.group(1) or m.group(2)) \
                    and not (m.group(1) and m.group(2) and int(m.group(2)) < int(m.group(1))):
                a, b = m.group(1), m.group(2)
                if a == "":
                    start, end = max(size - int(b), 0), size - 1
                else:
                    start = int(a)
                    end = min(int(b), size - 1) if b else size - 1
                if size == 0 or start > end or start >= size:
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    for _k, _v in GATE.SAFE_HEADERS:
                        self.send_header(_k, _v)
                    self.end_headers()
                    return
                code = 206
            length = end - start + 1 if size else 0
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if code == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            for _k, _v in GATE.SAFE_HEADERS:
                self.send_header(_k, _v)
            self.end_headers()
            try:
                with open(p, "rb") as f:
                    f.seek(start)
                    left = length
                    while left > 0:
                        chunk = f.read(min(65536, left))
                        if not chunk:
                            self.close_connection = True
                            break
                        if not self._write_body(chunk):
                            self.close_connection = True
                            break
                        left -= len(chunk)
            except OSError:
                self.close_connection = True

        def _json(self, obj, code=200):
            self._send(json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8",
                       code)

        def _host_ok(self):
            """⛔ THE HOST HEADER MUST NAME THIS SERVER. A DNS-rebinding page is same-origin by
            the time it asks, so the browser will let it READ the answer - and every GET route
            answers with workspace content, `/` with the write token too. This is the one
            header such a page cannot choose, because it carries the attacker's own hostname.
            `do_GET` runs it before any route."""
            port = self.server.server_address[1]
            return (self.headers.get("Host") or "").strip().lower() in (
                "127.0.0.1:%d" % port, "localhost:%d" % port)

        def do_GET(self):
            path = self.path.split("?")[0]
            if not self._host_ok():
                self._send("refused: this request did not name this server as its host",
                           "text/plain; charset=utf-8", 403)
                return
            try:
                if not HAS_SCRIPTS and path.startswith(SCRIPT_ROUTES):
                    self._send("not found", "text/plain; charset=utf-8", 404)
                    return
                if path == "/":
                    def _home():
                        return reader.home_page()
                    page = reader.single_flight(_home)
                    self._send(page)
                    return
                if path.startswith("/batch/"):
                    try:
                        import batch_approval
                    except ImportError:
                        self._send("not found: this copy has no bulk-approval page",
                                   "text/plain; charset=utf-8", 404)
                        return
                    if _another_project(reader.workspace):
                        self._send("not found: this project has no bulk-approval page",
                                   "text/plain; charset=utf-8", 404)
                        return
                    body, code = batch_approval.page_for(urllib.parse.unquote(path[7:]))
                    self._send(body, "text/html; charset=utf-8", code)
                    return
                if path.startswith("/file/"):
                    got, why = reader.viewable(urllib.parse.unquote(path[6:]))
                    if got is None:
                        self._send("<!doctype html><meta charset=utf-8><title>not shown</title>"
                                   "<p>Not shown: %s</p><p><a href=\"/\">Back to the reader"
                                   "</a></p>" % html.escape(why or "no such file"),
                                   "text/html; charset=utf-8", 404)
                        return
                    text, relp, kind = got
                    ctx = None
                    if kind == "markdown":
                        ctx = _links_ctx(XrefTargets(reader.index()),
                                         base_rel=posixpath.dirname(relp), href_prefix="/")
                    self._send(render_file_page(
                        relp, text, kind, ctx,
                        token=reader.token if discover_docs(reader.workspace) else None))
                    return
                if path.startswith("/script/"):
                    d = reader.scripts.describe(urllib.parse.unquote(path[len("/script/"):]))
                    if not d.get("ok"):
                        self._json({"ok": False, "error": d.get("error")}, d.get("code", 404))
                        return
                    d["html"] = md_to_html(SCRIPTS.hide_library_header(d["text"]), script=True)
                    d["prov_html"] = render_prov_line(d.get("prov"))
                    d["notes"] = reader.script_notes.list(d.get("srel"))
                    self._json(d)
                    return
                if path.startswith("/script-diff/"):
                    parts = urllib.parse.unquote(path[len("/script-diff/"):]).split("/")
                    if len(parts) != 2:
                        self._json({"ok": False, "error": "a comparison names two script ids"},
                                   400)
                        return
                    a, b = (reader.scripts.describe(x) for x in parts)
                    bad = a if not a.get("ok") else b if not b.get("ok") else None
                    if bad:
                        self._json({"ok": False, "error": bad.get("error")},
                                   bad.get("code", 404))
                        return
                    dd = script_diff(a["text"], b["text"])
                    self._json(dict(dd, ok=True, **{"from": a["name"], "to": b["name"]}))
                    return
                if path.startswith("/script-compare/"):
                    v = reader.compare.view(urllib.parse.unquote(path[len("/script-compare/"):]))
                    if not v.get("ok"):
                        self._json({"ok": False, "error": v.get("error")}, v.get("code", 404))
                        return
                    body, stats = COMPARE.render(v)
                    self._json({"ok": True, "id": v["draft"]["id"],
                                "rewrite_id": v["rewrite"]["id"],
                                "draft_name": v["draft"]["name"],
                                "rewrite_name": v["rewrite"]["name"],
                                "folder": v["draft"]["folder"], "notes_rel": v["notes_rel"],
                                "notes_error": v["notes_error"], "html": body, "stats": stats,
                                "landing": reader.lander is not None})
                    return
                if path == "/library-sync-status":
                    st = reader.runner.status()
                    q = urllib.parse.parse_qs(self.path.partition("?")[2])
                    jid = (q.get("job") or [""])[0]
                    job = reader.lander.status(jid) if (jid and reader.lander) else None
                    if job:
                        st["covers"] = (reader.runner.covers(job.get("sha"),
                                                             st.get("workspace_sha"),
                                                             st.get("library_commits"))
                                        if st.get("known") else None)
                        st["started"] = job.get("runner")
                    self._json(dict(st, ok=True))
                    return
                if path.startswith("/script-landing/"):
                    st = reader.lander.status(path[len("/script-landing/"):]) \
                        if reader.lander else None
                    if st is None:
                        self._json({"ok": False,
                                    "error": "no landing by that id on this run of the reader "
                                             "- if it restarted, the save itself is still on "
                                             "disk"}, 404)
                        return
                    self._json(dict(st, ok=True))
                    return
                if path == "/documents":
                    self._send(render_documents_page(reader.workspace))
                    return
                if path == "/done":
                    self._send(render_done_page())
                    return
                if path == "/done/data":
                    if DONE is None:
                        self._json({"ok": False, "error": "done_feed.py could not be imported "
                                                          "(it has to sit in the same folder "
                                                          "as this file)"}, 500)
                        return
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    w = (q.get("w") or ["48h"])[0]
                    if w not in DONE_WINDOWS:
                        w = "48h"
                    self._json(DONE.feed(reader.workspace, DONE.DEFAULT_REF,
                                         DONE.parse_window(w), block=False))
                    return
                if path in ("/orders", "/orders/data"):
                    if not reader.has_orders():
                        self._send("not found: this Reader has no orders page",
                                   "text/plain; charset=utf-8", 404)
                    elif path == "/orders":
                        self._send(render_orders_page(reader.token), extra=(
                            ("X-Frame-Options", "DENY"),
                            ("Content-Security-Policy", "frame-ancestors 'none'")))
                    else:
                        self._json(reader.orders_data())
                    return
                if path == "/search":
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    self._send(json.dumps(search_all(
                        reader, (q.get("q") or [""])[0][:200])),
                        "application/json; charset=utf-8")
                    return
                if path == "/health":
                    self._send(json.dumps({"ok": True, "docs": len(reader.index())}),
                               "application/json; charset=utf-8")
                    return
                if path == "/doc-counts":
                    idx = reader.index()
                    with _timed("render"):
                        obj = rail_counts(idx)
                    self._json(obj)
                    return
                if path == "/landing":
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    cids = [c for c in ",".join(q.get("cid") or []).split(",") if c][:50]
                    self._json(reader.landing_status(cids))
                    return
                if path.startswith("/img/"):
                    got = reader.asset(urllib.parse.unquote(path[5:]))
                    if got is None:
                        self._send("no such image in this workspace",
                                   "text/plain; charset=utf-8", 404)
                        return
                    self._send_bytes(got[0], got[1])
                    return
                if path.startswith("/audio/"):
                    got = reader.audio(urllib.parse.unquote(path[7:]))
                    if got is None:
                        self._send("no such audio in this workspace",
                                   "text/plain; charset=utf-8", 404)
                        return
                    self._send_audio(*got)
                    return
                if path.startswith("/revs/"):
                    got = reader.entry_revs(urllib.parse.unquote(path[len("/revs/"):]))
                    if got is None:
                        self._json({"ok": False, "error": "no such document"}, 404)
                        return
                    self._json({"ok": True, "rev": got[0], "ids": got[1], "miss": got[2]})
                    return
                if path.startswith("/entry/"):
                    parts = urllib.parse.unquote(path[len("/entry/"):]).split("/")
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    d, idx = (reader.entry_context(parts[0]) if len(parts) == 2
                              else (None, []))
                    with _timed("render"):
                        ents = (d or {}).get("entries") or ()
                        pos = next((n for n, i in enumerate(ents) if i["id"] == parts[1]), None)
                        if pos is None:
                            self._json({"ok": False, "error": "no such entry"}, 404)
                            return
                        it = ents[pos]
                        show_doc = (q.get("show_doc") or [""])[0] == "1"
                        stub = ((q.get("stub") or [""])[0] == "1" and not show_doc
                                and is_lazy_entry(it))
                        raw = (render_entry_stub(it) if stub else
                               render_entry_html(cold_item(d, it), show_doc=show_doc,
                                                 xref=XrefTargets(idx)))
                        # `after`: the entry before it in its doc, so a page that does not have
                        # this entry yet (a W item just made from the instruction box) can put
                        # it, and its rail button, in place without reading the whole view.
                        out = {"ok": True, "html": raw, "h": entry_hash(it), "stub": stub,
                               "after": ents[pos - 1]["id"] if pos else "",
                               "nav": render_nav_item(it, show_doc=show_doc)}
                    self._json(out)
                    return
                if path.startswith("/entries/") or path.startswith("/match/"):
                    many = path.startswith("/entries/")
                    slug = urllib.parse.unquote(path[len("/entries/" if many else "/match/"):])
                    q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
                    d, idx = reader.entry_context(slug)
                    if d is None:
                        self._json({"ok": False, "error": "no such document"}, 404)
                        return
                    with _timed("render"):
                        if not many:
                            out = {"ok": True, "ids": lazy_match(d, (q.get("q") or [""])[0])}
                        else:
                            want = [x for x in ((q.get("ids") or [""])[0]).split(",") if x]
                            want = want[:LAZY_BATCH_MAX]
                            by_id = {}
                            for i in d["entries"]:
                                by_id.setdefault(i["id"], i)
                            xref = XrefTargets(idx)
                            items, missing = [], []
                            for eid in want:
                                it = by_id.get(eid)
                                if it is None:
                                    missing.append(eid)
                                    continue
                                items.append({"id": eid, "h": entry_hash(it),
                                              "html": render_entry_html(cold_item(d, it),
                                                                        xref=xref)})
                            out = {"ok": True, "items": items, "missing": missing}
                    self._json(out)
                    return
                if path.startswith("/doc/"):
                    slug = path[5:]
                    kept = reader.doc_view_kept(slug)
                    if kept is not None:
                        self._send(kept, "application/json; charset=utf-8", 200)
                        return
                    _pre = reader.doc_path(slug) if slug not in (
                        "__plate__", "plate", "__plateprio__", "plate-priority", TODAY_VIEW,
                        "today", "emails", "rule") else None
                    _pre_rev = reader.doc_rev(_pre) if _pre is not None else None
                    idx = reader.index()
                    with _timed("render"):
                        xref = XrefTargets(idx)
                        code, obj, raw = 200, None, None
                        if slug in ("__plate__", "plate"):
                            nav, body = render_plate_view(idx, xref)
                            obj = {"nav": nav, "body": render_today_strip(idx) + body}
                        elif slug in ("__plateprio__", "plate-priority"):
                            nav, body = render_plate_view(idx, xref, by_priority=True)
                            obj = {"nav": nav, "body": render_today_strip(idx) + body}
                        elif slug in (TODAY_VIEW, "today"):
                            nav, body = render_today_view(idx, xref)
                            obj = {"nav": nav, "body": body, "count": today_count(idx)}
                        elif slug == "rule":
                            nav, body = render_rules_view(xref)
                            obj = {"nav": nav, "body": body}
                        elif reader.cview is not None and \
                                urllib.parse.unquote(slug).startswith("c/"):
                            code, nav, body = reader.cview.page(urllib.parse.unquote(slug))
                            obj = {"nav": nav, "body": body}
                        elif HAS_SCRIPTS and slug in (SCRIPTS_VIEW, "scripts"):
                            nav, body = render_scripts_view(
                                reader.scripts.annotate_provenance(reader.scripts.discover()),
                                fr_marks=reader.fr_marks, workspace=reader.workspace)
                            obj = {"nav": nav, "body": RUNNER.status_line_html(
                                reader.runner.status(), html.escape) + PROD_BULK_BAR + body}
                        else:
                            d = next((d for d in idx if d["slug"] == slug), None)
                            if d is not None:
                                def _doc_text():
                                    nav, body = render_doc_view(d, xref, lazy=True)
                                    obj2 = {"nav": nav, "body": render_today_strip(idx) + body}
                                    if _pre_rev is not None:
                                        try:
                                            _ids, _miss = reader.hashes_of_model(slug, _pre_rev, d)
                                            obj2["revs"] = {"rev": _pre_rev, "ids": _ids,
                                                            "miss": _miss}
                                        except Exception:
                                            pass
                                    return 200, json.dumps(obj2, ensure_ascii=False)
                                code, raw = reader.doc_view_json(slug, _doc_text)
                            else:
                                code, obj = 404, {"nav": "", "body": "not found"}
                        if raw is None:
                            raw = json.dumps(obj, ensure_ascii=False)
                    self._send(raw, "application/json; charset=utf-8", code)
                    return
                self._send("not found", "text/plain; charset=utf-8", 404)
            except Exception as e:  # never let one bad doc take the reader down
                self._send("reader error: %s" % html.escape(str(e)),
                           "text/plain; charset=utf-8", 500)

        def _today_post(self):
            """§2.0: add / done / undo / stop. Same gate as a note; `orchdoc.py today` writes."""
            payload, err = _reader_gate(self.headers, self.rfile, reader.token,
                                              reader.port, host=HOST)
            if err:
                self._send(json.dumps({"ok": False, "error": err[1]}),
                           "application/json; charset=utf-8", err[0])
                return

            def no(why):
                self._send(json.dumps({"ok": False, "error": why}),
                           "application/json; charset=utf-8", 400)
            cid = payload.get("cid")
            if cid is not None and not (isinstance(cid, str) and orchdoc.CLIENT_ID_RE.match(cid)):
                return no(CID_REFUSAL)
            slug, act = payload.get("doc"), payload.get("act")
            # One doc's model, without the global lock (see `Reader.doc_model`).
            model = reader.doc_model(slug)
            if model is None:
                return no("no such document")
            if act == "add":
                text, repeat = payload.get("text"), payload.get("repeat") or "no"
                if not isinstance(text, str) or not text.strip() or len(text) > NOTE_MAX_CHARS:
                    return no("an item needs text, at most %d characters" % NOTE_MAX_CHARS)
                if not isinstance(repeat, str) or orchdoc.parse_repeat(repeat) is None:
                    return no("that is not a repeat period this understands")
                args = ["--add", text, "--repeat", repeat]
            elif act in ("done", "undo", "stop"):
                eid = payload.get("id")
                if not any(i["id"] == eid and i.get("today") for i in model["entries"]):
                    model = reader.doc_model(slug, fresh=True) or model
                if not any(i["id"] == eid and i.get("today") for i in model["entries"]):
                    return no("that is not a §2.0 item on this page - reload it")
                args = ["--" + act, eid]
            elif act == "priority":
                eid, choice = payload.get("id"), payload.get("choice")
                import priority as _prio_w
                if not isinstance(choice, str) or _prio_w.choice_norm(choice) is None:
                    return no("the priority is one of: " + ", ".join(_prio_w.CHOICES))
                if not any(i["id"] == eid and not i["archived"] for i in model["entries"]):
                    model = reader.doc_model(slug, fresh=True) or model
                if not any(i["id"] == eid and not i["archived"] for i in model["entries"]):
                    return no("that is not a live entry on this page - reload it")
                args = ["--priority", eid, "--choice", _prio_w.choice_norm(choice)]
            elif act == "tick":
                import reader_status as _rs
                eid, box = payload.get("id"), payload.get("box")
                if not isinstance(box, str) or not box.strip() or len(box) > NOTE_MAX_CHARS:
                    return no("the box's text is 1 to %d characters" % NOTE_MAX_CHARS)
                if not (isinstance(eid, str) and _rs.is_todo(eid)):
                    return no("only a to-do (T) entry has boxes to mark Done")
                if not any(i["id"] == eid and not i["archived"] for i in model["entries"]):
                    model = reader.doc_model(slug, fresh=True) or model
                if not any(i["id"] == eid and not i["archived"] for i in model["entries"]):
                    return no("that is not a live entry on this page - reload it")
                path = reader.doc_path(slug)
                wargs = ["tick-box", eid, "--doc", str(path), "--box", box, "--json"]
                if not _rs.is_own_doc(path):
                    wargs.append("--not-mine")
                self._send(json.dumps(reader._run_writer(
                    [sys.executable, str(Path(orchdoc.__file__).resolve())] + wargs, cid,
                    WRITER_BG_WAIT if (cid and payload.get("bg")) else None)),
                    "application/json; charset=utf-8", 200)
                return
            elif act in ("status", "unstatus"):
                import reader_status as _rs
                eid = payload.get("id")
                _m_id = orchdoc.ID_RE.match(eid) if isinstance(eid, str) else None
                if not _m_id or _m_id.group(1) != eid:
                    return no("that is not an entry id")
                path = reader.doc_path(slug)
                if act == "status":
                    choice, reason = payload.get("choice"), payload.get("reason") or ""
                    if choice not in _rs.STATUS_FOR:
                        return no("the choice is done, superseded, defer or back")
                    if not isinstance(reason, str) or len(reason) > 1000:
                        return no("the reason is one short line")
                    if not any(i["id"] == eid and _rs.offer(i) for i in model["entries"]):
                        model = reader.doc_model(slug, fresh=True) or model
                    if not any(i["id"] == eid and _rs.offer(i) for i in model["entries"]):
                        return no("that entry is not open on this page - reload it")
                    wargs = _rs.writer_args(path, eid, choice, reason)
                    close = payload.get("close")
                    if close not in (None, "", "finish", "override"):
                        return no("close is finish or override")
                    if close == "finish" and choice != "done":
                        return no("only Done can tick every box as finished")
                    if close:
                        wargs += ["--close-boxes", close]
                else:
                    undo = payload.get("undo")
                    if not isinstance(undo, dict) or len(json.dumps(undo)) > 20000:
                        return no("nothing to undo")
                    wargs = ["resolve", eid, "--doc", str(path), "--status", "OPEN",
                             "--ruling", "undo", "--undo-json", json.dumps(undo)]
                    if not _rs.is_own_doc(path):
                        wargs.append("--not-mine")
                self._send(json.dumps(reader._run_writer(
                    [sys.executable, str(Path(orchdoc.__file__).resolve())] + wargs +
                    ["--json"], cid, WRITER_BG_WAIT if (cid and payload.get("bg")) else None)),
                    "application/json; charset=utf-8", 200)
                return
            else:
                return no("unknown action")
            path = reader.doc_path(slug)
            self._send(json.dumps(reader._run_writer(
                [sys.executable, str(Path(orchdoc.__file__).resolve()), "today",
                 "--doc", str(path), "--json"] + args, cid,
                WRITER_BG_WAIT if (cid and payload.get("bg")) else None)),
                "application/json; charset=utf-8", 200)

        def _image_post(self):
            """A pasted image. The same token and host checks as a note, a larger body."""
            import base64 as _b64
            payload, err = _reader_gate(self.headers, self.rfile, reader.token,
                                              reader.port, host=HOST,
                                              max_body=PASTE_MAX_BYTES * 4 // 3 + 4096)
            if err:
                self._send(json.dumps({"ok": False, "error": err[1]}),
                           "application/json; charset=utf-8", err[0])
                return
            slug, data = payload.get("doc"), payload.get("data")
            if not isinstance(slug, str) or not isinstance(data, str):
                self._send(json.dumps({"ok": False, "error": "bad request shape"}),
                           "application/json; charset=utf-8", 400)
                return
            if reader.doc_path(slug) is None:
                self._send(json.dumps({"ok": False, "error": "no such document"}),
                           "application/json; charset=utf-8", 400)
                return
            try:
                raw = _b64.b64decode(data.split(",", 1)[-1], validate=True)
            except ValueError:
                self._send(json.dumps({"ok": False, "error": "the image data is not base64"}),
                           "application/json; charset=utf-8", 400)
                return
            self._send(json.dumps(reader.save_pasted_image(slug, raw)),
                       "application/json; charset=utf-8", 200)

        def do_POST(self):
            """The ONLY writes on this server. Four checks, then an allowlist, then the tool.
            """
            if _DRAINING.is_set():
                self.close_connection = True
                self._send(json.dumps({"ok": False, "error": "it never reached the writer: the "
                                       "Reader is restarting onto new code; it is sent again in "
                                       "a few seconds"}),
                           "application/json; charset=utf-8", 503)
                return
            path = urllib_path(self.path)
            if path == "/client-perf":
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                body = self.rfile.read(n) if 0 < n <= CLIENT_PERF_BODY_MAX else b""
                if n > CLIENT_PERF_BODY_MAX:
                    self.close_connection = True
                client_perf_append(body)
                self._send_bytes(b"", "text/plain; charset=utf-8", 204)
                return
            if not HAS_SCRIPTS and path.startswith(SCRIPT_ROUTES):
                self._send(json.dumps({"ok": False, "error": "this Reader has no script features"}),
                           "application/json; charset=utf-8", 404)
                return
            if path in _SCRIPT_KEYS:
                self._script_post(path)
                return
            if path == "/collection/note":
                self._collection_note_post()
                return
            if path == "/full-rewrite/review":
                self._full_rewrite_post()
                return
            if path.startswith("/script-review-request/"):
                self._review_request_post(
                    urllib.parse.unquote(path[len("/script-review-request/"):]))
                return
            if path == "/orders/set":
                payload, err = _reader_gate(self.headers, self.rfile, reader.token, reader.port,
                                            host=HOST)
                if err:
                    self._json({"ok": False, "error": err[1]}, err[0])
                elif not reader.has_orders():
                    self._json({"ok": False, "error": "this Reader has no orders page"}, 404)
                else:
                    code, obj = reader.set_order(payload, self.headers)
                    self._json(obj, code)
                return
            if path == "/image":
                self._image_post()
                return
            if path == "/today":
                self._today_post()
                return
            if path == "/file-note":
                self._file_note_post()
                return
            if path not in ("/note", "/instruct", "/instruct-doc"):
                self._send(json.dumps({"ok": False, "error": "not found"}),
                           "application/json; charset=utf-8", 404)
                return
            payload, err = _reader_gate(self.headers, self.rfile, reader.token,
                                              reader.port, host=HOST)
            if err:
                self._send(json.dumps({"ok": False, "error": err[1]}),
                           "application/json; charset=utf-8", err[0])
                return

            named = [k for k in ("role", "to", "mailbox", "path", "doc_path", "kind")
                     if k in payload]
            if named:
                self._send(json.dumps(
                    {"ok": False,
                     "error": "this endpoint does not accept %s - an instruction is written "
                              "to the entry the page named and to nowhere else, and which "
                              "document that is comes from this server"
                              % ", ".join(sorted(named))}),
                    "application/json; charset=utf-8", 400)
                return

            if path == "/instruct-doc":
                if "id" in payload or "nid" in payload or "del" in payload:
                    self._send(json.dumps(
                        {"ok": False, "error": "an instruction for the whole doc names no "
                                               "entry and no note"}),
                        "application/json; charset=utf-8", 400)
                    return
                payload = dict(payload, id="")
            slug = payload.get("doc")
            eid = payload.get("id")
            nid = payload.get("nid") or ""
            text = payload.get("text") or ""
            _box = payload.get("box")
            if _box is not None and (path != "/instruct" or not isinstance(_box, str)
                                     or box_instruct.clean_box(_box) is None):
                self._send(json.dumps({"ok": False, "error": "box is only for /instruct and "
                                                              "must be the box's text"}),
                           "application/json; charset=utf-8", 400)
                return
            delete = bool(payload.get("del"))
            if not isinstance(slug, str) or not isinstance(eid, str) \
                    or not isinstance(nid, str) or not isinstance(text, str):
                self._send(json.dumps({"ok": False, "error": "bad request shape"}),
                           "application/json; charset=utf-8", 400)
                return
            cid = payload.get("cid")
            if cid is not None and not (isinstance(cid, str) and orchdoc.CLIENT_ID_RE.match(cid)):
                self._send(json.dumps({"ok": False, "error": CID_REFUSAL}),
                           "application/json; charset=utf-8", 400)
                return
            if path == "/instruct" and (delete or nid):
                self._send(json.dumps(
                    {"ok": False,
                     "error": "an instruction is only ever added here; edit or delete it as "
                              "a note"}),
                    "application/json; charset=utf-8", 400)
                return
            if _box is not None and text.strip():
                text = box_instruct.compose(_box, text)
            if not delete and (not text.strip() or len(text) > NOTE_MAX_CHARS):
                self._send(json.dumps({"ok": False,
                                       "error": "a note must have text, and at most %d "
                                                "characters" % NOTE_MAX_CHARS}),
                           "application/json; charset=utf-8", 400)
                return

            wait = WRITER_BG_WAIT if (cid and payload.get("bg")) else None
            model = reader.doc_model(slug)
            if model is None:
                self._send(json.dumps(
                    {"ok": False,
                     "error": "no document called %r is served by this reader - the page "
                              "names one of the docs it was given, never a path" % slug}),
                    "application/json; charset=utf-8", 400)
                return
            if path == "/instruct-doc":
                result = reader.write_doc_instruction(slug, text, cid=cid, wait=wait)
                if result.get("ok"):
                    result["role"] = model["slug"]
                self._send(json.dumps(result), "application/json; charset=utf-8", 200)
                return
            def _find(m):
                e = next((i for i in m.get("entries", []) if i["id"] == eid), None)
                ok = e is not None and (not nid or nid in [n["nid"] for n in e.get("notes") or ()])
                return e, ok
            entry, found = _find(model)
            if not found:
                model = reader.doc_model(slug, fresh=True) or model
                entry, found = _find(model)
            if entry is None:
                self._send(json.dumps({"ok": False,
                                       "error": "that entry is not on this page - reload it"}),
                           "application/json; charset=utf-8", 400)
                return
            if nid and nid not in [n["nid"] for n in entry.get("notes") or ()]:
                self._send(json.dumps({"ok": False,
                                       "error": "that note is not on this entry - reload it"}),
                           "application/json; charset=utf-8", 400)
                return
            if _box is not None and not box_instruct.entry_has_box(entry.get("md") or "", _box):
                model = reader.doc_model(slug, fresh=True) or model
                entry = _find(model)[0] or entry
                if not box_instruct.entry_has_box(entry.get("md") or "", _box):
                    self._send(json.dumps({"ok": False,
                                           "error": "that box is not on this entry now - "
                                                    "reload the page"}),
                               "application/json; charset=utf-8", 200)
                    return

            if path == "/note":
                result = reader.write_note(slug, eid, nid, text, delete, cid=cid, wait=wait)
                self._send(json.dumps(result), "application/json; charset=utf-8", 200)
                return

            result = reader.write_note(slug, eid, "", text, False, kind="instruction", cid=cid,
                                       wait=wait)
            if result.get("ok"):
                result["role"] = model["slug"]
            self._send(json.dumps(result), "application/json; charset=utf-8", 200)

        def _file_note_post(self):
            """A note on a file in the workspace. The page names the file; this server checks it
            is one it would show, picks the OrchDoc (the first one found, or the `doc` slug the
            page sent), and writes through the same single writer as /note:

              no entry yet for this file  ->  `orchdoc.py instruct` opens one, titled
                                              "Notes on the file <path>.", with the path in it
              an entry already exists     ->  the note is added to that entry

            Either way it is an INSTRUCTION note, so the orchestrator must acknowledge it."""
            payload, err = _reader_gate(self.headers, self.rfile, reader.token, reader.port,
                                        host=HOST)
            if err:
                self._json({"ok": False, "error": err[1]}, err[0])
                return
            extra = sorted(set(payload) - {"token", "file", "text", "doc"})
            if extra:
                self._json({"ok": False, "error": "unexpected field(s) %s" % ", ".join(extra)}, 400)
                return
            file_, text, doc = payload.get("file"), payload.get("text"), payload.get("doc")
            if not isinstance(file_, str) or not isinstance(text, str) or \
                    not (doc is None or isinstance(doc, str)):
                self._json({"ok": False, "error": "bad request shape"}, 400)
                return
            if not text.strip() or len(text) > NOTE_MAX_CHARS:
                self._json({"ok": False, "error": "a note must have text, and at most %d "
                                                  "characters" % NOTE_MAX_CHARS}, 400)
                return
            got, why = reader.viewable(file_)
            if got is None:
                self._json({"ok": False, "error": "that file is not shown: %s" % why}, 400)
                return
            relp = got[1]
            docs = discover_docs(reader.workspace)
            slug = doc or (docs[0][0] if docs else "")
            model = reader.doc_model(slug, fresh=True) if slug else None
            if model is None:
                self._json({"ok": False, "error": "there is no OrchDoc to put the note in yet"}, 400)
                return
            marker = "Notes on the file %s." % relp
            hit = next((e for e in model.get("entries", [])
                        if marker in (e.get("raw_title") or e.get("title") or "")), None)
            if hit:
                result = reader.write_note(slug, hit["id"], "", text, False, kind="instruction")
            else:
                result = reader.write_doc_instruction(
                    slug, "%s The file: `%s`. Note: %s" % (marker, relp, text.strip()))
            if result.get("ok"):
                result["role"] = model["slug"]
            self._json(result)

        def _script_post(self, path):
            """The script writes. ⛔ THE SAME GATE AS /note - the same function, the same four
            checks - with a larger body cap because a script is larger than a note.
            """
            payload, err = _reader_gate(
                self.headers, self.rfile, reader.token, reader.port,
                max_body=WHY_MAX_BODY if path in ("/script/why", "/script/approve-plan",
                                                  "/script/approve", "/script/note",
                                                  "/script/production-plan", "/script/production",
                                                  "/script/production-bulk-plan",
                                                  "/script/production-bulk")
                else SCRIPT_MAX_BODY,
                host=HOST)
            if err:
                self._json({"ok": False, "error": err[1]}, err[0])
                return
            extra = sorted(set(payload) - _SCRIPT_KEYS[path])
            named = [k for k in extra if k.lower() in _PATH_KEYS]
            if named:
                self._json({"ok": False,
                            "error": "this endpoint does not accept %s - a script is named by "
                                     "the id this server issued, never by a path, and where a "
                                     "save goes is decided here, not by the page"
                                     % ", ".join(named)}, 400)
                return
            if extra:
                self._json({"ok": False,
                            "error": "unexpected field(s) %s - refused rather than ignored, so "
                                     "a mistake is loud" % ", ".join(extra)}, 400)
                return
            if path in ("/script/approve-plan", "/script/approve"):
                self._approve_post(path, payload.get("id"))
                return
            if path == "/script/note":
                self._script_note_post(payload)
                return
            if path.startswith("/script/production"):
                self._production_post(path, payload)
                return
            text = payload.get("text")
            if not isinstance(text, str) or len(text) > SCRIPT_MAX_CHARS:
                self._json({"ok": False, "error": "the text must be a string of at most %d "
                                                  "characters" % SCRIPT_MAX_CHARS}, 400)
                return

            if path == "/script/why":
                sid, key = payload.get("id"), payload.get("k")
                if not isinstance(sid, str) or not isinstance(key, str):
                    self._json({"ok": False, "error": "bad request shape"}, 400)
                    return
                result = reader.compare.save(sid, key, text)
                if not result.get("ok"):
                    self._json({"ok": False, "error": result.get("error")},
                               result.get("code", 400))
                    return
                result.pop("code", None)
                if result.get("changed"):
                    if reader.lander is None:
                        result["landing"] = {
                            "state": "disabled", "branch": "",
                            "reason": "this reader was started with landing turned off "
                                      "(--no-land), so the note was NOT committed or pushed."}
                    else:
                        jid = reader.lander.submit(result["anchor_rel"], result["notes_rel"],
                                                   result.get("history_rels"), "why-notes",
                                                   result["opened_name"],
                                                   result.get("snapshot_rel"))
                        result["landing"] = reader.lander.status(jid)
                self._json(result)
                return

            if path == "/script/preview":
                base = payload.get("base")
                if not isinstance(base, str) or len(base) > SCRIPT_MAX_CHARS:
                    self._json({"ok": False, "error": "base must be a string"}, 400)
                    return
                dd = script_diff(base, text)
                self._json({"ok": True, "html": md_to_html(text, script=True),
                            "diff": dd["html"],
                            "added": dd["added"], "removed": dd["removed"],
                            "same": dd["same"]})
                return

            sid, expect = payload.get("id"), payload.get("expect")
            if not isinstance(sid, str) or not isinstance(expect, str):
                self._json({"ok": False, "error": "bad request shape"}, 400)
                return
            result = reader.scripts.save(sid, text, expect)
            if not result.get("ok"):
                self._json({"ok": False, "error": result.get("error")},
                           result.get("code", 400))
                return
            result.pop("code", None)
            if result.get("changed"):
                if reader.lander is None:
                    result["landing"] = {
                        "state": "disabled", "branch": "",
                        "reason": "this reader was started with landing turned off "
                                  "(--no-land), so the save was NOT committed or pushed."}
                else:
                    jid = reader.lander.submit(result["anchor_rel"], result["target_rel"],
                                               result.get("history_rels"), result["mode"],
                                               result["opened_name"],
                                               result.get("snapshot_rel"))
                    result["landing"] = reader.lander.status(jid)
            self._json(result)

        def _script_note_post(self, payload):
            """The full text is kept or refused, never cut.
            """
            f, why = reader.scripts.resolve(payload.get("id"))
            if f is None:
                self._json({"ok": False, "error": why}, 400)
                return
            ok, got = reader.script_notes.add(f["relroot"], payload.get("text"), source="laptop")
            if not ok:
                self._json({"ok": False, "error": got}, 400)
                return
            self._json({"ok": True, "note": got, "notes": reader.script_notes.list(f["relroot"])})

        def _collection_note_post(self):
            """The same gate as every write. The page names the collection by its id and the
            document by the id this run issued, never by a path; the note goes to
            the note store (a per-machine file), never into the document. The only
            write route a collection has: a collection's documents are read-only."""
            payload, err = _reader_gate(
                self.headers, self.rfile, reader.token, reader.port,
                max_body=WHY_MAX_BODY, host=HOST)
            if err:
                self._json({"ok": False, "error": err[1]}, err[0])
                return
            extra = sorted(set(payload) - {"token", "cid", "id", "text"})
            if extra or reader.cview is None:
                self._json({"ok": False, "error": "unexpected field(s) %s - refused" %
                            ", ".join(extra) if extra else "no collections here"}, 400)
                return
            code, out = reader.cview.add_note(payload.get("cid"), payload.get("id"),
                                              payload.get("text"))
            self._json(out, code)

        def _full_rewrite_post(self):
            """The same gate as every write (token, origin, size).
            """
            payload, err = _reader_gate(
                self.headers, self.rfile, reader.token, reader.port,
                max_body=WHY_MAX_BODY, host=HOST)
            if err:
                self._json({"ok": False, "error": err[1]}, err[0])
                return
            if (set(payload) - {"token", "key", "reviewed", "ver"}
                    or not isinstance(payload.get("reviewed"), bool)):
                self._json({"ok": False, "error": "bad request shape"}, 400)
                return
            # Only a script the list names can be marked; clearing any well-formed key is
            # allowed, so a stale mark can always be removed.
            if payload["reviewed"] and not FRW.known_key(payload.get("key"), reader.workspace):
                self._json({"ok": False, "error": "not a script on the list"}, 400)
                return
            ok, why = reader.fr_marks.set(payload.get("key"), payload["reviewed"],
                                          payload.get("ver"))
            if not ok:
                self._json({"ok": False, "error": why}, 400)
                return
            self._json({"ok": True, "reviewed": payload["reviewed"]})

        def _review_request_post(self, sid):
            """Approve & Review: write one review request file (never approve, never touch the
            script). The same gate as every script write (token, origin, size); the
            body carries the token and nothing else; the script is named by the id
            in the path (an id this server issued, never a file path) and resolved
            and confined by Corpus."""
            payload, err = _reader_gate(
                self.headers, self.rfile, reader.token, reader.port,
                max_body=WHY_MAX_BODY, host=HOST)
            if err:
                self._json({"ok": False, "error": err[1]}, err[0])
                return
            if set(payload) - {"token"} or not sid:
                self._json({"ok": False, "error": "bad request shape"}, 400)
                return
            result = reader.scripts.send_review_request(sid)
            code = result.pop("code", 200)
            self._json(result, code) if not result.get("ok") else self._json(result)

        def _approve_post(self, path, sid):
            """The token, origin and size checks already ran in _script_post (the same gate as
            every script write); the script is named by the id this server issued,
            and resolved and confined by Corpus. /script/approve is landed like a
            save."""
            if not isinstance(sid, str):
                self._json({"ok": False, "error": "bad request shape"}, 400)
                return
            if path == "/script/approve-plan":
                result = reader.scripts.approve_plan(sid)
                code = result.pop("code", 200)
                if not result.get("ok"):
                    # a refusal of the REQUEST (bad id, not approvable) is a 4xx; a failure of
                    # the command (missing, no answer) is a 200 the page shows in the pop-up
                    self._json(result, code)
                else:
                    self._json(result)
                return
            result = reader.scripts.approve(sid)
            code = result.pop("code", 200)
            prior = result.pop("prior", None)
            if not result.get("ok"):
                self._json(result, code)
                return
            if result.get("changed"):
                if reader.lander is None:
                    result["landing"] = {
                        "state": "disabled", "branch": "",
                        "reason": "this reader was started with landing turned off "
                                  "(--no-land), so the approval was NOT committed or pushed."}
                else:
                    moved = (result.get("folder_before") != result.get("folder_after")
                             or result.get("app_change") not in (None, "none"))
                    jid = reader.lander.submit_approve(result["adds"], result["removes"],
                                                       result["opened_rel"], result["name"],
                                                       prior=prior, start_runner=moved)
                    result["landing"] = reader.lander.status(jid)
            self._json(result)

        def _production_post(self, path, payload):
            """The gate ran in _script_post.
            """
            if path == "/script/production-bulk-plan":
                self._json(reader.scripts.production_bulk_plan())
                return
            if path == "/script/production-bulk":
                ids = payload.get("ids")
                if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
                    self._json({"ok": False, "error": "bad request shape"}, 400)
                    return
                result = reader.scripts.production_bulk_apply(ids)
            else:
                sid, action = payload.get("id"), payload.get("action")
                if not isinstance(sid, str) or not isinstance(action, str):
                    self._json({"ok": False, "error": "bad request shape"}, 400)
                    return
                if path == "/script/production-plan":
                    result = reader.scripts.production_plan(sid, action)
                    code = result.pop("code", 200)
                    self._json(result, code if not result.get("ok") else 200)
                    return
                result = reader.scripts.production_apply(sid, action)
            code = result.pop("code", 200)
            prior = result.pop("prior", None)
            if not result.get("ok"):
                self._json(result, code)
                return
            if result.get("changed"):
                if reader.lander is None:
                    result["landing"] = {
                        "state": "disabled", "branch": "",
                        "reason": "this reader was started with landing turned off "
                                  "(--no-land), so the change was NOT committed or pushed."}
                else:
                    jid = reader.lander.submit_production(result["adds"], result["removes"],
                                                          result["opened_rel"], result["name"],
                                                          prior=prior)
                    result["landing"] = reader.lander.status(jid)
            self._json(result)

        def log_message(self, *a):
            pass
    return H


def urllib_path(raw):
    return raw.split("?")[0].split("#")[0]


_FLIGHT_MX = threading.Lock()
_FLIGHT = [0]
_DRAINING = threading.Event()


def _flight_add(n):
    with _FLIGHT_MX:
        _FLIGHT[0] += n


def _flight_now():
    with _FLIGHT_MX:
        return _FLIGHT[0]


def _bind(a, wait=None, say=None):
    """Bind the port. A process started by a restart (READER_BIND_WAIT seconds) retries until the
    process it replaces has closed its socket; any other start tries once."""
    if wait is None:
        try:
            wait = float(os.environ.get("READER_BIND_WAIT") or 0)
        except ValueError:
            wait = 0.0
    t0 = time.monotonic()
    end = t0 + wait
    told = False
    while True:
        try:
            srv = _Server((HOST, a.port), _StartingHandler)
            if say is not None:
                say("restart: the new process bound port %d after %.1f s" % (a.port, time.monotonic() - t0))
            return srv
        except OSError as e:
            if say is not None and not told:
                told = True
                say("restart: the new process could not bind port %d yet (%s); retrying for up "
                    "to %d s" % (a.port, str(e)[:160], wait))
            if time.monotonic() >= end:
                raise
            time.sleep(0.2)


class _Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def __init__(self, *args, **kw):
        self._conns = set()
        self._conns_mx = threading.Lock()
        ThreadingHTTPServer.__init__(self, *args, **kw)

    def process_request(self, request, client_address):
        with self._conns_mx:
            self._conns.add(request)
        ThreadingHTTPServer.process_request(self, request, client_address)

    def shutdown_request(self, request):
        with self._conns_mx:
            self._conns.discard(request)
        ThreadingHTTPServer.shutdown_request(self, request)

    def drop_connections(self):
        """End every open connection (a restart's old process, after it has stopped accepting and
        is idle). A handler reading an idle one gets end-of-file and ends; a browser opens a new
        connection, which the new process answers. Returns how many it ended."""
        import socket as _socket
        with self._conns_mx:
            conns = list(self._conns)
        for c in conns:
            try:
                c.shutdown(_socket.SHUT_RDWR)
            except OSError:
                pass
        return len(conns)


class _StartingHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 5        # a client that declares a body and never sends it cannot hold a thread

    def _starting(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if 0 < n <= 1 << 20:
            try:
                self.rfile.read(n)
            except OSError:
                pass
        body = (b"<!doctype html><meta charset=utf-8><meta http-equiv=refresh content=2>"
                b"<title>OrchDoc Reader starting</title><p>The Reader is starting. "
                b"This page reloads itself.</p>")
        try:
            self.send_response(503)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Retry-After", "2")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except OSError:
            pass
        self.close_connection = True

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = do_OPTIONS = _starting

    def log_message(self, *args):
        pass


PROCESS_POWER_THROTTLING = 4               # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
POWER_THROTTLING_EXECUTION_SPEED = 0x1


def opt_out_of_ecoqos(kernel32=None, throttle=False):
    """Left system-managed, Windows 11 put the live Reader (started below-normal, with no window)
    on efficiency scheduling: py-spy showed every function in a Scripts page load slower by
    the same factor, and the load cost 4.2-4.9 s of CPU against 0.8 s in a fresh Reader on
    the same code and files. Setting this on the live process alone brought it to 0.9 s.
    True when Windows took the setting; False elsewhere or on any failure (never raises).
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG),
                        ("StateMask", wintypes.ULONG)]
        k = kernel32 or ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        # Control the execution-speed bit, and set it to 0: "never throttle".
        st = _State(1, POWER_THROTTLING_EXECUTION_SPEED,
                    POWER_THROTTLING_EXECUTION_SPEED if throttle else 0)
        return bool(k.SetProcessInformation(wintypes.HANDLE(k.GetCurrentProcess()),
                                            PROCESS_POWER_THROTTLING, ctypes.byref(st),
                                            ctypes.sizeof(st)))
    except Exception:
        return False


def raise_to_normal_priority(kernel32=None, posix_setpriority=None):
    """On Windows (or with a `kernel32` a test passes): SetPriorityClass(GetCurrentProcess(), 0x20
    normal), True when it returned non-zero. Elsewhere: setpriority(PRIO_PROCESS, 0, 0),
    True when it did not raise; a PermissionError (a process may not lower its nice value)
    gives False. Never raises."""
    if kernel32 is not None or os.name == "nt":
        try:
            import ctypes
            k = kernel32 or ctypes.WinDLL("kernel32", use_last_error=True)
            try:
                from ctypes import wintypes
            except (ImportError, ValueError):
                wintypes = None
            if wintypes is not None:
                k.GetCurrentProcess.restype = wintypes.HANDLE
            h = k.GetCurrentProcess()
            if wintypes is not None:
                h = wintypes.HANDLE(h)
            # 0x00000020 = NORMAL_PRIORITY_CLASS
            return bool(k.SetPriorityClass(h, 0x00000020))
        except Exception:
            return False
    try:
        setp = posix_setpriority or os.setpriority
        setp(os.PRIO_PROCESS, 0, 0)
        return True
    except Exception:
        return False


STARTUP_AUDIT_DONE = threading.Event()


class StartupTimer:
    """`steps` keeps (name, seconds) for the tests.
    """

    def __init__(self, err=None):
        self.err = err if err is not None else sys.stderr
        self.steps = []
        self._log = None
        self.t0 = time.monotonic()

    def _emit(self, line):
        if self._log is not None:
            try:
                self._log(line)
            except Exception:
                pass
            return
        try:
            self.err.write(line + "\n")
            self.err.flush()
        except Exception:
            pass

    def record(self, name, secs):
        self.steps.append((name, secs))
        self._emit("startup: %-22s %7.2f s" % (name, secs))

    def step(self, name):
        timer = self

        class _Step:
            def __enter__(self):
                self.t = time.monotonic()
                return self

            def __exit__(self, *exc):
                timer.record(name, time.monotonic() - self.t)
                return False
        return _Step()

    def attach_log(self, log):
        """Copy the lines already written into `log`, then send each later one there too."""
        self._log = log
        for name, secs in self.steps:
            try:
                log("startup: %-22s %7.2f s" % (name, secs))
            except Exception:
                pass


def startup_audit(idx, ws, timer, out=print, between=None):
    """The reference and archive audit `_main` prints: (counts, unresolved, cov).
    """
    with timer.step("audit_xrefs"):
        counts, unresolved = audit_xrefs(idx, between=between)
    out("")
    out("cross-doc references in entry bodies: %d found, %d linked live, %d linked "
        "ARCHIVED, %d unresolved, %d in a doc the parser cannot read"
        % (sum(counts.values()), counts["ok"], counts["archived"], counts["dead"],
           counts["blind"]))
    if not counts["archived"]:
        out("[WARN] NOT ONE reference resolved as archived. Either the corpus genuinely "
            "has none, or the archived branch is dead and correct citations are being "
            "marked broken. Check before trusting the unresolved list below.")

    with timer.step("archived_coverage"):
        cov = archived_coverage(ws)
    short = [r for r in cov if r["missing_lines"]]
    out("archived entries: %d in the files, %d reachable by id"
        % (sum(r["in_file"] for r in cov), sum(r["indexed"] for r in cov)))
    if short:
        out("[FAIL] %d archived entr%s unreachable - the parser cannot see %s:"
            % (sum(len(r["missing_lines"]) for r in short),
               "y is" if sum(len(r["missing_lines"]) for r in short) == 1 else "ies are",
               "it" if sum(len(r["missing_lines"]) for r in short) == 1 else "them"))
        for r in short:
            out("       %-4s %d of %d  - heading line(s) %s"
                % (r["slug"], len(r["missing_lines"]), r["in_file"],
                   ", ".join(str(n) for n in r["missing_lines"])))
        out("       Usually an unclosed ``` fence above them: everything after it reads "
            "as code, so the headings stop being headings.")
    return counts, unresolved, cov


AUDIT_YIELD_MAX = 5.0       # seconds the background audit waits at one entry for requests to end


def _yield_to_requests(max_wait=None):
    """While the Reader is answering a request, wait (up to AUDIT_YIELD_MAX at a time), so the
    background start-up audit does not halve the speed of the first pages after a restart by
    sharing the interpreter with them. A steady stream of requests cannot stop the audit: after
    the cap it does one entry and checks again."""
    end = time.monotonic() + (AUDIT_YIELD_MAX if max_wait is None else max_wait)
    while _flight_now() > 0 and time.monotonic() < end:
        time.sleep(0.02)


def _audit_in_background(idx, ws, timer, out, done=None):
    """Run `startup_audit` on a daemon thread; `done` (an Event) is set when it ends."""
    def run():
        try:
            startup_audit(idx, ws, timer, out=out, between=_yield_to_requests)
            out("       (--once lists every unresolved one)")
        except Exception as e:                      # say so; never take the server down
            out("[FAIL] the start-up reference audit raised %s: %s" % (type(e).__name__, e))
        finally:
            if done is not None:
                done.set()
    t = threading.Thread(target=run, name="reader-startup-audit", daemon=True)
    t.start()
    return t


def _another_project(workspace):
    """True when `workspace` belongs to another project than the one holding these tools. The
    bulk-approval pages and the library runner are the tools' own project's, so such a Reader
    neither shows nor starts them."""
    try:
        import project_config
        import project_workspace
        here = project_config.project_for(workspace)
        return bool(here) and not project_workspace.same(here, project_config.project_for(__file__))
    except Exception:
        return False


def _link_service_reaches(workspace, port):
    """True when `workspace` is a project whose config names `port`: the link service sends a
    second project's entry links to that port, so the printed links do reach this Reader."""
    try:
        import project_config
        import project_workspace
        return project_workspace.reader_port(project_config.project_for(workspace)) == port
    except Exception:
        return False


def main(argv=None):
    held = {}
    try:
        return _main(argv, held)
    finally:
        srv = held.get("srv")
        if srv is not None:
            srv.shutdown()
            srv.server_close()


def _main(argv, held):
    ap = argparse.ArgumentParser(
        description="Serve a three-column reader for the OrchDocs.")
    ap.add_argument("--workspace", default=str(orchdoc.PROJECTS),
                    help="workspace root holding ORCHESTRATOR-DECISIONS-o*.md")
    ap.add_argument("--port", type=int, default=orchdoc.reader_port())
    ap.add_argument("--open", action="store_true", help="open a browser at the URL")
    ap.add_argument("--once", action="store_true",
                    help="print coverage and exit - no server")
    ap.add_argument("--no-land", action="store_true",
                    help="save to disk but do NOT commit or push anything this reader saves: "
                         "notes, note edits and deletes, instructions, Do-today items, pasted "
                         "images (their notes) and script edits")
    ap.add_argument("--land-branch", default="main",
                    help="the branch a script save is pushed to (default main). A different "
                         "branch is for exercising the landing without touching main.")
    ap.add_argument("--land-worktree", default=None,
                    help="the dedicated landing worktree (default "
                         "<workspace>/.worktrees/reader-landing)")
    ap.add_argument("--self-restart", action="store_true",
                    help="restart onto new code when a file this Reader runs changes; "
                         "always on for the default workspace, off when READER_SELF_RESTART=0")
    ap.add_argument("--warm-done", action="store_true",
                    help="warm the /done 48h cache at startup even though --workspace is not "
                         "the default workspace (the default workspace always warms)")
    ap.add_argument("--warm-scripts", action="store_true",
                    help="warm the Scripts view's provenance cache at startup even though "
                         "--workspace is not the default workspace")
    a = ap.parse_args(argv)
    timer = StartupTimer()
    timer.record("imports", timer.t0 - _IMPORT_T0)
    _boot = None
    if RESTART is not None and not a.once:
        try:
            _boot = RESTART.snapshot(Path(__file__).resolve())
        except Exception:
            _boot = None

    _uncoloured = _status_class_covers_vocabulary()
    if _uncoloured:
        sys.stderr.write(
            "\n[status-drift] %d status(es) orchdoc accepts have NO colour here: %s\n"
            "                They render grey, as though unrecognised. Add them to\n"
            "                STATUS_CLASS in render_orchdoc_reader.py.\n\n"
            % (len(_uncoloured), ", ".join(_uncoloured)))

    ws = Path(a.workspace)
    os.environ.setdefault("ORCHDOC_WORKSPACE", str(ws.resolve()))   # the settings file is found from it
    global ASSET_ROOT
    ASSET_ROOT = ws.resolve()
    srv = None
    if not a.once:
        opt_out_of_ecoqos()
        raise_to_normal_priority()
        rlog = ReaderLog(reader_log_path(ws), own_dir=True)
        if os.environ.get("READER_RESTARTED_FROM"):
            StampedLog(rlog)("restart: new process pid %d is starting; its imports took %.1f s"
                             % (os.getpid(), timer.t0 - _IMPORT_T0))
        try:
            srv = _bind(a, say=StampedLog(rlog) if os.environ.get("READER_RESTARTED_FROM") else None)
        except OSError as e:
            if os.environ.get("READER_RESTARTED_FROM"):
                StampedLog(rlog)("restart: the new process could not bind port %d and ends (%s)"
                                 % (a.port, str(e)[:160]))
            print("[FAIL] cannot bind %s:%d - %s" % (HOST, a.port, e))
            print("       something is already serving that port. Stop it, or pass --port.")
            return 2
        _accept = threading.Thread(target=srv.serve_forever, name="reader-accept", daemon=True)
        _accept.start()
        held["srv"] = srv                # main() shuts it down however _main ends
    with timer.step("build_index"):
        idx = build_index(ws)
    if not idx:
        print("[FAIL] no ORCHESTRATOR-DECISIONS-o*.md found in %s" % ws)
        return 2

    print("workspace: %s" % ws)
    print("%-6s %8s %8s %s" % ("doc", "entries", "yours", "note"))
    for d in idx:
        print("%-6s %8d %8d %s" % (d["slug"], d["parsed_count"], d["plate_count"],
                                   "PARSER CANNOT READ THIS DOC" if d["unreadable"]
                                   else ""))
    print("%-6s %8d %8d" % ("TOTAL", sum(d["parsed_count"] for d in idx),
                            sum(d["plate_count"] for d in idx)))

    if a.once:
        counts, unresolved, cov = startup_audit(idx, ws, timer)
        for row in unresolved:
            print("   %-4s %-5s -> %s:%-6s %s" % row)
        return 0

    lander = None if (a.no_land or not HAS_SCRIPTS) else SCRIPTS.Lander(
        ws, worktree=a.land_worktree, branch=a.land_branch)
    timer.attach_log(StampedLog(rlog))
    if a.no_land:
        landing = None
    elif LANDING is None:
        landing = INLINE_LANDING
    else:
        def make_landing():
            return LANDING.LandingWorker(ws, log=StampedLog(rlog),
                                         ref=orchdoc.CANONICAL_REF, watch_copies=True)
        landing = make_landing()
    if os.environ.get("READER_RESTARTED_FROM"):
        StampedLog(rlog)("restart: started onto new code, pid %d, replacing pid %s"
                         % (os.getpid(), os.environ.get("READER_RESTARTED_FROM")))
    with timer.step("Reader()"):
        reader = Reader(ws, token=GATE.mint_token(), port=a.port, lander=lander,
                        landing=landing, reqlog=rlog)
    if lander is not None:
        lander.on_approve_landed = lambda job: reader.runner.start()
    if landing not in (None, INLINE_LANDING):
        landing.start()
    if (landing is not None and ORDERS_MIRROR is not None and reader.has_orders()
            and not ORDERS_PAGE.write_blocked(reader.orders_live())):
        reader.orders_mirror = ORDERS_MIRROR.Mirror(ws, log=StampedLog(rlog),
                                                   alert=ORDERS_MIRROR.raise_alert)
        reader.orders_mirror.start()
    srv.RequestHandlerClass = make_handler(reader)
    timer.record("TOTAL to serving", time.monotonic() - _IMPORT_T0)
    _audit_log = StampedLog(rlog)

    def _audit_out(line):
        _audit_log("audit: " + line)
    STARTUP_AUDIT_DONE.clear()
    _audit_in_background(idx, ws, timer, _audit_out, done=STARTUP_AUDIT_DONE)
    url = "http://%s:%d/" % (HOST, a.port)
    print("")
    print("reader on %s   (ctrl-c to stop)" % url)
    # The links `orchdoc.py add` and `plate` print are built from `orchdoc.link_port()`, so a
    # reader started on any other port has to be told to them, or those links reach nothing.
    _link_port = orchdoc.link_port()
    if a.port != _link_port and not _link_service_reaches(ws, a.port):
        print("links: the links orchdoc.py prints point at port %d, and this reader is on port %d."
              % (_link_port, a.port))
        print("       To make them reach this reader, set \"reader_port\": %d in the workspace's"
              % a.port)
        print("       .orchdoc-config.json. ORCHDOC_READER_PORT moves only this reader's default"
              " port, not the links.")
    print("notes: ON. Anything you write is saved INTO the OrchDoc by "
          "`orchdoc.py note`, so the")
    print("       orchestrator who owns the entry sees it.")
    if landing is None:
        print("       Landing is OFF (--no-land): notes, instructions and Do-today changes stay")
        print("       on disk, uncommitted, and the page says \"%s\"." % LANDING_OFF_TEXT)
    elif landing == INLINE_LANDING:
        print("[WARN] reader_landing.py could not be imported, so each save lands before the")
        print("       page gets its answer.")
    else:
        print("       Each save returns once it is on disk; a background worker then commits")
        print("       and pushes it to %s, oldest first, and retries until it is there."
              % orchdoc.CANONICAL_REF)
        print("       Waiting saves are in %s and survive a restart." % LANDING.QUEUE_REL)
    print("       In a folder that is not a git workspace with an origin remote, a save stays")
    print("       in the file on this computer, and the page says so after the save.")
    print("instructions: ON. \"Instruct o<N>\" writes the same way a note does, marked as an")
    print("       INSTRUCTION. `orchdoc_stop_check.py` - the Stop hook that already runs at")
    print("       every turn boundary - shows it to that orchestrator and blocks their round")
    print("       until they acknowledge it. Nothing is sent, and nothing has to be running.")
    with timer.step("scripts_count"):
        _sc = reader.scripts_count()
    if HAS_SCRIPTS:
        print("scripts: %s. An agent draft is never written; a save goes to %s's rewrite of it,"
              % ("ON (%d in %s)" % (_sc, reader.scripts.rel) if _sc is not None
                 else "no corpus at %s" % reader.scripts.rel,
                 orchdoc.human_name().title()))
        print("       and a rewrite is snapshotted to .edit-history/ before it is replaced.")
        if lander is None:
            print("       Landing is OFF (--no-land): saves stay on disk, uncommitted.")
        else:
            print("       Each save is committed and pushed to %s/%s from %s"
                  % (lander.remote, lander.branch, lander.worktree))
            print("       - never from this checkout.")
    else:
        _folders = documents_folders()
        print("documents: %s" % (("ON (%s)" % ", ".join(_folders)) if _folders else
              "no folders chosen yet; name them with `orchdoc_config.py set doc_folders <folder>`"))
    print("files: /file/<path> shows a workspace text file read-only (what §1 links open).")
    print("log: one timing line per request, and each landing, printed here and kept in")
    print("       %s (at most 2 x %d MB)" % (rlog.path, READER_LOG_MAX // (1024 * 1024)))
    if DONE is not None and (a.warm_done or ws.resolve() == Path(orchdoc.PROJECTS).resolve()):
        DONE.warm(str(ws), DONE.DEFAULT_REF, DONE.parse_window("48h"))
        print("done: /done is warming its 48h window in the background.")
    if _sc is not None and (a.warm_scripts or ws.resolve() == Path(orchdoc.PROJECTS).resolve()):
        reader.scripts.warm()
        print("scripts: the Scripts view's provenance is warming in the background.")
        reader.script_text.refresh()
        print("scripts: the search text is being read in the background.")
    if a.open:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    cur = {"accept": _accept, "busy": threading.Event()}

    def _idle():
        if _flight_now() != 0:
            return False
        if landing in (None, INLINE_LANDING):
            return True
        try:
            return not landing.brief()[0]
        except Exception:
            return False

    def _drain():
        # New writes get a 503 from now on; look again after a moment for a request that was
        # already read when the flag went up.
        _DRAINING.set()
        time.sleep(0.5)
        if _idle():
            return True
        _DRAINING.clear()
        return False

    def _answers():
        try:
            urllib.request.urlopen("http://%s:%d/landing" % (HOST, a.port), timeout=3).close()
            return True
        except urllib.error.HTTPError:
            return True                       # 503 "starting" is an answer
        except Exception:
            return False

    def _restart(reason):
        nonlocal landing
        say = StampedLog(rlog)
        cur["busy"].set()
        try:
            if landing not in (None, INLINE_LANDING):
                landing.stop(timeout=60)      # waits for a landing it is running; the rest stay queued
                if landing._thread is not None and landing._thread.is_alive():
                    say("restart: waiting for the landing this process is running to finish")
                    landing._thread.join(getattr(LANDING, "JOB_TIMEOUT", 900) + 60)
                    if landing._thread.is_alive():
                        landing.stop(timeout=30, kill=True)
                    if landing._thread.is_alive():
                        say("restart: the landing worker would not stop; not restarting")
                        landing = make_landing()
                        reader.landing = landing
                        return False
            try:
                from no_window import SERVER_FLAGS as _flags
            except ImportError:
                _flags = 0x08000000 | 0x00000200 if os.name == "nt" else 0
            try:
                child_wait = float(os.environ.get("READER_RESTART_CHILD_WAIT") or 300)
            except ValueError:
                child_wait = 300.0
            env = dict(os.environ, READER_BIND_WAIT=str(int(child_wait)),
                       READER_RESTARTED_FROM=str(os.getpid()))
            kw = {"cwd": os.getcwd(), "env": env, "stdin": subprocess.DEVNULL,
                  "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
            if os.name == "nt":
                kw["creationflags"] = _flags
            else:
                kw["start_new_session"] = True
            child = subprocess.Popen([sys.executable, str(Path(__file__).resolve())]
                                     + list(sys.argv[1:] if argv is None else argv), **kw)
            say("restart: new process pid %d started (%s)" % (child.pid, reason))
            old = held["srv"]
            old.shutdown()
            old.server_close()
            say("restart: stopped accepting; ended %d open connection(s)" % old.drop_connections())
            t_spawn = time.monotonic()
            deadline = t_spawn + child_wait
            noted = False
            while time.monotonic() < deadline:
                if _answers():
                    say("restart: port %d answered again from the new process" % a.port)
                    return True
                if child.poll() is not None:
                    say("restart: the new process exited with %s before answering" % child.returncode)
                    break
                if not noted and time.monotonic() - t_spawn > 90:
                    noted = True
                    say("restart: the new process has not answered after 90 s; still waiting for "
                        "it (up to %d s)" % child_wait)
                time.sleep(0.25)
            else:
                say("restart: the new process has not answered after %d s; stopping it and "
                    "serving again from this process" % child_wait)
                try:
                    child.terminate()
                    child.wait(15)
                except Exception:
                    try:
                        child.kill()
                        child.wait(15)
                    except Exception:
                        pass
            # The new process is gone: serve again from here, with the code already loaded.
            if child is not None:
                for _ in range(20):
                    try:
                        srv2 = _bind(a, wait=0)
                        break
                    except OSError:
                        time.sleep(0.5)
                else:
                    say("restart: could not bind the port again after the new process failed")
                    return False
            srv2.RequestHandlerClass = make_handler(reader)
            held["srv"] = srv2
            cur["accept"] = threading.Thread(target=srv2.serve_forever, name="reader-accept",
                                             daemon=True)
            cur["accept"].start()
            if landing not in (None, INLINE_LANDING):
                landing = make_landing()
                reader.landing = landing
                landing.start()
            return False
        finally:
            cur["busy"].clear()

    _self_restart = (RESTART is not None and _boot is not None
                     and os.environ.get("READER_SELF_RESTART", "1") != "0"
                     and (a.self_restart or ws.resolve() == Path(orchdoc.PROJECTS).resolve()))
    if _self_restart:
        _say = StampedLog(rlog)
        _poll = float(os.environ.get("READER_RESTART_POLL") or RESTART.POLL_SECONDS)
        _settle = float(os.environ.get("READER_RESTART_SETTLE") or RESTART.SETTLE_SECONDS)
        _restarter = RESTART.Restarter(
            Path(__file__).resolve(), _boot, idle=_idle, drain=_drain,
            undrain=_DRAINING.clear, restart=_restart, log=_say, settle=_settle,
            lock_held=lambda: RESTART.deliver_lock_held(ws),
            retry_first=float(os.environ.get("READER_RESTART_RETRY")
                              or RESTART.RETRY_FIRST_SECONDS))
        RESTART.watch(_restarter, poll=_poll)
        print("restart: ON - this Reader restarts itself when one of its %d code files changes."
              % len(_boot))
        _say("restart: watcher ON, pid %d, watching %d code files" % (os.getpid(), len(_boot)))
    try:
        while cur["accept"].is_alive() or cur["busy"].is_set():
            if cur["accept"].is_alive():
                cur["accept"].join(0.5)
            else:
                time.sleep(0.25)       # a restart is waiting for the new process
    except KeyboardInterrupt:
        print("")
        print("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
