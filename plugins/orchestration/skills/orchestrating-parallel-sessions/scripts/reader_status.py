"""
<!-- subject: orchestration -->

A click runs `orchdoc.py resolve --queue-landing --json` (no model call anywhere). That is the
same edit `resolve` makes (`orchdoc.apply_resolve`), and the Reader's landing queue lands it, as
it lands a note. This module is the part the Reader and the queue share:

FOR DONE AND SUPERSEDED, THE ENTRY LEAVES THE LIVE SECTION, as `orchdoc.py archive` would move it. A terminal entry left
in §2 or §3 is E-DONEINACTIVE, which blocks the next `check`; `commit` runs `archive` on the
owner's own landing, but the Reader's landing does not, so the same move is made here, with the
generated plate and index brought up to date as `archive` does. An entry with an unfinished
sub-item stays where it is (the rule, the same hold `archive` applies).
"""
import difflib
import hashlib
import os
import re
from datetime import datetime

import orchdoc

#: What each button writes. The vocabulary is orchdoc.VALID_STATUS; terminal ones are
#: orchdoc.TERMINAL_STATUS. "defer" and "back" are not closures (see `_park`).
STATUS_FOR = {"done": "DONE", "superseded": "SUPERSEDED", "defer": "DEFERRED", "back": "OPEN"}
LABEL_FOR = {"done": "Done", "superseded": "Superseded", "defer": "Defer", "back": "Bring back"}
#: The field `_park` writes for each of its two statuses, and the words that open its value.
PARK_LINE = {"DEFERRED": ("**Deferred:**", "by the human in the OrchDoc Reader"),
             "OPEN": ("**Brought back:**", "by the human in the OrchDoc Reader")}
#: The entry kinds that get the buttons: decisions, questions, to-dos and work items.
KINDS = ("D", "Q", "T", "W")
#: Statuses of an entry that is still open. Anything else (a terminal status, or a finding's
#: CONFIRMED) gets no buttons.
OFFER_STATUS = {"OPEN", "BLOCKED", "PAUSED", "DEFERRED", "IN PROGRESS", "IN-PROGRESS",
                "INPROGRESS", "SEQUENCED"}
DEPENDS = "the human (Reader)"
WHO = "the human (Reader)"
REASON_MAX = 200


def offer(it):
    """True when the entry `it` (a Reader model entry) gets the Done and Superseded buttons."""
    if it.get("archived") or it.get("today"):
        return False
    if (it.get("kind") or "") not in KINDS:
        return False
    return (it.get("status") or "").upper() in OFFER_STATUS


def choices(it):
    """The status buttons an offered entry gets, in order: Defer, or Bring back when it is
    already deferred, after Done and Superseded."""
    third = "back" if (it.get("status") or "").upper() == STATUS_FOR["defer"] else "defer"
    return ("done", "superseded", third)


def clean_reason(reason):
    """The reason as one short plain line, or ''."""
    if not isinstance(reason, str):
        return ""
    return re.sub(r"\s+", " ", reason).strip()[:REASON_MAX]


def ruling_text(choice, reason="", now=None):
    """The line a mark writes: who marked it, the time and the reason. The time is this
    computer's local time, never UTC."""
    now = now or datetime.now()
    if choice in ("defer", "back"):
        text = "%s on %s at %s." % (PARK_LINE[STATUS_FOR[choice]][1],
                                       now.strftime("%Y-%m-%d"), now.strftime("%H:%M"))
        reason = clean_reason(reason)
        return text + (" " + reason if reason else "")
    text = "Marked %s by the human in the OrchDoc Reader at %s." % (LABEL_FOR[choice],
                                                                   now.strftime("%H:%M"))
    reason = clean_reason(reason)
    if reason:
        text += (" Superseded by %s." % reason.rstrip(".")) if choice == "superseded" \
            else (" " + reason)
    return text


