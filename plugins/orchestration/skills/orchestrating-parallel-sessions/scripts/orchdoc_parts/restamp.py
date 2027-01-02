# orchdoc part "restamp": lines moved unchanged from orchdoc.py, run there by _include("restamp"); not importable alone.


def cmd_restamp(args):
    """Write an Attested-by clause onto ONE entry's plate line, with the bar applied first.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "restamp", getattr(args, "not_mine", False)):
        return 1
    if refuse_if_stale_copy(doc, "restamp", getattr(args, "allow_stale", False)):
        return 1

    why = (args.because or "").strip()
    if len(why) < MIN_ATTESTATION_CHARS or RUBBER_STAMP_RE.match(why):
        print("[REFUSE] --because must NAME WHAT MOVED and why the entry survives it "
              "(%d+ chars)." % MIN_ATTESTATION_CHARS, file=sys.stderr)
        print("         'still current' / 'no change' is what E-RUBBERSTAMP exists to stop,",
              file=sys.stderr)
        print("         and refusing it here costs a retry instead of a lint round-trip.",
              file=sys.stderr)
        print("         `check --doc %s` names the mover and, for an OrchDoc, the entry ids"
              % args.doc, file=sys.stderr)
        print("         that commit actually touched.", file=sys.stderr)
        return 1

    who = args.by or actor_for(doc)
    if who.endswith("?"):
        print("[REFUSE] I can only INFER that you are %s, and an attestation records WHO"
              % who[:-1], file=sys.stderr)
        print("         checked something. Say it explicitly:", file=sys.stderr)
        print("           --by %s          (this call only)" % who[:-1], file=sys.stderr)
        print("           ORCHDOC_ME=%s    (every call in this session)" % who[:-1],
              file=sys.stderr)
        return 1
    rc = write_restamp(doc, args.id, why, who, args.at or _now_iso())
    if rc == 0:
        _warn_repeat_mover(doc, args.id, why)
        print_needle_hints(doc, [args.id])
        print("NEXT: orchdoc.py check --doc %s   then commit --doc %s --commit"
              % (args.doc, args.doc))
    return rc


def _heading_names_id(doc_text, eid):
    rows = doc_text.split("\n")
    fz = fenced_lines(rows)
    pat = re.compile(r"^#{1,6}\s.*\b%s\b" % re.escape(eid))
    return any(i not in fz and pat.match(r) for i, r in enumerate(rows))


def _warn_repeat_mover(doc, eid, why):
    """Say so when this entry has now been attested 3+ times against the SAME artifact.
    """
    try:
        text = doc.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    body, found = [], False
    _rows = text.split("\n")
    _fz = fenced_lines(_rows)
    for _i, raw in enumerate(_rows):
        if _i in _fz:
            continue
        m = re.match(r"^#{3,6}\s+[^A-Za-z0-9]*([A-Z]{1,3}\d+[a-z]?)\b", raw)
        if m:
            if found:
                break
            found = m.group(1) == eid
            continue
        if found:
            body.append(raw)
    names = re.compile(r"([A-Za-z0-9][\w.-]*\.(?:md|py|ts|tsx|json))")
    seen = []
    for raw in body:
        s = re.search(r"\*\*Attested-by:\*\*[^-]*-\s*(.*)", raw)
        if s:
            hit = names.findall(s.group(1))
            if hit:
                seen.append(hit[0])
    mine = names.findall(why or "")
    if mine:
        seen.append(mine[0])
    if not seen:
        return
    top = max(set(seen), key=seen.count)
    n = seen.count(top)
    if n < 3:
        return
    print()
    print("  [NOTE] %s has now been attested %d times naming %s." % (eid, n, top))
    print("         That is usually fine - some entries rest on a file that changes often.")
    print("         But it is also where a WRONG cause hides: one entry carried five stamps")
    print("         repeating one false reason, and the real fix was a single missing line.")
    print("         Worth asking once: is the cause still the cause, or just the last answer?")


def _own_end(e, entries):
    end = _entry_end(e)
    return min([x["line"] - 1 for x in entries if e["line"] < x["line"] <= end] + [end])


def write_restamp(doc, eid, why, who, stamp):
    """Record one attestation on `eid` BENEATH its plate line in `doc`. The write, alone.

    Every prior justification is migrated, never dropped, and the operation is IDEMPOTENT
    in both directions - re-running it on an entry whose plate line has already grown
    SHORTENS that line, and re-running it on a stamped entry writes nothing at all.
    """
        # `expect` is the RAW text, so a landing that arrives between this
    # read and the write below refuses instead of being erased.
    _before_txt = doc.read_text(encoding="utf-8")
    lines = _before_txt.splitlines()
    entries, _ = parse_entries(lines)
    match = [e for e in entries if e["id"] == eid]
    if not match:
        print("[REFUSE] no entry with id %s in %s" % (eid, doc.name), file=sys.stderr)
        return 1
    if len(match) > 1:
        print("[REFUSE] id %s appears %d times - fix E-DUPID first" % (eid, len(match)),
              file=sys.stderr)
        return 1
    e = match[0]

    # ONE LINE, ONE STAMP. `--because` arrives from a shell and may carry newlines; a stamp
    # that wraps into a second physical line is a second line the plate has to hold, and
    # `reviewed_of` would read the wrap as continuation prose. Collapse it here, once.
    why = re.sub(r"\s+", " ", why).strip()

    end = _own_end(e, entries)
    si = None
    for i in range(e["line"] - 1, min(end, len(lines))):
        if "**Status:**" in lines[i]:
            si = i
            break
    if si is None:
        si = e["line"] - 1
        no_status = True
    else:
        no_status = False

    fi = si + 1
    if no_status:
        # No field block exists - the stamp is the first thing under the
        # heading, and the scan below would otherwise walk into the prose.
        while fi < len(lines) and not lines[fi].strip():
            fi += 1

    others, prior = [], []
    while fi < min(end, len(lines)):
        stripped = lines[fi].strip()
        if not stripped:
            break                                   # the blank line closes the field block
        if not stripped.startswith("**"):
            # a continuation only if a field is open above it, and only if it is prose
            if not others or stripped.startswith(("- ", "* ", "#", ">", "|")):
                break
            others.append(lines[fi])
            fi += 1
            continue
        if STAMP_LINE_RE.match(lines[fi]):
            prior.extend(split_stamps(lines[fi])[1])
        else:
            others.append(lines[fi])
        fi += 1

    plate, inline = split_stamps(lines[si])

    rich = [s for s in inline if s[1] or s[2]]
    bare = [s for s in inline if not (s[1] or s[2])]
    prior = rich + prior
    if not prior and bare:
        prior = bare[:1]

    stamps, seen = [], set()
    already = any(s[0] == stamp and s[1].lower() == who.lower() for s in prior)
    for s in ([] if already else [(stamp, who, why)]) + prior:
        key = (s[0], s[1].lower(), s[2])
        if key in seen:
            continue
        seen.add(key)
        stamps.append(s)
    if not stamps:
        stamps = [(stamp, who, why)]
    # Newest first, and a stable sort keeps same-timestamp stamps in the order written.
    stamps.sort(key=lambda s: s[0], reverse=True)

    new_block = others + [render_stamp(*s) for s in stamps]
    replaced = lines[si:fi]             # rebuilt below, every stamp of it kept in `stamps`

    if no_status:
        # The Reviewed date rides on the stamp itself, which is the only record there is.
        if lines[si + 1:fi] == new_block:
            print("[ok] %s already carries a stamp at %s" % (eid, stamp))
            return 0
        lines[si + 1:fi] = new_block
    else:
        new_status = "%s - **Reviewed:** %s" % (plate, stamps[0][0])
        if lines[si] == new_status and lines[si + 1:fi] == new_block:
            print("[ok] %s already carries a stamp at %s" % (eid, stamp))
            return 0

        lines[si] = new_status
        lines[si + 1:fi] = new_block
    write_doc(doc, "\n".join(lines) + "\n", expect=_before_txt, removes=replaced)

    after, _ = parse_entries(doc.read_text(encoding="utf-8").splitlines())
    got = next((reviewed_of(x["body"]) for x in after if x["id"] == eid), (None, None))
    if got[0] != stamps[0][0]:
        print("[FAILED] %s reads %s after the write, not %s - the edit did NOT take."
              % (eid, got[0] or "no stamp", stamps[0][0]), file=sys.stderr)
        return 1
    print("[RESTAMPED] %s in %s" % (eid, doc.name))
    print("            %s at %s" % (who, stamp))
    if len(stamps) > 1:
        print("            plate line now %d chars; %d stamp(s) beneath it"
              % (len(plate if no_status else new_status), len(stamps)))
    return 0


_RULING_LINE_RE = re.compile(r"^\*\*Resolved [^*]*\*\*\s*")
_FIELD_LINE_RE = re.compile(r"^\*\*[A-Z][^*]*:\*\*")


def _own_rulings(lines, eid):
    """`stop` is one past its last line: the paragraph ends at a blank line, at the next field, and
    before a list, a heading, a quote or a table, because a box under a ruling belongs to
    the entry. A line in a code block is an example."""
    entries, _ = parse_entries(lines)
    e = next((x for x in entries if x["id"] == eid), None)
    if e is None:
        return []
    fenced, end, out = fenced_lines(lines), min(_own_end(e, entries), len(lines)), []
    for j in range(e["line"], end):
        if j in fenced or not lines[j].startswith("**Resolved "):
            continue
        k = j + 1
        while (k < end and lines[k].strip() and not _FIELD_LINE_RE.match(lines[k])
               and not re.match(r"\s*(?:[-*+]\s|\d+[.)]\s|#|>|\||```|~~~|<)", lines[k])):
            k += 1
        out.append((j, k))
    return out


def _same_ruling(lines, start, text):
    """How many lines from `start` hold exactly the ruling `text` (already through
    `sanitize_body`), or 0 when they hold another one."""
    want = text.split("\n")
    have = [_RULING_LINE_RE.sub("", lines[start])] + lines[start + 1:start + len(want)]
    return len(want) if [h.rstrip() for h in have] == [w.rstrip() for w in want] else 0


def _second_ruling_refusal(eid, status, earlier):
    """The refusal for a `resolve` that would put another ruling over the one on record."""
    return ("[REFUSE] %s is already %s and carries a ruling. Nothing was written. This resolve "
            "would replace:\n\n%s\n\n"
            "         To change only what it rests on, leave --ruling out:\n"
            "           orchdoc.py resolve --doc <doc> %s --depends \"<ids>\"\n"
            "         To replace the ruling, keep what still holds of the text above in the new "
            "one and add --replace.\n"
            "         To add to it, write a note: orchdoc.py note --doc <doc> %s ..."
            % (eid, status, "\n".join("           " + x for x in earlier), eid, eid))


def _depends_span(lines, eid):
    """(start, stop) of `eid`'s own Depends field with its wrapped lines, or None."""
    entries, _ = parse_entries(lines)
    e = next((x for x in entries if x["id"] == eid), None)
    if e is None:
        return None
    fenced, end = fenced_lines(lines), min(_own_end(e, entries), len(lines))
    for j in range(e["line"], end):
        if j not in fenced and DEPENDS_RE.match(lines[j]):
            k = j + 1
            while (k < end and lines[k].strip()
                   and not lines[k].lstrip().startswith(("**", "- ", "* ", "#", ">", "|", "```"))):
                k += 1
            return j, k
    return None


