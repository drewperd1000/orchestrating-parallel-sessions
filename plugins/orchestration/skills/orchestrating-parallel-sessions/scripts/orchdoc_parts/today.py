# orchdoc part "today": lines moved unchanged from orchdoc.py, run there by _include("today"); not importable alone.
INSTRUCT_TITLE_LEN = 90
INSTRUCT_PROSE = ("_%s left this instruction for the whole doc, not for one entry. Act on it: "
                  "create the §2 items or the §3 work it calls for, link them here, then resolve "
                  "this entry._")


INSTRUCT_MARK_RE = re.compile(r"left this instruction for the whole doc")
WITHDRAWN_STATUS = "ARCHIVED"
WITHDRAWN_INTO = "RESOLVED - kept for the record"
WITHDRAWN_LABEL = "Deleted with no action"


# The heading text `cmd_instruct` writes after the id and its separator.
INSTRUCT_TITLE_RE = re.compile(r"^(?P<who>.{1,200}?)'s instruction: ")


def _instruct_prose_at(lines, e):
    """Index in `lines` of the "Act on it" line `cmd_instruct` wrote on entry `e`, or None
    when `e` is not an instruction item.
    """
    if e.get("archived") or not re.match(r"^W\d+$", e["id"]):
        return None
    head = strip_decoration(e["title"])
    # The same separators `_move_to_completed` reads after an id.
    m = re.match(r"^%s\**\s*[-–—.:]\**\s*" % re.escape(e["id"]), head)
    t = INSTRUCT_TITLE_RE.match(head[m.end():]) if m else None
    if not t:
        return None
    want = INSTRUCT_PROSE % sanitize_field(t.group("who"), 40)
    infence = False
    for k in range(e["line"], min(_entry_end(e), len(lines))):
        if is_fence_line(lines[k]):
            infence = not infence
        elif not infence and lines[k].strip() == want:
            return k
    return None


def instruction_item(lines, eid, entries=None, notes=None):
    """The live instruction item `eid` (one `cmd_instruct` made) and the INSTRUCTION notes on it.

    -> (entry, [its INSTRUCTION notes, in file order], index of its "Act on it" line), or a
    sentence saying why `eid` is not one. `entries` and `notes` are the parses of `lines`,
    for a caller that already has them.
    """
    entries = parse_entries(lines)[0] if entries is None else entries
    live = [e for e in entries if e["id"] == eid and not e.get("archived")]
    if not live:
        if any(e["id"] == eid for e in entries):
            return "%s is already in §99" % eid
        return "no entry with id %s" % eid
    if len(live) > 1:
        return ("%s is the id of %d live entries, and the orchestrator has to give one of them "
                "a new id before it can be deleted" % (eid, len(live)))
    e = live[0]
    at = _instruct_prose_at(lines, e)
    if at is None:
        return "%s is not an instruction item" % eid
    lo, hi = e["line"], e["line"] + len(e["body"].splitlines())
    notes = parse_notes("\n".join(lines)) if notes is None else notes
    return e, [n for n in notes
               if n["kind"] == "INSTRUCTION" and lo <= n["line"] < hi
               and _note_entry_id(n, entries) == eid], at


def instruction_items(lines, entries=None):
    """{eid: [its INSTRUCTION notes]} for every live instruction item in `lines`.
    """
    entries = parse_entries(lines)[0] if entries is None else entries
    notes, out = None, {}
    for e in entries:
        if _instruct_prose_at(lines, e) is None:
            continue
        if notes is None:
            notes = parse_notes("\n".join(lines))
        item = instruction_item(lines, e["id"], entries, notes)
        if isinstance(item, tuple):
            out[e["id"]] = item[1]
    return out


def _retire_instruction_item(lines, eid, who):
    """Move instruction item `eid` to its §99 section as "Deleted with no action".
    """
    item = instruction_item(lines, eid)
    if not isinstance(item, tuple):
        return item
    lines[item[2]] = ("_%s deleted this instruction, so nothing is owed on it._"
                      % sanitize_field(who, 40))
    return _move_to_completed(lines, eid, WITHDRAWN_STATUS, WITHDRAWN_LABEL)


def _seen_by(instructions):
    return ["%s (%s)" % (n["nid"], n["ack"]) for n in instructions
            if n.get("ack") and not n["ack"].startswith("deleted by ")]