def is_own_doc(doc_path):
    """True when the workspace's `.orchdoc-config.json` lists this doc's owner under
    `reader_own_docs`, so a click in the Reader writes it without `--not-mine`. The setting is
    empty by default: every click then carries the flag, which is what the ownership guard asks
    for from a tool that does not know which orchestrator is at the keyboard."""
    own = os.environ.get("ORCHDOC_READER_OWN_DOCS") or orchdoc._config_get("reader_own_docs") or ()
    if isinstance(own, str):
        own = [o.strip() for o in own.split(",")]
    return orchdoc.doc_owner_id(doc_path) in own


def writer_args(doc_path, eid, choice, reason="", now=None, own_doc=None):
    """The `orchdoc.py` arguments (after the interpreter and script) for one click."""
    if own_doc is None:
        own_doc = is_own_doc(doc_path)
    args = ["resolve", eid, "--doc", str(doc_path), "--status", STATUS_FOR[choice],
            "--ruling", ruling_text(choice, reason, now), "--depends", DEPENDS]
    if not own_doc:
        args.append("--not-mine")
    return args


DONE_PREFIX = "DONE: "
_COPY_RE = re.compile(r"\s*\(copy (\d+) of (\d+) of this sub-item\)\s*$")
_BOX_LINE_RE = orchdoc.TODO_BOX_LINE_RE


def _key(text):
    """The text compared: letters and digits only, lower case, so the page's HTML round trip
    and the note writer's sanitizing cannot make the same words differ."""
    return re.sub(r"[^0-9a-z]+", "", (text or "").lower())


def is_todo(eid):
    return bool(re.match(r"^T\d", eid or ""))


def todo_open_boxes(body):
    """[(offset, key)] for each unticked, unstruck box of an entry body, with the key of its
    whole text (its first line and the lines that continue it, as the page joins them).
    The boxes are found by `orchdoc.todo_box_spans`, the same finder `orchdoc.py tick-box` uses."""
    return [(off, _key(text)) for off, _last, text in orchdoc.todo_box_spans(body)]


def done_note_keys(body):
    """A note naming a copy ("(copy 2 of 3 of this sub-item)") is kept as (key, n).
    """
    keys = {}
    for n in orchdoc.parse_notes(body):
        if (n.get("kind") or "").upper() != "INSTRUCTION" or orchdoc._note_by_agent(n.get("who")):
            continue
        if (n.get("ack") or "").startswith("deleted by "):
            continue
        t = orchdoc.note_display(n).strip()
        if not t.startswith(DONE_PREFIX):
            continue
        t = t[len(DONE_PREFIX):]
        c = _COPY_RE.search(t)
        k = (_key(_COPY_RE.sub("", t)), int(c.group(1))) if c else (_key(t), 1)
        keys[k] = 1
    return keys


def done_note_ticks(body):
    """The offsets of the open boxes in `body` that the human has marked Done with a note."""
    keys, nth, ticks = done_note_keys(body), {}, []
    for off, k in todo_open_boxes(body):
        nth[k] = nth.get(k, 0) + 1
        if k and (k, nth[k]) in keys:
            ticks.append(off)
    return ticks


def todo_boxes_left(body):
    """How many of a to-do's open boxes the human has not yet marked Done."""
    return len(todo_open_boxes(body)) - len(done_note_ticks(body))


def _tick_done_boxes(lines, e):
    s, t = e["line"] - 1, orchdoc._entry_end(e)
    for off in done_note_ticks("\n".join(lines[s:t])):
        lines[s + off] = _BOX_LINE_RE.sub(r"\1[x]\2\3", lines[s + off], count=1)


# ------------------------------------------------------------------------------------------
# THE CHANGE ON A LIST OF LINES
# ------------------------------------------------------------------------------------------
def _entries(lines):
    return orchdoc.parse_entries(lines)[0]