def apply_depends(lines, eid, depends, doc_name="the doc"):
    """-> None, or the refusal text. The Status, the ruling and its time stay as they are.
    """
    entries, _ = parse_entries(lines)
    match = [e for e in entries if e["id"] == eid]
    if not match:
        return "[REFUSE] no entry with id %s in %s" % (eid, doc_name)
    if len(match) > 1:
        return "[REFUSE] id %s appears %d times - fix E-DUPID first" % (eid, len(match))
    e = match[0]
    if (status_of(e["body"]) or "").upper() not in TERMINAL_STATUS:
        return ("[REFUSE] %s is %s, so resolving it needs --ruling. --depends without --ruling "
                "changes only the Depends line of an entry that is already closed."
                % (eid, status_of(e["body"]) or "without a Status"))
    line = "**Depends:** %s" % sanitize_field(refuse_if_too_long(depends, 200, "depends"), 200)
    span = _depends_span(lines, eid)
    if span:
        lines[span[0]:span[1]] = [line]
        return None
    for k in range(e["line"], min(_own_end(e, entries), len(lines))):
        if STATUS_RE.search(lines[k]):
            lines.insert(k + 1, line)
            return None
    return "[REFUSE] entry %s has no Status line to put a Depends line under" % eid


def apply_resolve(lines, eid, status, ruling, depends=None, adopt=False, who="orchestrator",
                  stamp=None, doc_name="the doc", allow_open_boxes=False, replace=False):
    """The edit `resolve` makes, on `lines` (changed in place). -> None, or the refusal text.
    """
    stamp = stamp or _now_iso()
    entries, _ = parse_entries(lines)
    match = [e for e in entries if e["id"] == eid]
    if not match:
        return "[REFUSE] no entry with id %s in %s" % (eid, doc_name)
    if len(match) > 1:
        return "[REFUSE] id %s appears %d times - fix E-DUPID first" % (eid, len(match))
    e = match[0]

    status = status.upper()
    text = sanitize_body(ruling)
    was_closed = (status_of(e["body"]) or "").upper() in TERMINAL_STATUS
    rulings = _own_rulings(lines, eid)
    if (rulings and was_closed and status in TERMINAL_STATUS and not replace
            and not _same_ruling(lines, rulings[0][0], text)):
        return _second_ruling_refusal(eid, status_of(e["body"]),
                                      lines[rulings[0][0]:rulings[0][1]])
    if status in TERMINAL_STATUS:
        _s, _t = e["line"] - 1, _entry_end(e)
        if eid[:1] == "Q" and status in ("RESOLVED", "ANSWERED"):
            tick_reply_boxes(lines, _s, _t)
        _boxes = open_boxes("\n".join(lines[_s:_t]))
        if _boxes and not allow_open_boxes:
            return open_box_refusal(eid, status, _boxes, e["line"])
        entries, _ = parse_entries(lines)
        e = [x for x in entries if x["id"] == eid][0]
    changed = False
    end = _own_end(e, entries)
    for i in range(e["line"], min(end, len(lines))):
        m = STATUS_RE.search(lines[i])
        if not m:
            continue
        lines[i] = lines[i][:m.start(1)] + status + lines[i][m.end(1):]
        lines[i] = re.sub(r"\*\*Enriched:\*\*\s*\w+", "**Enriched:** YES", lines[i])

        # CARRY THE HEADING MARKER WITH THE STATUS. The marker is DERIVED from the status,
        # so changing one without the other is the drift E-MARKERDRIFT exists to catch -
        # and `resolve` was creating it on every single call. The user then saw a failing
        # check immediately after a successful resolve, which is the cry-wolf failure:
        # the gate firing on the tool's own output teaches the reader that red is normal.
        want_mark = STATUS_MARKER.get(status)
        if want_mark:
            h = e["line"] - 1
            if 0 <= h < len(lines) and lines[h].lstrip().startswith("#"):
                bare = re.sub(r"^(#+)\s*(?:%s)?\s*" % "|".join(
                    re.escape(v) for v in set(STATUS_MARKER.values())),
                    r"\1 ", lines[h]).rstrip()
                hashes, _, rest = bare.partition(" ")
                lines[h] = "%s %s %s" % (hashes, want_mark, rest.strip())
        note = "**Resolved %s:** %s" % (stamp, text)
        rulings = _own_rulings(lines, eid)
        if rulings:
            first, stop = rulings[0]
            same = _same_ruling(lines, first, text)
            for j, _stop in reversed(rulings[1:]):
                n = _same_ruling(lines, j, text)
                if n:                                   # a copy a retry left behind
                    del lines[j:j + n]
            if same and was_closed and status in TERMINAL_STATUS:
                pass                                    # on record already, with its own time
            elif same or (was_closed and status in TERMINAL_STATUS):
                lines[first:max(stop, first + same)] = [note]     # `replace`, or the same words
            else:
                lines[first:first] = [note, ""]         # reopened: the earlier ruling stays
        else:
            lines.insert(i + 1, "")
            lines.insert(i + 2, note)
        changed = True
        break
    if not changed:
        if not adopt:
            return ("[REFUSE] entry %s has no Status field to flip.\n"
                    "         Expected a line like:  %s\n"
                    "         Re-run with --adopt to insert one, or use `migrate`"
                    " for the whole doc." % (eid, STATUS_CANONICAL))
        field = ("**Status:** %s - **Owner:** the human - **Enriched:** YES" % status)
        lines.insert(e["line"], "")
        lines.insert(e["line"] + 1, field)
        lines.insert(e["line"] + 2, "")
        lines.insert(e["line"] + 3,
                     "**Resolved %s:** %s" % (stamp, text))
        changed = True

    def _mine(most):
        es, _ = parse_entries(lines)
        return range(e["line"], min(_own_end([x for x in es if x["id"] == eid][0], es),
                                    e["line"] + most, len(lines)))
    if changed:
        att = ("**Attested-by:** %s at %s - ruled in this session; the ruling text above "
               "states what was decided and the Depends edge states what it rests on"
               % (sanitize_field(who, 40), stamp))
        if not any(lines[k].startswith("**Attested-by:**") for k in _mine(8)):
            for k in _mine(8):
                if lines[k].startswith("**Status:**"):
                    lines.insert(k + 1, att)
                    break

    if changed and depends:
        dep_line = "**Depends:** %s" % sanitize_field(refuse_if_too_long(depends, 200, "depends"), 200)
        already = any(lines[k].startswith("**Depends:**") for k in _mine(6))
        if not already:
            for k in _mine(6):
                if lines[k].startswith("**Status:**"):
                    lines.insert(k + 1, dep_line)
                    break

    return None