def withdraw_doc_instruction(lines, nid, who, when, seen=None):
    """the human deleted the instruction on an `instruct` W item. Changes `lines` only when it succeeds.

    -> (eid, deletion_note_id) when done, None when `nid` is not the instruction on such an
    item (the caller then deletes it as an ordinary note), or a string saying why it failed.
    """
    notes = [n for n in parse_notes("\n".join(lines)) if n["nid"] == nid]
    if len(notes) != 1 or notes[0]["kind"] != "INSTRUCTION":
        return None
    eid = _note_entry_id(notes[0], parse_entries(lines)[0])
    item = instruction_item(lines, eid) if eid else None
    if not isinstance(item, tuple) or nid not in [x["nid"] for x in item[1]]:
        return None
    work = list(lines)
    for n in item[1]:
        work[n["line"] - 1] = render_note(n["nid"], n["who"], n["when"], n["text"],
                                          "INSTRUCTION", ack=("deleted by %s" % who, when),
                                          stored=True, enc=n.get("enc"))
    gone = next_note_id(work, eid)
    said = ("%s deleted this instruction on %s. The original is kept above for the record."
            % (who, when)) if len(item[1]) == 1 else \
        ("%s deleted these %d instructions on %s. The originals are kept above for the record."
         % (who, len(item[1]), when))
    seen = _seen_by(item[1]) if seen is None else seen
    if seen:
        said += " Before that it was seen by: %s." % "; ".join(seen)
    work.insert(item[1][-1]["line"], render_note(gone, who, when, said))
    why = _retire_instruction_item(work, eid, who)
    if why:
        return why
    lines[:] = work
    return eid, gone


def withdraw_instruction_item(lines, eid, who, line):
    """the human deleted instruction item `eid`, which holds no INSTRUCTION note any more.

    -> None when done, or a sentence saying why not; `lines` changes only when it succeeds.
    `line` is the NOTE saying so, rendered by the caller so the lander can put the SAME line
    on the canonical ref.
    """
    item = instruction_item(lines, eid)
    if not isinstance(item, tuple):
        return item
    if item[1]:
        return ("%s still holds instruction %s, so deleting that instruction is what deletes "
                "the item" % (eid, item[1][0]["nid"]))
    work = list(lines)
    why = _place_note_line(work, eid, line) or _retire_instruction_item(work, eid, who)
    if why:
        return why
    lines[:] = work
    return None


TODAY_KEEP_DONE = 30
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_REPEATS_RE = re.compile(r"\*\*Repeats:\*\*\s*([^*\n]*?)\s*(?=\s-\s\*\*|$)", re.M)
_DONE_ON_RE = re.compile(r"\*\*Done on:\*\*\s*([^*\n]*?)\s*(?=\s-\s\*\*|$)", re.M)
_DUE_RE = re.compile(r"\*\*Due:\*\*\s*(\d{4}-\d{2}-\d{2})")
_OPENED_RE = re.compile(r"\*\*Opened:\*\*\s*(\d{4}-\d{2}-\d{2})")


def parse_repeat(text):
    """`daily` -> {"kind": "days", "n": 1} ... or None when the text is not a schedule.
    "no" (or empty) is a one-off: {"kind": "once"}."""
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    if t in ("", "no", "none", "once", "one-off", "today"):
        return {"kind": "once"}
    if t == "daily":
        return {"kind": "days", "n": 1}
    m = re.fullmatch(r"every (\d{1,3}) days?", t)
    if m and int(m.group(1)) >= 1:
        return {"kind": "days", "n": int(m.group(1))}
    if t == "weekly":
        return {"kind": "days", "n": 7}
    m = re.fullmatch(r"weekly on (\w+)", t)
    if m:
        w = [d for d in WEEKDAYS if d.startswith(m.group(1)[:3])]
        if len(w) == 1:
            return {"kind": "weekday", "n": WEEKDAYS.index(w[0])}
    m = re.fullmatch(r"monthly on (?:the )?(\d{1,2})(?:st|nd|rd|th)?", t)
    if m and 1 <= int(m.group(1)) <= 31:
        return {"kind": "monthday", "n": int(m.group(1))}
    return None


def repeat_label(rule):
    """The canonical spelling written to the file, so every doc says it the same way."""
    k, n = rule["kind"], rule.get("n")
    if k == "once":
        return "no"
    if k == "days":
        return "daily" if n == 1 else "weekly" if n == 7 else "every %d days" % n
    if k == "weekday":
        return "weekly on %s" % WEEKDAYS[n].title()
    return "monthly on %d" % n


def _date(s):
    try:
        return _dt.date.fromisoformat((s or "").strip()[:10])
    except ValueError:
        return None