def _find(lines, eid, live_only=False):
    es = [e for e in _entries(lines) if e["id"] == eid and not (live_only and e.get("archived"))]
    return es[0] if len(es) == 1 else None


def _block(lines, e):
    s, t = e["line"] - 1, orchdoc._entry_end(e)
    return s, t, lines[s:t]


def _strip_tail(blk):
    blk = list(blk)
    while blk and not blk[-1].strip():
        blk.pop()
    return blk


def _section_num(lines, e):
    """The number of the `## §N` section the entry sits in, or None."""
    for i in range(e["line"] - 2, -1, -1):
        if re.match(r"^##\s", lines[i]):
            m = orchdoc.SECTION_RE.match(lines[i])
            return m.group(1) if m else None
    return None


def _regen_derived(old_lines, new_lines):
    """The generated plate and section index, brought up to date the way `archive` does it:
    only when they matched their own regeneration before this change."""
    pspan, pwhy = orchdoc.plate_span(old_lines)
    if not pwhy and pspan:
        was = old_lines[pspan[0]:pspan[1] + 1]
        if was == orchdoc.build_plate_block(orchdoc.parse_entries(old_lines)[0], old_lines):
            nspan, nwhy = orchdoc.plate_span(new_lines)
            if not nwhy and nspan:
                new_lines[nspan[0]:nspan[1] + 1] = orchdoc.build_plate_block(
                    orchdoc.parse_entries(new_lines)[0], new_lines)
    ispan, iwhy = orchdoc.index_span(old_lines)
    if not iwhy and ispan and old_lines[ispan[0]:ispan[1] + 1] == orchdoc.render_index(old_lines):
        nspan, nwhy = orchdoc.index_span(new_lines)
        if not nwhy and nspan:
            new_lines[nspan[0]:nspan[1] + 1] = orchdoc.render_index(new_lines)


def apply_status(lines, op):
    """One Done / Superseded / Defer / Bring back change, or its undo, made on `lines` (changed in place).
    -> None, or why it could not be made.

    Do:   op = {"act": "status", "eid", "status", "ruling", "depends", "stamp", "who"}
    Undo: op = {"act": "status", "eid", "undo": {"hunks", "sum", "moved", "num", "prev"}}
    """
    eid = op.get("eid")
    old = list(lines)
    if op.get("undo"):
        why = _undo(lines, eid, op["undo"])
    else:
        why = _do(lines, eid, op)
    if why:
        lines[:] = old
        return why
    if lines != old:
        _regen_derived(old, lines)
    return None


def _do(lines, eid, op):
    status, stamp = op.get("status"), op.get("stamp")
    if (status or "").upper() in PARK_LINE:
        return _park(lines, eid, op)
    e = _find(lines, eid)
    if e is None:
        return "%s is not an entry here" % eid
    cur = orchdoc.status_of(e["body"])
    if e.get("archived") or (cur or "").upper() in orchdoc.TERMINAL_STATUS:
        # The same click landed before (a retry of a job whose answer was lost): nothing to do.
        if stamp and ("**Resolved %s:**" % stamp) in e["body"]:
            return None
        return "%s is already %s here, so it was not changed again" % (
            eid, (cur or "closed").upper())
    if eid[:1] == "Q" and (status or "").upper() == STATUS_FOR["done"]:
        orchdoc.tick_reply_boxes(lines, e["line"] - 1, orchdoc._entry_end(e))
    if is_todo(eid) and (status or "").upper() == STATUS_FOR["done"]:
        _tick_done_boxes(lines, e)
    close = op.get("close")
    if close == "finish":
        if (status or "").upper() != STATUS_FOR["done"]:
            return "only Done can tick every box as finished"
        _tick_all_at_close(lines, _find(lines, eid), op.get("at") or clock_hhmm())
    elif close == "override":
        _write_override_line(lines, _find(lines, eid), op.get("at") or clock_hhmm())
    elif close:
        return "unknown way to close over open boxes: %r" % close
    why =orchdoc.apply_resolve(lines, eid, status, op.get("ruling") or "", op.get("depends"),
                                False, op.get("who") or WHO, stamp,
                                allow_open_boxes=(close == "override"))
    if why:
        return why.replace("[REFUSE] ", "")
    ents = _entries(lines)
    e = _find(lines, eid, live_only=True)
    if e is None:
        return "%s could not be found again after the change" % eid
    if close != "override" and orchdoc.archive_holds(
            e["body"], orchdoc.follows_stopsign_convention(ents), eid) is not None:
        return None                       # stays where it is: see the module note
    # An override moves the entry to §99 with its boxes open: §99 is the one place
    # `orchdoc.py check` accepts a closed entry with an open box (E-DONEOPENBOX).
    return orchdoc._move_to_completed(lines, eid, status, "", allow_open=(close == "override"))