def _resolve_for_reader(args, doc):
    """
    The same edit as `resolve` (`apply_resolve`, then the move to §99 that `archive` would make),
    made as a Reader change: under the doc's lock, journalled in the landing queue
    (`--queue-landing`) so the worker lands it, answered as one JSON line, and recorded by
    client id so a resend writes nothing. No model is involved anywhere.

    `--undo-json` is the "undo" a first call returned; it puts the entry back as it was.
    Prints {"ok", "action", "id", "doc", "status", "landed", "land_detail", "queued", "undo"}.
    """
    try:
        undo_in = json.loads(args.undo_json) if getattr(args, "undo_json", None) else None
    except ValueError:
        _note_fail(args, "--undo-json is not JSON")
        return 2
    import reader_status as _rs
    eid = args.id
    status = (args.status or "").upper()
    if undo_in is None and status not in _rs.STATUS_FOR.values():
        _note_fail(args, "the Reader sets an entry to one of %s"
                   % ", ".join(sorted(_rs.STATUS_FOR.values())))
        return 2
    # The clock time in the ruling is left out of the resend key: the page sends the same click
    # again with the same id after the minute has turned, and that must still be one change.
    close = getattr(args, "close_boxes", None) if undo_in is None else None
    if close == "finish" and status != _rs.STATUS_FOR["done"]:
        _note_fail(args, "only Done can close an entry with every box ticked as finished")
        return 2
    _what = {"cmd": "resolve", "id": eid, "status": status,
             # Defer and Bring back also name the date, which can turn between resends.
             "ruling": re.sub(r"(?:on \d{4}-\d\d-\d\d )?at \d\d:\d\d PT", "at HH:MM PT",
                              args.ruling or ""),
             "depends": args.depends, "undo": undo_in}
    if close:
        _what["close"] = close
    stamp = _now_iso()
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
        if undo_in is not None:
            op = {"act": "status", "eid": eid, "undo": undo_in}
            message = "Reader: undo marking %s on %s (the human)" % (eid, doc.name)
        else:
            op = {"act": "status", "eid": eid, "status": status, "ruling": args.ruling,
                  "depends": args.depends, "stamp": stamp, "who": _rs.WHO}
            message = "Reader: %s marked %s on %s (the human)" % (eid, status, doc.name)
            if close:
                op["close"], op["at"] = close, _rs.clock_hhmm()
                message = "Reader: %s marked %s on %s (the human, %s)" % (
                    eid, status, doc.name, "all boxes ticked at close" if close == "finish"
                    else "override with open boxes")
        why = apply_today(lines, op)
        if why:
            _open = _rs.blocking_boxes(pre, eid, status) if undo_in is None and not close \
                else []
            if _open and getattr(args, "json", False):
                print(json.dumps({"ok": False, "error": why, "can_override": True,
                                  "can_finish": status == _rs.STATUS_FOR["done"],
                                  "open_boxes": _open}))
                return 1
            _note_fail(args, why)
            return 1
        _new = "\n".join(lines) + "\n"
        if undo_in is None and _write_guard_refuses(doc, raw, _new, "resolve", force_open={eid}):
            _note_fail(args, "the reason you typed was refused (see the line above); change it "
                             "and try again")
            return 1
        undo_out = None if undo_in is not None else _rs.make_undo(pre, lines, eid)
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
            "ok": True, "action": "undo" if undo_in is not None else "status", "id": eid,
            "doc": doc.name, "queued": _job.stem if _job is not None else None})
        # Verified in the lock the write was made in, and a refused change is taken back out.
        back = doc.read_text(encoding="utf-8")
        got = next((e for e in parse_entries(back.split("\n"))[0] if e["id"] == eid), None)
        want = (undo_in or {}).get("prev") if undo_in is not None else status
        if got is None or (status_of(got["body"]) or "").upper() != want:
            _drop_job(_job, doc)
            _sent_drop(_sent)
            _note_fail(args, ("%s: the change is NOT in %s after the write" % (eid, doc.name))
                       + _undo_failed_write(doc, _orig, _new))
            return 1
    landed, detail = False, "not attempted"
    if _job is not None:
        landed, detail = None, QUEUED_DETAIL % CANONICAL_REF
    elif not getattr(args, "no_land", False):
        _lop = {"op": "today", "nid": None, "today": op}
        try:
            landed, detail = land_note(doc, message, removed=_removed, op=_lop,
                                       chain=lambda: (_text_blob(_new), _text_blob(raw)))
        except Exception as _ex:
            landed, detail = False, "the lander raised %s" % type(_ex).__name__
    _reply = {"ok": True, "action": "undo" if undo_in is not None else "status", "id": eid,
              "doc": doc.name, "status": want, "landed": landed, "land_detail": detail,
              "queued": _job.stem if _job is not None else None, "undo": undo_out}
    _sent_update(_sent, _reply)
    print(json.dumps(_reply))
    return 0