def next_occurrence(rule, last, start):
    """The first date the item falls due after `last` (or from `start` when never done)."""
    k, n = rule["kind"], rule.get("n")
    if k == "days":
        return start if last is None else last + _dt.timedelta(days=n)
    d = start if last is None else last + _dt.timedelta(days=1)
    for _ in range(400):
        if k == "weekday" and d.weekday() == n:
            return d
        if k == "monthday":
            nxt = (d.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
            if d.day == min(n, (nxt - _dt.timedelta(days=1)).day):
                return d
        d += _dt.timedelta(days=1)
    return d


def today_state(body, today=None):
    """For an N entry: {rule, label, done_on, last_done, next_due, due, overdue, done_today}.
    None when the body has no **Repeats:** field (not a §2.0 item)."""
    m = _REPEATS_RE.search(body or "")
    if not m:
        return None
    today = today or _dt.date.today()
    rule = parse_repeat(m.group(1)) or {"kind": "once"}
    dm = _DONE_ON_RE.search(body)
    done = sorted(d for d in (_date(x) for x in re.split(r"[,\s]+", dm.group(1) if dm else ""))
                  if d)
    om, um = _OPENED_RE.search(body), _DUE_RE.search(body)
    start = _date(um.group(1)) if um else (_date(om.group(1)) if om else today)
    last = done[-1] if done else None
    if rule["kind"] == "once":
        nxt = None if done else start
    else:
        nxt = next_occurrence(rule, last, start)
    return {"rule": rule, "label": repeat_label(rule), "done_on": [d.isoformat() for d in done],
            "last_done": last.isoformat() if last else "",
            "next_due": nxt.isoformat() if nxt else "",
            "due": bool(nxt and nxt <= today), "overdue": bool(nxt and nxt < today),
            "done_today": today in done}


def today_on_plate(e, today=None):
    """False only for a §2.0 item that is not due today - everything else is unaffected."""
    if not e.get("id", "").startswith("N"):
        return True
    st = today_state(e.get("body"), today)
    return st is None or st["due"]


def ensure_today_section(lines):
    """Insert `## §2.0 Do today` above §2.1 (else above §3, else at the end) if it is absent."""
    if section_span(lines, "2.0"):
        return
    block = ["## §2.0 Do today", "",
             "_what %s does today, and the routines that repeat_" % human_name().title(), ""]
    for want in ("2.1", "2.2", "2.3", "3"):
        for i, l in enumerate(lines):
            m = SECTION_RE.match(l)
            if m and m.group(1) == want and l.startswith("## "):
                lines[i:i] = block
                return
    lines += [""] + block


def _move_to_completed(lines, eid, status, label, dest=None, allow_open=False):
    """Cut entry `eid`, give it the archived heading (led by `label`), and put it in its §99
    section - what `archive` does to one entry, and what `_retire_instruction_item` does."""
    e = [x for x in parse_entries(lines)[0] if x["id"] == eid and not x.get("archived")]
    if len(e) != 1:
        return "entry %s is not a live entry here" % eid
    start, end = e[0]["line"] - 1, _entry_end(e[0])
    if status != WITHDRAWN_STATUS and not allow_open:
        _boxes = open_boxes("\n".join(lines[start:end]))
        if _boxes:
            return open_box_refusal(eid, status, _boxes, e[0]["line"]).replace("[REFUSE] ", "")
    blk = lines[start:end]
    for k, ln in enumerate(blk):
        if STATUS_RE.search(ln) and "**Status:**" in ln:
            blk[k] = re.sub(r"(\*\*Status:\*\*\s*)[A-Z][A-Z ]*?(?=\s+-\s|\s*$)",
                            r"\g<1>" + status, ln, count=1)
            break
    head = re.sub(r"^(#+)\s*\S*\s*\*{0,2}%s\*{0,2}\s*[-–—.:]\*{0,2}\s*" % re.escape(eid),
                  r"\1 ", blk[0])
    _m = re.match(r"^(#+)\s*(.*)$", head.rstrip())
    blk[0] = "%s %s%s%s" % (_m.group(1), (label + " - ") if label else "", _m.group(2),
                            archived_heading_suffix(eid, status))
    while len(blk) > 1 and not blk[-1].strip():
        blk.pop()
    del lines[start:end]
    _label, span = (None, dest(lines)) if dest else _destination(
        lines, eid, WITHDRAWN_INTO, create=True)
    if span is None:
        lines += ["", "## %s" % WITHDRAWN_INTO, ""]
        span = _section_span(lines, name=WITHDRAWN_INTO)
    _insert_in_section(lines, span, eid, blk)
    return None


def _set_field(line, name, value):
    """Set `**name:** value` on a Status line, appending the field when it is absent."""
    pat = re.compile(r"(\*\*%s:\*\*\s*)[^*\n]*?(\s*(?=\s-\s\*\*|$))" % re.escape(name))
    if pat.search(line):
        return pat.sub(lambda m: m.group(1) + value, line, count=1)
    return line.rstrip() + " - **%s:** %s" % (name, value)


TODO_BOX_LINE_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)\[ \](\s+)(\S.*)$")
_TODO_TICKED_RE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)\[[xX]\](\s+)(\S.*)$")
# A line that ends a box's text: another list item, a heading, a quote, a table, a fence, a rule.
TODO_BOX_STOP_RE = re.compile(r"^\s*(?:[-*+]\s|\d+[.)]\s|#|>|\||```|~~~|-{3,}\s*$|\*{3,}\s*$)")
TODO_ID_RE = re.compile(r"^T\d")
BOX_TICK_WHO = "the human"


def box_text_key(text):
    """Letters and digits only, lower case: the loose comparison of a box's text."""
    return re.sub(r"[^0-9a-z]+", "", (text or "").lower())


def todo_box_spans(body, ticked=False):
    """[(first offset, last offset, text)] for each open box of an entry body (`ticked`: each
    ticked box instead), outside a fence. Its text is its first line joined with the lines
    that continue it, as the Reader's page joins them."""
    pb = prose_only(body).splitlines()
    rx = _TODO_TICKED_RE if ticked else TODO_BOX_LINE_RE
    out = []
    for off, raw in enumerate(pb):
        m = rx.match(raw)
        if not m:
            continue
        if not ticked and not re.sub(r"~~.*?~~", "", m.group(3)).strip():
            continue
        parts, last = [m.group(3).strip()], off
        for k in range(off + 1, len(pb)):
            nxt = pb[k]
            if not nxt.strip() or TODO_BOX_STOP_RE.match(nxt):
                break
            parts.append(nxt.strip())
            last = k
        out.append((off, last, " ".join(parts)))
    return out