def _park(lines, eid, op):
    """Defer (status DEFERRED) or Bring back (status OPEN): the Status value, the heading marker
    and one line saying who and when. The entry does not move and no box is read or ticked."""
    status = (op.get("status") or "").upper()
    field = PARK_LINE[status][0]
    ruling = orchdoc.sanitize_body(op.get("ruling") or "")
    e = _find(lines, eid)
    if e is None:
        return "%s is not an entry here" % eid
    cur = (orchdoc.status_of(e["body"]) or "").upper()
    note = "%s %s" % (field, ruling)
    if cur == status and note in e["body"].split("\n"):
        return None                           # the same click landed before: nothing to do
    if e.get("archived") or cur in orchdoc.TERMINAL_STATUS:
        return "%s is already %s here, so it was not changed" % (eid, cur or "closed")
    if status == STATUS_FOR["defer"] and cur == status:
        return "%s is already DEFERRED here, so it was not changed" % eid
    if status == STATUS_FOR["back"] and cur != STATUS_FOR["defer"]:
        return "%s is not deferred here (it is %s), so it was not changed" % (eid, cur or "unset")
    s, t = e["line"] - 1, orchdoc._entry_end(e)
    at = next((i for i in range(s + 1, t) if orchdoc.STATUS_RE.search(lines[i])), None)
    if at is None:
        return "%s has no Status line" % eid
    m = orchdoc.STATUS_RE.search(lines[at])
    lines[at] = lines[at][:m.start(1)] + status + lines[at][m.end(1):]
    marks = "|".join(re.escape(v) for v in set(orchdoc.STATUS_MARKER.values()))
    bare = re.sub(r"^(#+)\s*(?:%s)?\s*" % marks, r"\1 ", lines[s]).rstrip()
    hashes, _, rest = bare.partition(" ")
    lines[s] = "%s %s %s" % (hashes, orchdoc.STATUS_MARKER[status], rest.strip())
    # One such line per entry: an earlier one this button wrote is replaced where it stands.
    old = [i for i in range(s + 1, t)
           if any(lines[i].startswith("%s %s" % pair) for pair in PARK_LINE.values())]
    if old:
        lines[old[0]] = note
        for i in reversed(old[1:]):
            del lines[i]
        return None
    end = at + 1                              # after the field lines that follow Status
    while end < t and lines[end].strip() and not lines[end].lstrip().startswith(("-", "#", "`")):
        end += 1
    # A blank line after it too, when text follows at once: a box or paragraph would run into it.
    lines[end:end] = ["", note] + ([""] if end < t and lines[end].strip() else [])
    return None


FINISH_TAG = " (ticked by the human at close, %s)"
OVERRIDE_FIELD = "**Override:**"
BOX_QUOTE_MAX = 300


def box_quote(text):
    """A box's text on one line, cut at BOX_QUOTE_MAX characters with "..." when it is longer."""
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= BOX_QUOTE_MAX else t[:BOX_QUOTE_MAX - 3].rstrip() + "..."