def cmd_resolve(args):
    """
    Flip an entry's Status IN PLACE. Never append a second heading.
    """
    _why = resolve_reader_mode_refusal(args)
    if _why:
        _note_fail(args, _why)
        return 1
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "resolve", getattr(args, "not_mine", False)):
        return 1
    only_depends = args.ruling is None
    replace = getattr(args, "replace", False)
    if only_depends and (not (args.depends or "").strip() or args.adopt or replace
                         or getattr(args, "json", False) or args.status.upper() != "RESOLVED"):
        _note_fail(args, "resolve needs --ruling \"<what was decided, and by whom>\". Only "
                         "`--depends \"<ids>\"` with no other change may leave it out: that "
                         "changes the Depends line of a closed entry. Nothing was written.")
        return 2
    if getattr(args, "json", False):
        return _resolve_for_reader(args, doc)
    if refuse_if_stale_copy(doc, "resolve", getattr(args, "allow_stale", False)):
        return 1
    for _attempt in (0, 1):
        _before_txt = doc.read_text(encoding="utf-8")
        lines = _before_txt.splitlines()

        _dep = _depends_span(lines, args.id)
        _dep_was = lines[_dep[0]:_dep[1]] if _dep else []
        _had = _own_rulings(lines, args.id)
        _had = lines[_had[0][0]:_had[0][1]] if _had and replace else []
        if only_depends:
            err = apply_depends(lines, args.id, args.depends, doc.name)
        else:
            err = apply_resolve(lines, args.id, args.status, args.ruling, args.depends,
                                args.adopt, os.environ.get("CLAUDE_ORCH_ID", "orchestrator"),
                                None, doc.name, replace=replace)
        if err:
            print(err, file=sys.stderr)
            if "open box" in err and "cannot be marked" in err:
                print(OPEN_BOX_HOW_TO_TICK, file=sys.stderr)
            return 1
        status = args.status.upper()

        if _write_guard_refuses(doc, _before_txt, "\n".join(lines) + "\n", "resolve",
                                force_open={args.id}):
            return 1
        try:
            write_doc(doc, "\n".join(lines) + "\n", expect=_before_txt)
            break
        except DocPathError as _e:
            if _attempt or "changed on disk" not in str(_e):
                raise
            print("           [note] %s changed on disk while resolving %s (another writer, such "
                  "as a Reader note); re-reading it and applying the same edit once more."
                  % (doc.name, args.id), file=sys.stderr)

    after, _ = parse_entries(doc.read_text(encoding="utf-8").splitlines())
    if only_depends:
        _now = doc.read_text(encoding="utf-8").splitlines()
        _sp = _depends_span(_now, args.id)
        want = "**Depends:** %s" % sanitize_field(args.depends, 200)
        if not _sp or _now[_sp[0]] != want:
            print("[FAILED] the Depends line of %s in %s is not the one given after the write."
                  % (args.id, doc.name), file=sys.stderr)
            return 1
        print("[DEPENDS] %s in %s: %s   (verified by re-reading the file)"
              % (args.id, doc.name, want))
        print("          was: %s" % (" ".join(x.strip() for x in _dep_was) or "no Depends line"))
        print("          its Status and its ruling are unchanged")
        return 0
    got = next((status_of(x["body"]) for x in after if x["id"] == args.id), None)
    if got != status:
        print("[FAILED] %s still reads %s in %s after the write - the edit did NOT take."
              % (args.id, got or "no status", doc.name), file=sys.stderr)
        print("         Nothing to trust here; inspect the entry by hand.",
              file=sys.stderr)
        return 1

    print("[RESOLVED] %s -> %s  in %s   (verified by re-reading the file)"
          % (args.id, status, doc.name))
    print("           edited in place; no second heading created")
    if _had:
        print("           --replace: this ruling was replaced:")
        for x in _had:
            print("             " + x)
    if args.depends and _dep_was and _dep_was != ["**Depends:** " + sanitize_field(args.depends,
                                                                                   200)]:
        print("           --depends was NOT written, because the entry has: %s"
              % " ".join(x.strip() for x in _dep_was))
        print("           To change it: orchdoc.py resolve --doc %s %s --depends \"%s\""
              % (args.doc, args.id, args.depends))
    print()
    print("NEXT: run `orchdoc.py plate --doc %s` so every derived view updates." % args.doc)
    _e = next((x for x in after if x["id"] == args.id and not x.get("archived")), None)
    _live = False
    if _e is not None:                         # the same test E-DONEINACTIVE uses
        _gov = _governing_section(doc.read_text(encoding="utf-8").splitlines(), _e["line"])
        _live = is_active_section(_e["section"]) or bool(
            _gov and _gov.split(".")[0] in ("2", "3"))
    if status in TERMINAL_STATUS and _live:
        print("      then `orchdoc.py archive --doc %s --commit` to move %s out of its live "
              "section; `check` reports E-DONEINACTIVE until it moves (`commit` also runs "
              "archive before it lands)." % (args.doc, args.id))
    return 0