def _box_matches(spans, box):
    """The spans whose text is `box`: the same words with the spaces collapsed, else (when none
    is) the same letters and digits."""
    want = re.sub(r"\s+", " ", box or "").strip()
    exact = [s for s in spans if re.sub(r"\s+", " ", s[2]).strip() == want]
    if exact:
        return exact
    k = box_text_key(want)
    return [s for s in spans if k and box_text_key(s[2]) == k]


BOX_TICK_ZONE_DEFAULT = ""


def _box_tick_zone(now):
    z = os.environ.get("ORCHDOC_TZ_LABEL", "").strip() or BOX_TICK_ZONE_DEFAULT
    if z:
        return z
    off = now.astimezone().strftime("%z") or "+0000"
    return "UTC%s:%s" % (off[:3], off[3:5])


def box_tick_stamp(now=None):
    from datetime import datetime
    now = now or datetime.now()
    return " Done by %s at %s %s on %s." % (BOX_TICK_WHO, now.strftime("%H:%M"),
                                            _box_tick_zone(now), now.strftime("%Y-%m-%d"))


#: The words `box_tick_stamp` adds, whatever the name, time and zone.
_BOX_TICK_STAMP_RE = re.compile(r"\s*Done by [^.\n]{1,40} at \d\d:\d\d \S+ on \d{4}-\d\d-\d\d\.\s*$")


def box_already_ticked(lines, op):
    """True when the to-do `op["eid"]` (live or archived) has the box `op["box"]` ticked, by
    anyone and with any stamp or none, and has no open box with that text.
    """
    eid, box = op.get("eid") or "", op.get("box") or ""
    found = False
    for e in (x for x in parse_entries(lines)[0] if x["id"] == eid):
        body = "\n".join(lines[e["line"] - 1:_entry_end(e)])
        if _box_matches(todo_box_spans(body), box):
            return False
        ticked = [(a, b, _BOX_TICK_STAMP_RE.sub("", t)) for a, b, t in todo_box_spans(body, True)]
        found = found or bool(_box_matches(ticked, box))
    return found


def apply_box_tick(lines, op):
    """Tick the one open box `op["box"]` names in the to-do `op["eid"]`, and append
    `op["stamp"]` to the box's last line. `lines` is changed in place. -> None, or why not.

    Refused when the entry is not a live T entry, or when no open box, or more than one, has
    that text. A box already ticked with this same stamp is the same click landed before (a
    retry, or the lander on a ref that has it): nothing to do."""
    eid, box, stamp = op.get("eid") or "", op.get("box") or "", op.get("stamp") or ""
    if not TODO_ID_RE.match(eid):
        return ("%s is not a to-do (T) entry, so it has no boxes to mark Done. tick-box is the "
                "Reader's Done button for T entries and stamps the human's name; to tick a box of "
                "any other entry, edit its line in the doc from `- [ ]` to `- [x]` (say who "
                "did it in the box), then run `orchdoc.py resolve` if every box is ticked"
                % eid)
    all_e = [e for e in parse_entries(lines)[0] if e["id"] == eid]
    es = [e for e in all_e if not e.get("archived")]
    if len(es) != 1:
        st = stamp.strip()
        for a in (x for x in all_e if x.get("archived")) if not es else ():
            a_body = "\n".join(lines[a["line"] - 1:_entry_end(a)])
            ticked = [(p, q, t.replace(st, "").strip())
                      for p, q, t in todo_box_spans(a_body, True) if st and st in t]
            if _box_matches(ticked, box):
                return None
        return "%s is not a live entry here" % eid
    e = es[0]
    s = e["line"] - 1
    body = "\n".join(lines[s:_entry_end(e)])
    hits = _box_matches(todo_box_spans(body), box)
    if not hits:
        st = stamp.strip()
        ticked = [(a, b, t.replace(st, "").strip()) for a, b, t in todo_box_spans(body, True)
                  if st and st in t]
        if _box_matches(ticked, box):
            return None
        return "no open box of %s reads %r - reload the page" % (eid, box[:120])
    if len(hits) > 1:
        return ("%d open boxes of %s read %r, so which one is meant is not clear; tick it in "
                "the file, or ask the session to" % (len(hits), eid, box[:120]))
    first, last, _t = hits[0]
    lines[s + first] = TODO_BOX_LINE_RE.sub(r"\1[x]\2\3", lines[s + first], count=1)
    if stamp:
        lines[s + last] = lines[s + last].rstrip() + stamp
    return None