def clock_hhmm(now=None):
    """`13:33`: this computer's local clock; never UTC."""
    return (now or datetime.now()).strftime("%H:%M")


def _entry_box_spans(lines, e):
    s, t = e["line"] - 1, orchdoc._entry_end(e)
    return s, orchdoc.todo_box_spans("\n".join(lines[s:t]))


def blocking_boxes(lines, eid, status):
    """The text of each box that would refuse the human's Done / Superseded on `eid`, after the
    ticks `_do` makes first (a question's reply box, a to-do's legacy DONE notes). [] when the
    entry is not live here or nothing would block it. `lines` is not changed."""
    if (status or "").upper() not in orchdoc.TERMINAL_STATUS:
        return []                             # Defer and Bring back are never refused for boxes
    work = list(lines)
    e = _find(work, eid, live_only=True)
    if e is None or (orchdoc.status_of(e["body"]) or "").upper() in orchdoc.TERMINAL_STATUS:
        return []
    up = (status or "").upper()
    if eid[:1] == "Q" and up == STATUS_FOR["done"]:
        orchdoc.tick_reply_boxes(work, e["line"] - 1, orchdoc._entry_end(e))
    if is_todo(eid) and up == STATUS_FOR["done"]:
        _tick_done_boxes(work, e)
    e = _find(work, eid, live_only=True)
    s, t = e["line"] - 1, orchdoc._entry_end(e)
    if not orchdoc.open_boxes("\n".join(work[s:t])):
        return []
    return [box_quote(text) for _a, _b, text in orchdoc.todo_box_spans("\n".join(work[s:t]))]


def _tick_all_at_close(lines, e, at):
    s, spans = _entry_box_spans(lines, e)
    for first, last, _text in spans:
        lines[s + first] = _BOX_LINE_RE.sub(r"\1[x]\2\3", lines[s + first], count=1)
        lines[s + last] = lines[s + last].rstrip() + FINISH_TAG % at


def _write_override_line(lines, e, at):
    s, spans = _entry_box_spans(lines, e)
    texts = ['"%s"' % box_quote(t) for _a, _b, t in spans]
    what = ("with open box: %s" % texts[0]) if len(texts) == 1 else \
        ("with open boxes: %s" % "; ".join(texts)) if texts else "with no open box"
    t = orchdoc._entry_end(e)
    at_line = t
    while at_line > s + 1 and not lines[at_line - 1].strip():
        at_line -= 1
    lines[at_line:at_line] = ["", "%s closed at %s %s." % (OVERRIDE_FIELD, at, what)]


def _drop_empty_section(lines, name):
    span = orchdoc._section_span(lines, name=name)
    if span is None or any(x.strip() for x in lines[span[0] + 1:span[1]]):
        return
    del lines[span[0]:span[1]]
    while lines and not lines[-1].strip():
        lines.pop()
    if span[0] < len(lines):
        lines.insert(span[0], "")


NEAR_CHARS = 80


def _checksum(blk):
    return hashlib.sha256("\n".join(blk).encode("utf-8", "replace")).hexdigest()


def _runs(blk, new):
    return [i for i in range(len(blk) - len(new) + 1) if blk[i:i + len(new)] == new]


def _near(rows, skip):
    """The first line of `rows` with text, cut short, passing over any line in `skip` (the changed
    lines themselves cannot tell two copies apart), or ''."""
    return next((x.strip()[:NEAR_CHARS] for x in rows if x.strip() and x not in skip), "")


def _seen(blk, new):
    """How often each line of `new` that has text stands in `blk`. Per line, not per run: a box
    directly under the new Resolved line is one change with it, and that run stays the only one
    when the box is removed and the next box moves up into its place."""
    return [blk.count(x) for x in new if x.strip()]