# The emergent status vocabulary, observed across live docs. Migration READS this
# and writes an explicit field - it never removes the marker. The emoji stays for humans;
# the field is what a machine can check.
EMOJI_STATUS = [
    ("✅", "RESOLVED"), ("⭐✅", "RESOLVED"), ("🔴", "OPEN"), ("⏸️", "PAUSED"),
    ("⏳", "DEFERRED"), ("🗄️", "ARCHIVED"), ("⛔", "OPEN"), ("🚨", "OPEN"),
]
WORD_STATUS = [
    (re.compile(r"\bRESOLVED\b|\bRULED\b|\bDONE\b|\bAPPLIED\b"), "RESOLVED"),
    (re.compile(r"\bRETRACTED\b"), "RETRACTED"),
    (re.compile(r"\bSUPERSEDED\b"), "SUPERSEDED"),
    (re.compile(r"\bPAUSED\b"), "PAUSED"),
    (re.compile(r"\bDEFERRED\b|\bPARKED\b"), "DEFERRED"),
    (re.compile(r"\bSTOPPED\b|\bBLOCKED\b"), "OPEN"),
]


def infer_status(title):
    """Best-guess status from an entry's existing heading. Never destructive."""
    for emo, st in EMOJI_STATUS:
        if emo in title:
            return st
    for pat, st in WORD_STATUS:
        if pat.search(title):
            return st
    return "OPEN"