def _tick_box_for_reader(args, doc):
    """`orchdoc.py tick-box`: one box of a to-do ticked, as a Reader change. The same machinery
    as the Done button (`_resolve_for_reader`): the doc's lock, the resend record (`--client-id`),
    the landing queue (`--queue-landing`) or `land_note`, or nothing (`--no-land`)."""
    eid, box = args.id, args.box or ""
    if not box.strip() or len(box) > NOTE_TEXT_LIMIT:
        _note_fail(args, "the box's text is 1 to %d characters" % NOTE_TEXT_LIMIT)
        return 2
    _what = {"cmd": "tick-box", "id": eid, "box": box}
    with _lock(doc):
        _seen, _bad = _sent_check(args, doc, _what)
        if _bad:
            _note_fail(args, _bad)
            return 2
        if _seen is not None:
            return _sent_reply(args, _seen)
        _orig = doc.read_bytes().decode("utf-8")
        raw = _orig.replace("\r\n", "\n").replace("\r", "\n")
        lines = raw.splitlines()
        pre = list(lines)
        op = {"act": "tick", "eid": eid, "box": box, "stamp": box_tick_stamp()}
        message = "Reader: a box of %s marked Done on %s (the human)" % (eid, doc.name)
        why = apply_box_tick(lines, op)
        if why:
            _note_fail(args, why)
            return 1
        if lines == pre:
            _note_fail(args, "%s: nothing to change" % eid)
            return 1
        _new = "\n".join(lines) + "\n"
        _new_set = set(_new.split("\n"))
        _removed = [l for l in pre if l.strip() and l not in _new_set]
        _job = _queue_job(args, doc, message, _removed,
                          {"op": "today", "nid": None, "today": op}, _new, pre=raw)
        try:
            write_for_reader(doc, _new)
        except BaseException:
            _drop_job(_job, doc)
            raise
        _sent = _sent_record(args, doc, _what, {
            "ok": True, "action": "tick", "id": eid, "doc": doc.name,
            "queued": _job.stem if _job is not None else None})
        # Verified in the lock the write was made in: the box reads ticked with its stamp.
        back = doc.read_text(encoding="utf-8").split("\n")
        if apply_box_tick(list(back), op) is not None or \
                op["stamp"].strip() not in "\n".join(back):
            _drop_job(_job, doc)
            _sent_drop(_sent)
            _note_fail(args, ("%s: the tick is NOT in %s after the write" % (eid, doc.name))
                       + _undo_failed_write(doc, _orig, _new))
            return 1
    landed, detail = False, "not attempted"
    if _job is not None:
        landed, detail = None, QUEUED_DETAIL % CANONICAL_REF
    elif not getattr(args, "no_land", False):
        _lop = {"op": "today", "nid": None, "today": op}
        try:
            landed, detail = land_note(doc, message, removed=_removed, op=_lop,
                                       chain=lambda: (_text_blob(_new), _text_blob(raw)),
                                       **_inline_land_kwargs(doc, _new))
        except Exception as _ex:
            landed, detail = False, "the lander raised %s" % type(_ex).__name__
    _reply = {"ok": True, "action": "tick", "id": eid, "doc": doc.name, "box": box,
              "stamp": op["stamp"].strip(), "landed": landed, "land_detail": detail,
              "queued": _job.stem if _job is not None else None}
    _sent_update(_sent, _reply)
    if getattr(args, "json", False):
        print(json.dumps(_reply))
    else:
        print("[TICKED] a box of %s in %s:%s%s" % (eid, doc.name, op["stamp"],
                                                   "" if landed else " (%s)" % detail))
    return 0


TICK_BOX_HAND_EDIT = (
    "To tick a box yourself, edit its line in the doc from `- [ ]` to `- [x]` (say who did it "
    "in the box), then run `orchdoc.py resolve` if every box is ticked.")


RESOLVE_HAND_EDIT = (
    "From a session or a lane, edit each open box line in the doc by hand from `- [ ]` to "
    "`- [x]` (say who did it in the box), then run plain `orchdoc.py resolve <ID> --status "
    "<STATUS> --ruling '...'` without --json, --close-boxes or --undo-json.")


def not_reader_caller():
    marked = [v for v in ORCH_ENV_VARS if (os.environ.get(v) or "").strip() not in ("", "0")]
    return not (os.environ.get(READER_WRITE_ENV) == "1" and not marked)


def resolve_reader_mode_refusal(args):
    """Plain `resolve --ruling` is untouched.
    """
    used = [f for f, on in (("--json", getattr(args, "json", False)),
                            ("--close-boxes", getattr(args, "close_boxes", None)),
                            ("--undo-json", getattr(args, "undo_json", None))) if on]
    if not used or not not_reader_caller():
        return None
    return ("resolve %s is the OrchDoc Reader's Done, Override and Undo buttons and signs "
            "the human's name on the entry, so it runs only when the human "
            "presses a button in the Reader, never from a session or a lane. Nothing "
            "was written. %s" % (" ".join(used), RESOLVE_HAND_EDIT))


def tick_box_caller_refusal(eid):
    if not not_reader_caller():
        return None
    lead = ("" if TODO_ID_RE.match(eid or "") else
            "%s is not a to-do (T) entry, and in any case: " % eid)
    return ("%stick-box is the OrchDoc Reader's Done button for to-do (T) entries and stamps "
            "the human's name, so it runs only when the human presses Done in the Reader, never from a "
            "session or a lane. %s" % (lead, TICK_BOX_HAND_EDIT))