def _hunk_at(blk, h, unedited):
    """Where hunk `h`'s new lines stand in `blk`, or None when they are gone or cannot be told
    from an identical run."""
    new, at = list(h["new"]), h.get("at")
    hits = _runs(blk, new) if new else []
    if not hits:
        return None
    if unedited and at in hits:
        return at                             # the entry is exactly as the click left it
    if not any(x.strip() for x in new):
        return min(hits, key=lambda i: abs(i - (at or 0)))   # blank lines: only spacing
    if "seen" not in h:
        return hits[0] if len(hits) == 1 else None
    if len(hits) != h["count"] or _seen(blk, new) != h["seen"]:
        return None
    above, below = h.get("before"), h.get("after")
    if len(hits) == 1 and not (above and below):
        return hits[0]                        # the heading, or the end of the entry
    score = {i: int(bool(above) and _near(blk[:i][::-1], new) == above)
             + int(bool(below) and _near(blk[i + len(new):], new) == below) for i in hits}
    mine = hits[h["nth"]]
    return mine if score[mine] and score[mine] == max(score.values()) else None


def _undo(lines, eid, u):
    e = _find(lines, eid)
    if e is None:
        return "%s is not an entry here" % eid
    s, t, blk = _block(lines, e)
    tail = len(blk) - len(_strip_tail(blk))
    blk = _strip_tail(blk)
    unedited = u.get("sum") == _checksum(blk)
    for h in u.get("hunks") or ():            # top to bottom, so the lines above are already back
        new, oldl = list(h["new"]), list(h["old"])
        at = _hunk_at(blk, h, unedited)
        if at is None:
            return ("%s was edited after it was marked, so the mark cannot be taken back "
                    "automatically" % eid)
        blk[at:at + len(new)] = oldl
    if u.get("moved"):
        del lines[s:t]
        if s >= len(lines):               # it was the last thing in the file: no blank left behind
            while lines and not lines[-1].strip():
                lines.pop()
        span =orchdoc._section_span(lines, num=u.get("num"))
        if span is None:
            return "the section %s that %s came from is not in this document" % (u.get("num"), eid)
        orchdoc._insert_in_section(lines, span, eid, blk)
        if u.get("created"):
            _drop_empty_section(lines, u["created"])
    else:
        lines[s:t] = blk + [""] * tail
    back = _find(lines, eid, live_only=True)
    if back is None or (orchdoc.status_of(back["body"]) or "").upper() != (u.get("prev") or ""):
        return "%s did not return to %s" % (eid, u.get("prev"))
    return None


def make_undo(pre_lines, post_lines, eid):
    """What `apply_status` needs to take a change back, from the text before and after it.
    -> a JSON-able dict, or None when this change cannot be taken back cleanly."""
    e0, e1 = _find(pre_lines, eid, live_only=True), _find(post_lines, eid)
    if e0 is None or e1 is None:
        return None
    a = _strip_tail(_block(pre_lines, e0)[2])
    b = _strip_tail(_block(post_lines, e1)[2])
    hunks = []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        if j1 == j2:
            return None                   # a pure deletion has no place to be put back
        new = b[j1:j2]
        runs = _runs(a[:i1] + b[j1:], new)    # the entry as Undo sees it when it comes to this change
        hunks.append({"old": a[i1:i2], "new": new, "at": i1, "seen": _seen(a[:i1] + b[j1:], new),
                      "count": len(runs), "nth": runs.index(i1),
                      "before": _near(a[:i1][::-1], new), "after": _near(b[j2:], new)})
    undo = {"hunks": hunks, "sum": _checksum(b), "moved": bool(e1.get("archived")),
            "num": _section_num(pre_lines, e0),
            "prev": (orchdoc.status_of(e0["body"]) or "").upper()}
    name = orchdoc.WITHDRAWN_INTO
    if (undo["moved"] and orchdoc._section_span(pre_lines, name=name) is None
            and orchdoc._section_span(post_lines, name=name) is not None):
        undo["created"] = name
    return undo