def cmd_migrate(args):
    """
    Bring a LEGACY doc to the point where the other commands work.

    So this does the mechanical stage in one motion, and DRY-RUN IS THE DEFAULT: it adds the missing Status field, inferring the value from
    the heading's existing emoji vocabulary, and never deletes anything.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2

    with _lock(doc):
        lines = doc.read_text(encoding="utf-8").splitlines()
        entries, _ = parse_entries(lines)

        dup = defaultdict(list)
        for e in entries:
            dup[e["id"]].append(e)
        dups = {k: v for k, v in dup.items() if len(v) > 1}

        todo = [e for e in entries
                if status_of(e["body"]) is None
                and not e.get("archived")
                and (DECISION_SECTION_RE.search(e["section"])
                     or DECISION_SECTION_RE.search(e["title"]))]
        todo.sort(key=lambda e: e["line"], reverse=True)

        planned = []
        for e in todo:
            st = infer_status(e["title"])
            field = ("**Status:** %s - **Owner:** %s - **Opened:** %s - **Enriched:** NO"
                     % (st, args.owner, args.date or "unknown"))
            planned.append((e["line"], e["id"], st, field))
            if not args.dry_run:
                lines.insert(e["line"], "")
                lines.insert(e["line"] + 1, field)

        if not args.dry_run and planned:
            write_doc(doc, "\n".join(lines) + "\n")

    mode = "DRY RUN (nothing written)" if args.dry_run else "APPLIED"
    print("orchdoc migrate - %s - %s" % (doc.name, mode))
    print()
    if planned:
        print("  Status field added to %d entries (inferred from the existing markers):"
              % len(planned))
        for ln, eid, st, _f in sorted(planned):
            print("    %-10s -> %-10s (was marker-only, at line %d)" % (eid, st, ln))
    else:
        print("  No entries missing a Status field.")

    if dups:
        print()
        print("  ⛔ NOT touched - %d duplicate id(s). Which entry is live is a judgment"
              % len(dups))
        print("     about content, so this tool does not make it in another's doc:")
        for eid, group in sorted(dups.items()):
            print("       %-10s appears at lines %s"
                  % (eid, ", ".join(str(g["line"]) for g in group)))
        print("     Collapse the superseded copy under <details> with a summary saying")
        print("     WHY it is superseded and WHERE the live entry is, then strip its id.")

    if args.dry_run:
        print()
        print("  Re-run with --commit to write. Nothing has been changed.")
    return 0


def refresh_meta(doc, landing_now=False):
    """Re-render the meta block from the commit log. True if anything changed.

    ONE implementation, three callers: `scaffold` (creates it), `commit` (the write
    chokepoint, so it cannot drift) and `refresh-meta` (what an audit runs). Three
    hand-rolled refreshes would be three chances to disagree about what "current" means.
    """
    with _lock(doc):
        _before = doc.read_text(encoding="utf-8", errors="replace")
        new = meta_refreshed_text(doc, _before, landing_now)
        if new is None:
            return False
        write_doc(doc, new, expect=_before)
        return True


PLATE_AGED_DAYS = 21


def plate_generated_on(doc, lines):
    """The day whose `build_plate_block` gives the doc's plate exactly, from today back
    PLATE_AGED_DAYS days; None when no day does (a hand-edited plate, an entry changed since
    the plate was made, or no plate).
    """
    span, why = plate_span(lines)
    if why or not span:
        return None
    was = lines[span[0]:span[1] + 1]
    filled = parse_entries(lines, doc=doc)[0]
    bare = None
    if any(e.get("cold") for e in filled):
        bare = parse_entries(lines)[0]
    today = _dt.date.today()
    for back in range(PLATE_AGED_DAYS + 1):
        day = today - _dt.timedelta(days=back)
        for ents in (filled, bare):
            if ents is not None and build_plate_block(ents, lines, today=day) == was:
                return day
    return None


def plate_refreshed_lines(doc, lines):
    """`lines` with a plate `plate_generated_on` recognises re-rendered for today, or None when
    it is current, not recognised, or absent. Never touches a hand-edited plate: that stays
    E-PLATEDRIFT's to report."""
    span, why = plate_span(lines)
    if why or not span:
        return None
    new_block = build_plate_block(parse_entries(lines, doc=doc)[0], lines)
    if lines[span[0]:span[1] + 1] == new_block:
        return None
    if plate_generated_on(doc, lines) is None:
        return None
    return lines[:span[0]] + new_block + lines[span[1] + 1:]


def meta_refreshed_text(doc, text, landing_now=False):
    """`text` with its meta block re-rendered from the commit log, or None when nothing changes.
    """
    lines = text.split("\n")
    _pl = plate_refreshed_lines(doc, lines)
    if _pl is not None:
        lines_in, lines = lines, _pl
    else:
        lines_in = lines
    span, err = marker_span(lines, META_BEGIN_TOKEN, META_END_TOKEN, "meta")
    if err or not span:
        return None if lines == lines_in else "\n".join(lines)
    new = lines[:span[0]] + render_meta(doc, lines, landing_now) + lines[span[1] + 1:]
    return None if new == lines_in else "\n".join(new)


def cmd_refresh_meta(args):
    """
    The audit is a session CHOOSING to look; `commit` is the action that lands a change.
    Both refresh now, but only the second one holds for docs nobody audits - which is why
    the chokepoint is the primary and this is the convenience.
    """
    doc = resolve_doc_arg(args.doc)
    if doc is None:
        return 2
    changed = refresh_meta(doc)
    print("orchdoc refresh-meta - %s" % doc.name)
    print("  %s" % ("meta block refreshed from the commit log."
                    if changed else "already current - nothing written."))
    return 0