def cmd_tick_box(args):
    _why = tick_box_caller_refusal(args.id)
    if _why:
        _note_fail(args, _why)
        return 1
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        _note_fail(args, "no such doc: %s" % doc)
        return 2
    if refuse_if_not_mine(doc, "tick-box", getattr(args, "not_mine", False)):
        return 1
    return _tick_box_for_reader(args, doc)


def today_change_words(op):
    act, eid = op.get("act") or "?", op.get("eid") or "?"
    if act == "tick":
        return "tick the box %r of %s%s" % ((op.get("box") or "")[:160], eid,
                                            (" (stamp:%s)" % op["stamp"]) if op.get("stamp")
                                            else "")
    if act == "status":
        if op.get("undo"):
            return "undo the status change of %s" % eid
        return "mark %s %s (stamp %s)" % (eid, op.get("status") or "?", op.get("stamp") or "none")
    if act == "priority":
        return "set the priority of %s to %s" % (eid, op.get("choice") or "?")
    if act in ("done", "undo"):
        return "%s %s for %s" % ("tick off" if act == "done" else "untick", eid,
                                 op.get("date") or "?")
    if act == "stop":
        return "stop %s" % eid
    if act == "add":
        return "add %s" % eid
    return "%s on %s" % (act, eid)


def apply_today(lines, op):
    """One §2.0 change on `lines` (changed in place). -> None, or why it could not be made.

    Pure over the text, so the lander can make the SAME change on the canonical ref when this
    copy is behind it (see `_note_onto_canonical`)."""
    act, eid = op.get("act"), op.get("eid")
    if act == "tick":
        why = apply_box_tick(lines, op)
        return None if why and box_already_ticked(lines, op) else why
    if act == "add":
        have = [e for e in parse_entries(lines)[0] if e["id"] == eid]
        if have:
            return None if lines[have[0]["line"] - 1].strip() == op["block"][1].strip() \
                else "%s is already a different entry" % eid
        ensure_today_section(lines)
        at, _t = _section_insert_at(lines, parse_entries(lines)[1], "today", "N")
        lines[at:at] = list(op["block"])
        return None
    if act == "priority":
        import reader_priority as _rp
        return _rp.apply_priority(lines, eid, op.get("choice"))
    if act == "status":
        import reader_status as _rs
        return _rs.apply_status(lines, op)
    ents = [e for e in parse_entries(lines)[0] if e["id"] == eid and not e.get("archived")]
    if len(ents) != 1:
        return "%s is not a live §2.0 item here" % eid
    e = ents[0]
    st = today_state(e["body"])
    if st is None:
        return "%s has no **Repeats:** field, so it is not a §2.0 item" % eid
    lo = e["line"] - 1
    si = next((i for i in range(lo, _entry_end(e)) if "**Status:**" in lines[i]), None)
    if si is None:
        return "%s has no Status line" % eid
    day = op.get("date")
    if act in ("done", "undo"):
        done = [d for d in st["done_on"] if d != day]
        if act == "done":
            done = sorted(done + [day])[-TODAY_KEEP_DONE:]
        lines[si] = _set_field(lines[si], "Done on", ", ".join(done) or "none")
        if act == "done" and st["rule"]["kind"] == "once":
            return _move_to_completed(lines, eid, "DONE", "")
        return None
    if act == "stop":
        return _move_to_completed(lines, eid, WITHDRAWN_STATUS, "Stopped")
    return "unknown §2.0 change %r" % act


def _priority_landed(text, eid, choice):
    import reader_priority as _rp
    return _rp.priority_in(text, eid, choice)


READER_WRITE_ENV = "ORCHDOC_READER_WRITE"


def cmd_today(args):
    """Add, tick off, untick or stop a §2.0 Do-today item. Verified, then landed."""
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        _note_fail(args, "no such doc: %s" % args.doc)
        return 2
    if (args.add is not None or getattr(args, "priority", None)
            or getattr(args, "choice", None)) and os.environ.get(READER_WRITE_ENV) != "1":
        _note_fail(args, "a priority choice and a new Do-today item are the human's, made in the "
                         "OrchDoc Reader. A session proposes with `orchdoc.py priority` "
                         "(written as `(proposed by oN)`), and ticks off its own items with "
                         "--done / --undo / --stop.")
        return 2
    who = args.by or human_name().title()
    day = (args.date or _dt.date.today().isoformat())[:10]
    if not _date(day):
        _note_fail(args, "--date is YYYY-MM-DD, not %r" % args.date)
        return 2
    rel = os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")
    _what = {"cmd": "today", "add": args.add, "done": args.done, "undo": args.undo,
             "stop": args.stop, "repeat": args.repeat, "due": args.due, "date": day,
             "priority": getattr(args, "priority", None), "choice": getattr(args, "choice", None)}
    ref_eid = _ref_next_id(rel, "N") if args.add is not None else None
    with _lock(doc):
        _seen, _bad = _sent_check(args, doc, _what)
        if _bad:
            _note_fail(args, _bad)
            return 2
        if _seen is not None:
            return _sent_reply(args, _seen)
        _orig = doc.read_bytes().decode("utf-8")
        raw = _orig.replace("\r\n", "\n").replace("\r", "\n")
        lines = raw.splitlines()
        pre = list(lines)
        if args.add is not None:
            text = sanitize_note(args.add, enc=False)
            rule = parse_repeat(args.repeat or "no")
            if not text or rule is None:
                _note_fail(args, "an item needs text, and --repeat is one of: no, daily, "
                                 "every N days, weekly, weekly on <day>, monthly on <1-31>")
                return 2
            eid = next_id(parse_entries(lines)[0], "N", raw)
            if ref_eid and int(ref_eid[1:]) > int(eid[1:]):
                eid = ref_eid
            title = text if len(text) <= 160 else text[:160].rsplit(" ", 1)[0] + "..."
            fields = "**Status:** OPEN - **Owner:** %s - **Opened:** %s - **Repeats:** %s" % (
                sanitize_field(who, 40), _now_iso(), repeat_label(rule))
            if rule["kind"] == "once":
                fields += " - **Due:** %s" % ((args.due or day)[:10])
            fields += " - **Done on:** none"
            block = ["", "### %s %s - %s" % (STATUS_MARKER["OPEN"], eid, sanitize_field(title, 200)),
                     "", fields, ""] + ([text, ""] if title != text else [])
            op = {"act": "add", "eid": eid, "block": block}
        else:
            act = "done" if args.done else "undo" if args.undo else "stop" if args.stop else None
            eid = args.done or args.undo or args.stop
            if getattr(args, "priority", None):
                import reader_priority as _rp
                if _rp.choice_norm(getattr(args, "choice", None)) is None:
                    _note_fail(args, "--choice is one of: " + ", ".join(_rp.CHOICES))
                    return 2
                act, eid = "priority", args.priority
            if not act:
                _note_fail(args, "say --add, --done, --undo, --stop or --priority")
                return 2
            op = {"act": act, "eid": eid, "date": day}
            if act == "priority":
                op["choice"] = _rp.choice_norm(args.choice)
        why = apply_today(lines, op)
        if why:
            _note_fail(args, why)
            return 1
        _new = "\n".join(lines) + "\n"
        _new_set = set(_new.split("\n"))
        _job = _queue_job(args, doc, "Do today: %s %s on %s (%s)" % (
            op["act"], eid, doc.name, sanitize_field(who, 40)),
            [l for l in pre if l.strip() and l not in _new_set],
            {"op": "today", "nid": None, "today": op}, _new, pre=raw)
        try:
            write_for_reader(doc, _new)
        except BaseException:
            _drop_job(_job, doc)
            raise
        _sent = _sent_record(args, doc, _what, {
            "ok": True, "action": op["act"], "id": eid, "doc": doc.name,
            "queued": _job.stem if _job is not None else None})

        back = doc.read_text(encoding="utf-8")
        ents = parse_entries(back.split("\n"))[0]
        live = [e for e in ents if e["id"] == eid and not e.get("archived")]
        _day = _date(day)
        ok = {"add": bool(live),
              "done": (not live) or (today_state(live[0]["body"], _day) or {}).get("done_today"),
              "undo": bool(live) and not (today_state(live[0]["body"], _day)
                                          or {}).get("done_today"),
              "stop": not live,
              "priority": _priority_landed(back, eid, op.get("choice"))}[op["act"]]
        if not ok:
            _drop_job(_job, doc)
            _sent_drop(_sent)
            _note_fail(args, ("%s: the change is NOT in %s after the write" % (eid, doc.name))
                       + _undo_failed_write(doc, _orig, _new))
            return 1
    now = set(back.split("\n"))
    removed = [l for l in pre if l.strip() and l not in now]
    landed, detail = False, "not attempted"
    if _job is not None:
        landed, detail = None, QUEUED_DETAIL % CANONICAL_REF
    elif not getattr(args, "no_land", False):
        _lop = {"op": "today", "nid": None, "today": op}
        try:
            landed, detail = land_note(doc, "Do today: %s %s on %s (%s)" % (
                op["act"], eid, doc.name, sanitize_field(who, 40)),
                removed=removed, op=_lop,
                chain=lambda: (_text_blob(_new), _text_blob(raw)),
                **_inline_land_kwargs(doc, _new))
        except Exception as _ex:
            landed, detail = False, "the lander raised %s" % type(_ex).__name__
        eid = _lop.get("eid_final") or eid
    _reply = {"ok": True, "action": op["act"], "id": eid, "doc": doc.name,
              "landed": landed, "land_detail": detail,
              "queued": _job.stem if _job is not None else None}
    _sent_update(_sent, _reply)
    if args.json:
        print(json.dumps(_reply))
        return 0
    print("[TODAY %s] %s in %s%s" % (op["act"].upper(), eid, doc.name, "" if landed else
          ("  - %s" % detail) if landed is None else
          "  \u26a0\ufe0f NOT ON %s: %s" % (CANONICAL_REF, detail)))
    return 0


def cmd_instruct(args):
    """Add a doc-level instruction from the human as a new §3 W item. Verified, then landed."""
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        _note_fail(args, "no such doc: %s" % args.doc)
        return 2
    text = sanitize_note(args.text or "")
    if not text:
        _note_fail(args, "--text is empty")
        return 2
    if _orch_note_refusal(args, "an instruction"):
        return 1
    who = args.by or human_name().title()
    when = args.at or _stamp_human()
    owner = doc_owner_id(doc) or "orchestrator"
    # A pasted picture is `[image: <path>]` in the text; a path is no title.
    _plain = re.sub(r"\s+", " ", re.sub(r"\[image:[^\]]*\]", " ",
                                        decode_note_text(text, True))).strip() or "(image)"
    first = re.split(r"(?<=[.!?])\s", _plain, maxsplit=1)[0]
    title = first if len(first) <= INSTRUCT_TITLE_LEN else \
        first[:INSTRUCT_TITLE_LEN].rsplit(" ", 1)[0] + "..."
    rel = os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")
    _what = {"cmd": "instruct", "text": args.text or ""}
    ref_eid = _ref_next_id(rel, "W")

    with _lock(doc):
        _seen, _bad = _sent_check(args, doc, _what)
        if _bad:
            _note_fail(args, _bad)
            return 2
        if _seen is not None:
            return _sent_reply(args, _seen)
        _orig = doc.read_bytes().decode("utf-8")
        raw = _orig.replace("\r\n", "\n").replace("\r", "\n")
        lines = raw.splitlines()
        entries, sections = parse_entries(lines)
        eid = next_id(entries, "W", raw)
        if ref_eid and int(ref_eid[1:]) > int(eid[1:]):
            eid = ref_eid
        block = ["", "### %s %s - %s" % (STATUS_MARKER["OPEN"], eid,
                                         sanitize_field("%s's instruction: %s" % (who, title), 200)),
                 "",
                 "**Status:** OPEN - **Owner:** %s - **Opened:** %s - **Enriched:** NO"
                 % (owner, _now_iso()),
                 "", INSTRUCT_PROSE % sanitize_field(who, 40), "",
                 "- [ ] %s: act on this instruction" % owner, ""]
        at, _t = _section_insert_at(lines, sections, "work", "W")
        lines[at:at] = block
        nid = "%s.n1" % eid
        newline = render_note(nid, who, when, text, "INSTRUCTION", stored=True, enc=True)
        why = _place_note_line(lines, eid, newline)
        if why:
            _note_fail(args, "could not place the instruction: %s" % why)
            return 1
        _new = "\n".join(lines) + "\n"
        _op = {"op": "add", "nid": nid, "line": newline, "entry": eid, "prev": None,
               "block": block, "block_kind": "work"}
        _job = _queue_job(args, doc, "Instruction %s on %s (%s)" % (
            eid, doc.name, sanitize_field(who, 40)), [], _op, _new, pre=raw)
        try:
            write_for_reader(doc, _new)
        except BaseException:
            _drop_job(_job, doc)
            raise
        _sent = _sent_record(args, doc, _what, {
            "ok": True, "action": "added", "id": eid, "nid": nid, "doc": doc.name,
            "kind": "INSTRUCTION", "queued": _job.stem if _job is not None else None})

        back = doc.read_text(encoding="utf-8")
        got = [n for n in parse_notes(back) if n["nid"] == nid and n["kind"] == "INSTRUCTION"]
        if not got or not any(e["id"] == eid for e in parse_entries(back.split("\n"))[0]):
            _drop_job(_job, doc)
            _sent_drop(_sent)
            _note_fail(args, ("%s is NOT in %s after the write - it did NOT take"
                              % (eid, doc.name)) + _undo_failed_write(doc, _orig, _new))
            return 1

    landed, land_detail, stuck = False, "not attempted", []
    if _job is not None:
        landed, land_detail = None, QUEUED_DETAIL % CANONICAL_REF
    elif not getattr(args, "no_land", False):
        try:
            landed, land_detail = land_note(
                doc, "Instruction %s on %s (%s)" % (eid, doc.name, sanitize_field(who, 40)),
                removed=[], op=_op, chain=lambda: (_text_blob(_new), _text_blob(raw)),
                **_inline_land_kwargs(doc, _new, own_nid=nid))
        except Exception as _ex:
            landed, land_detail = False, "the lander raised %s" % type(_ex).__name__
        stuck = list(_op.get("stuck") or [])
        eid = _op.get("eid_final") or eid
        nid = _op.get("nid_final") or nid

    _reply = {"ok": True, "action": "added", "id": eid, "nid": nid,
              "landed": landed, "land_detail": land_detail, "stuck": stuck,
              "queued": _job.stem if _job is not None else None,
              "doc": doc.name, "kind": "INSTRUCTION", "who": who, "when": when,
              "text": got[0]["text"]}
    _sent_update(_sent, _reply)
    if args.json:
        print(json.dumps(_reply))
        return 0
    print("[INSTRUCTION ADDED] %s in %s%s" % (eid, doc.name, "" if landed else
          ("  - %s" % land_detail) if landed is None else
          ("  ⚠️ NOT ON %s: %s" % (CANONICAL_REF, land_detail))))
    print("  %s (%s): %s" % (who, when, got[0]["text"][:100]))
    return 0
