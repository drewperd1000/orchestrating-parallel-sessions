# orchdoc part "note_merge": lines moved unchanged from orchdoc.py, run there by _include("note_merge"); not importable alone.

LANDER_TRAILER = "Orchdoc-Lander"
READER_LANDER = "reader-note"
READER_CALLER_TRAILER = "Reader-Caller"
#: What a queued job written before this trailer existed lands with.
READER_CALLER_UNKNOWN = "unknown (queued without a caller)"
_LANE_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]")


def reader_caller_value():
    """The `Reader-Caller:` value for a Reader landing made by this process."""
    if not not_reader_caller():
        raw = (os.environ.get("ORCHDOC_READER_PORT") or "").strip()
        port = raw if raw.isdigit() and 0 < int(raw) < 65536 else "none"
        return "reader-server pid=%d port=%s" % (os.getppid(), port)
    lane = _LANE_SAFE_RE.sub("", (os.environ.get("ORCHDOC_LANE") or "").strip())[:40]
    return "other (lane=%s)" % (lane or "none")


#: The subject `cmd_note` gives a Reader note landing: "Added D999.n2 on <doc> (<who>)".
READER_NOTE_SUBJECT_RE = re.compile(
    r"^(?:Added|Edited|Deleted)\s+(?:[A-Z]{1,3}\d{1,4}[a-z]?\.)?n\d{1,4}\s+on\s+\S+\s+\(.*\)\s*$")


def _note_entry_id(note, entries):
    """Which entry a note belongs to, or None.

    A scoped id names its entry (`D999.n2` -> D999) - when that entry is in `entries`.
    """
    nid = note["nid"]
    if "." in nid:
        pre = nid.split(".", 1)[0]
        if any(e["id"] == pre for e in entries):
            return pre
    best = None
    for e in entries:
        lo = e["line"]
        hi = lo + len(e["body"].splitlines())
        if lo <= note["line"] < hi and (best is None or lo > best["line"]):
            best = e
    return best["id"] if best else None


def _place_note_line(lines, eid, line, prev_nids=(), next_nids=(), where_text="this copy"):
    """Insert one note line into entry `eid` of `lines` (a list, changed in place).

    Returns None when it was placed, or a sentence saying why it could not be.
    """
    entries = parse_entries(lines)[0]
    match = [e for e in entries if e["id"] == eid]
    if not match:
        return "entry %s is not in %s" % (eid, where_text)
    if len(match) > 1:
        return "entry %s appears %d times in %s" % (eid, len(match), where_text)
    e = match[0]
    own = set(own_note_rows(lines, e))
    where = {n["nid"]: n["line"] - 1 for n in parse_notes("\n".join(lines))
             if n["line"] - 1 in own}
    for p in reversed(list(prev_nids)):
        if p in where:
            lines.insert(where[p] + 1, line)
            return None
    for q in next_nids:
        if q in where:
            lines.insert(where[q], line)
            return None
    at, stacks = note_slot(lines, e)
    # Same rule as `cmd_note`'s add path: a trailing blank keeps a first note from being
    # absorbed into the paragraph below it.
    lines[at:at] = [line] if stacks else [line, ""]
    return None


def _free_note_id(lines, nid, avoid=()):
    """The next free id in the same scheme as `nid`, on `lines`, skipping anything in `avoid`.

    `avoid` holds the ids a disk copy is using, so a note renumbered on the way to the ref can
    never take an id that some OTHER note on that disk copy still carries.
    """
    pre = nid.split(".", 1)[0] if "." in nid else None
    cand = next_note_id(lines, pre)
    while cand in avoid:
        head, num = cand.rsplit("n", 1)
        cand = "%sn%d" % (head, int(num) + 1)
    return cand


def _note_pairs(text):
    """{(nid, text)} of every note in `text`. `parse_notes` without the per-line dicts.

    Fence-aware for the same reason `parse_notes` is. Fast on a 2 MB document because only a
    line holding the marker word is matched against the full pattern.
    """
    out, in_fence = set(), False
    for raw in text.split("\n"):
        if raw.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or NOTE_MARK not in raw:
            continue
        m = NOTE_LINE_RE.match(raw)
        if m:
            out.add((m.group("nid"), m.group("text").strip()))
    return out


def _without_notes(text):
    """`text` with every note line removed, trailing spaces dropped and blank runs collapsed.
    """
    kept = [l.rstrip() for l in text.replace("\r\n", "\n").split("\n")
            if not (NOTE_MARK in l and NOTE_LINE_RE.match(l))]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip()


def _past_versions(rel, commit, depth=80):
    """Yield the text of each version of `rel` at or before `commit`, newest first, up to `depth`.

    Through one `cat-file --batch` per few versions, so a caller that stops early reads little:
    an OrchDoc can be two megabytes.
    """
    import subprocess as _sp
    rc, log, _ = git(["log", "--format=%H", "-n", str(depth), commit, "--", rel])
    if rc != 0:
        return
    shas = [s for s in log.split() if s]
    for i in range(0, len(shas), 8):
        names = "".join("%s:%s\n" % (s, rel) for s in shas[i:i + 8])
        p = _sp.run(["git", "-C", str(PROJECTS), "cat-file", "--batch"], input=names.encode(),
                    capture_output=True, timeout=120, creationflags=flags())
        if p.returncode != 0:
            return
        buf, pos = p.stdout, 0
        while pos < len(buf):
            nl = buf.find(b"\n", pos)
            if nl < 0:
                return
            head = buf[pos:nl].split()
            pos = nl + 1
            if len(head) != 3 or head[1] != b"blob":
                continue                              # "<name> missing"
            size = int(head[2])
            body = buf[pos:pos + size].decode("utf-8", errors="replace")
            pos += size + 1
            yield body.replace("\r\n", "\n")


def _notes_on_past_versions(rel, commit, pairs, depth=80):
    """Which (nid, text) pairs were a note in some version of `rel` at or before `commit`."""
    left, found = set(pairs), set()
    if not left:
        return found
    for text in _past_versions(rel, commit, depth):
        if NOTE_MARK not in text:
            continue
        hit = left & _note_pairs(text)
        found |= hit
        left -= hit
        if not left:
            break
    return found


def merge_canonical_notes(canon_txt, mine_txt, landed_before=frozenset(), moved_txt="", held=()):
    """B1: every note on the canonical copy must be in the copy about to land. -> (text, changes, refusals)
    """
    canon_notes = [n for n in parse_notes(canon_txt) if n["nid"] not in held]
    if not canon_notes:
        return None, [], []
    mine_by = defaultdict(list)
    for n in parse_notes(mine_txt):
        mine_by[n["nid"]].append(n)
    moved = {(n["nid"], n["text"]) for n in parse_notes(moved_txt)} if moved_txt else set()
    moved_nids = {nid for nid, _text in moved}
    shared = {nid for nid, c in Counter(n["nid"] for n in canon_notes).items() if c > 1}
    canon_lines = canon_txt.split("\n")
    lines = mine_txt.split("\n")
    c_entries = parse_entries(canon_lines)[0]
    eid_of = [_note_entry_id(cn, c_entries) for cn in canon_notes]

    refusals, missing, replace = [], [], []
    for k, cn in enumerate(canon_notes):
        hits = mine_by.get(cn["nid"], [])
        if (cn["nid"], cn["text"]) in moved and not any(h["text"] == cn["text"] for h in hits):
            continue                     # kept in the archive file with its moved entry
        if not hits and cn["nid"] in moved_nids and cn["nid"] not in shared:
            continue                     # the same, with its text changed since
        if not hits:
            missing.append(k)
            continue
        same = [h for h in hits if h["text"] == cn["text"]]
        if not same and cn["nid"] in shared and all(
                any(c["nid"] == h["nid"] and c["text"] == h["text"] for c in canon_notes)
                for h in hits):
            missing.append(k)            # the copy holds only the other note of this id
            continue
        if not same:
            h = hits[0]
            if (cn["nid"], h["text"]) in landed_before:
                replace.append((k, h, "text"))
            else:
                refusals.append({"kind": "unlanded", "nid": cn["nid"], "entry": eid_of[k],
                                 "canon": cn["text"], "mine": h["text"]})
            continue
        if cn["ack"] and not any(h["ack"] for h in same):
            replace.append((k, same[0], "ack"))
    if refusals:
        return None, [], refusals

    changes = []
    # Replacements first: a line replaced in place moves nothing, so the line numbers parsed
    # above still hold for it.
    for k, h, what in replace:
        cn = canon_notes[k]
        lines[h["line"] - 1] = canon_lines[cn["line"] - 1]
        changes.append((cn["nid"], eid_of[k] or "?", what))

    for k in missing:
        cn = canon_notes[k]
        eid = eid_of[k]
        if not eid:
            refusals.append({"kind": "entry", "nid": cn["nid"], "entry": None,
                             "canon": cn["text"], "mine": ""})
            continue
        sib = [j for j in range(len(canon_notes)) if eid_of[j] == eid]
        pos = sib.index(k)
        prev = [canon_notes[j]["nid"] for j in sib[:pos]]
        nxt = [canon_notes[j]["nid"] for j in sib[pos + 1:]]
        why = _place_note_line(lines, eid, canon_lines[cn["line"] - 1], prev, nxt)
        if why:
            refusals.append({"kind": "entry", "nid": cn["nid"], "entry": eid,
                             "canon": cn["text"], "mine": "", "why": why})
            continue
        changes.append((cn["nid"], eid, "note"))
    if refusals:
        return None, [], refusals
    if not changes:
        return None, [], []
    return "\n".join(lines), changes, []


def _b1_refusal_lines(refusals, ref, doc):
    """What B1 prints for each refusal - the advice differs by kind, and one kind must never be
    told to take the ref's line."""
    out = []
    for r in refusals[:6]:
        if r["kind"] == "unlanded":
            out.append("- note %s in your copy has text that was never on %s:" % (r["nid"], ref))
            out.append("    on %s: %s" % (ref, r["canon"][:150]))
            out.append("    in your copy:  %s" % r["mine"][:150])
            out.append("  That is an edit of the human's that has not landed. Do NOT take the line from")
            out.append("  %s - that would revert the human's words - and do not rewrite it yourself: a"
                       % ref)
            out.append("  session cannot write a note. Only the Reader lands the human's words:")
            out.append("    1. If the Reader's landing queue (%s) holds a save for %s,"
                       % (READER_LANDING_REL, doc.name))
            out.append("       it lands the edit on its own. Wait for it, then land again.")
            out.append("    2. Otherwise copy the text exactly, put it in your report to the human and")
            out.append("       the doc's owner, and ask the human to save the note again from %s:"
                       % (reader_link(doc.name, r["entry"]) if r.get("entry") else "the Reader"))
            out.append("         python <scripts>/orchdoc.py note --doc %s --show %s"
                       % (doc.name, r["nid"]))
            out.append("       Leave this copy as it is until the human's save has landed.")
        else:
            where = ("entry %s" % r["entry"]) if r.get("entry") else "no entry"
            out.append("- note %s belongs to %s on %s, and your copy cannot hold it%s."
                       % (r["nid"], where, ref, (": " + r["why"]) if r.get("why") else ""))
            out.append("    note text: %s" % r["canon"][:150])
            out.append("  Put the entry back in your copy with the note under it, exactly as it")
            out.append("  is on %s:  git show %s:%s" % (ref, ref, doc.name))
    return out


_B1_GATED = {}
_B1_LANDS = {}
_B1_DISK = {}


def _queued_note_ids(doc):
    """Ids of the notes this copy holds a queued Reader change for. Empty when none can be read."""
    try:
        return set(n for n in ((j.get("op") or {}).get("nid") for _p, j, _r in _jobs_for(doc))
                   if n)
    except Exception:
        return set()


def _notes_deleted_on_ref(rel, ref, doc, canon, texts, held):
    """Note lines of `texts` that a landing on `ref` deleted, as `note_without_ack` prints them."""
    have = set(n["nid"] for n in parse_notes(canon))
    _rc, cold, _ = git(["show", "%s:%s" % (ref, cold_rel(doc))])
    if _rc == 0:
        have |= set(n["nid"] for n in parse_notes(cold))     # moved with its entry, not deleted
    cand = {}
    for t in texts:
        lines = t.split("\n")
        for n in parse_notes(t):
            if n["nid"] not in have and n["nid"] not in held:
                cand[note_without_ack(lines[n["line"] - 1]).rstrip()] = n["nid"]
    if not cand:
        return set()
    rc, out, _ = git(["log", "--format=%s", "--fixed-strings", "--grep=Deleted ", ref, "--", rel])
    gone = set()
    for s in (out.split("\n") if rc == 0 else ()):
        m = re.match(r"Deleted (\S+) on (\S+)", s)
        if m and m.group(2) == doc.name:
            gone.add(m.group(1))
    left = set(l for l, nid in cand.items() if nid in gone)
    found = set()
    for text in (_past_versions(rel, ref) if left else ()):
        hit = set(l for l in left if l in text
                  or any(note_without_ack(x).rstrip() == l for x in text.split("\n")
                         if NOTE_MARK in x and NOTE_LINE_RE.match(x)))
        found |= hit
        left -= hit
        if not left:
            break
    return found


def _merged_for_landing(canon, text, past, moved_txt, drop, held=()):
    """`merge_canonical_notes` on `text` once the notes in `drop` are out of it."""
    kept = _without_note_lines(text, drop)
    new, changes, refusals = merge_canonical_notes(canon, kept, past, moved_txt=moved_txt,
                                                   **({"held": held} if held else {}))
    if new is None and not refusals and kept != text:
        new = kept
    return new, changes, refusals


def _without_note_lines(text, drop):
    """`text` without the notes whose line is in `drop` (see `_notes_deleted_on_ref`), each taken
    out as `note --delete` takes one out."""
    if not drop:
        return text
    lines = text.split("\n")
    at = [n["line"] - 1 for n in parse_notes(text)
          if note_without_ack(lines[n["line"] - 1]).rstrip() in drop]
    for i in reversed(at):
        del lines[i]
        if 0 < i < len(lines) and not lines[i].strip() and not lines[i - 1].strip():
            del lines[i]
    return "\n".join(lines)


def _merge_notes_before_landing(doc, rel, ref, dry_run=False):
    """B1 inside `cmd_commit`: put back every canonical note the landing copy lacks. -> (ok, dry_text).

    `ref` is the PINNED commit id, not a branch name: the same object gate 1 reads. `ok` False
    means REFUSE (it has already said why). `dry_text` is the merged text on a dry run - which
    writes nothing, so the caller hashes that text instead of the file.
    """
    rc, canon, _ = git(["show", "%s:%s" % (ref, rel)])
    if rc != 0:
        # Not on the ref yet (a first landing has no notes to keep), or unreadable - and gate 1
        # refuses an unreadable canonical copy on its own, a few lines further on.
        return True, None
    label = CANONICAL_REF
    # The history is read OUTSIDE the lock: it can take seconds, and every other writer of
    # this doc waits on the lock with a 10-second limit.
    try:
        first = doc.read_text(encoding="utf-8")
    except OSError as ex:
        print("  [REFUSE] B1 - could not read %s (%s)." % (doc.name, ex))
        return False, None
    _mv = cold_text(doc)
    gated = None if dry_run else _B1_GATED.pop(_dry_key(doc), None)
    # The queued changes stay as they are in the FILE. Only a landing whose text is held apart
    # from the file (`gated`) can do that and still land the ref's side of those notes.
    queued = _queued_note_ids(doc)
    held = queued if gated is not None else set()
    drop = _notes_deleted_on_ref(rel, ref, doc, canon, [t for t in (first, gated) if t], queued)
    _kw = {"held": held} if held else {}      # as the tests' stand-ins take it
    _n, _c, pre = merge_canonical_notes(canon, first, moved_txt=_mv, **_kw)
    pairs = [(r["nid"], r["mine"]) for r in pre if r["kind"] == "unlanded"]
    if gated is not None and (held or gated != first):
        _n, _c, pre_g = merge_canonical_notes(canon, gated, moved_txt=_mv)
        pairs += [p for p in ((r["nid"], r["mine"]) for r in pre_g if r["kind"] == "unlanded")
                  if p not in pairs]
    past = _notes_on_past_versions(rel, ref, pairs) if pairs else set()
    try:
        with _lock(doc):
            mine = doc.read_text(encoding="utf-8")
            if gated is not None:
                held = _queued_note_ids(doc)        # again: a save takes this lock to queue
            new, changes, refusals = _merged_for_landing(canon, mine, past, _mv, drop, held)
            if gated is not None and (held or gated != mine):
                new_g, changes, refusals_g = _merged_for_landing(canon, gated, past, _mv, drop)
                refusals = list(refusals) + [r for r in refusals_g if r not in refusals]
            else:
                new_g = new
            if gated is not None and not refusals:
                _B1_LANDS[_dry_key(doc)] = new_g if new_g is not None else gated
                if held and gated == mine:
                    _B1_DISK[_dry_key(doc)] = new if new is not None else mine
            if not refusals and new is not None and not dry_run:
                # A note replaced by main's text of it, or deleted on main, is meant to go.
                write_doc(doc, new, expect=mine,
                          removes=[l for l in mine.split("\n") if NOTE_LINE_RE.match(l)])
    except DocPathError as ex:
        print("  [REFUSE] B1 - %s changed while its notes were being merged, so nothing was"
              % doc.name)
        print("           written or pushed. Re-run the landing. (%s)" % str(ex)[:160])
        return False, None
    if refusals:
        print("  [REFUSE] B1 - the human's notes on %s cannot all be kept by this landing, and a"
              % label)
        print("           landing never deletes a note. Nothing was written or pushed.")
        for line in _b1_refusal_lines(refusals, label, doc):
            print("           %s" % line)
        print("           A note is removed only by `orchdoc.py note --delete`.")
        try:
            log_refusal(doc, [Finding("E-NOTELOSS", 0, "%s %s" % (r["kind"], r["nid"]))
                              for r in refusals])
        except Exception:
            pass
        return False, None
    if drop:
        print("  [dropped] note(s) %s: deleted on %s since your copy was taken, so your copy no"
              % (", ".join(n["nid"] for n in parse_notes("\n".join(sorted(drop)))), label))
        print("            longer holds them either")
    for nid, eid, what in changes:
        if what == "ack":
            print("  [merged] the ack on note %s from %s - your copy had the note without it"
                  % (nid, label))
        elif what == "text":
            print("  [merged] note %s: your copy had an older text that was on %s before;"
                  % (nid, label))
            print("           took the current text from %s." % label)
        else:
            print("  [merged] note %s (on %s) from %s - it was not in your copy"
                  % (nid, eid, label))
    if changes and dry_run:
        print("           (dry run: merged in memory only; your file was not written)")
    return True, (new if (dry_run and new is not None) else None)


def _renumber_note_line(line, old, new):
    """The same note line with its id changed in the machine half, and nothing else."""
    out = re.sub(r"(<!--\s*" + re.escape(NOTE_MARK) + r"\s+)" + re.escape(old)
                 + r"(?=[\s-])", lambda m: m.group(1) + new, line, count=1)
    got = NOTE_LINE_RE.match(out)
    if not got or got.group("nid") != new:
        raise ValueError("could not renumber %s to %s" % (old, new))
    return out


def _item_lines(block):
    """An entry's lines as the "retire" landing compares them: blank lines out, acks out.

    An ack is an orchestrator saying it read a note, not a change to the item (see
    `note_without_ack`), and blank lines move about when notes are placed. Any other
    difference means the two copies are not the same item."""
    return [note_without_ack(l).rstrip() if NOTE_LINE_RE.match(l) else l.rstrip()
            for l in block if l.strip()]


def _catch_up_next(eid):
    branch = CANONICAL_REF.split("/", 1)[-1]
    return ("This computer's copy normally catches up with %s within a few minutes. Reload the "
            "page then to see %s as %s has it, and delete it again if you still want to"
            % (branch, eid, branch))


def _heading_after_id(line, eid):
    """What an entry heading says after its id, or None.
    """
    m = re.search(r"(?<![\w.])%s(?!\w)" % re.escape(eid), line or "")
    return line[m.end():].strip() if m else None


def _rename_heading(line, old, new):
    """An entry heading line with its id changed from `old` to `new`, and nothing else."""
    out = re.sub(r"(?<![\w.])%s(?!\w)" % re.escape(old), new, line, count=1)
    if out == line:
        raise ValueError("could not rename %s to %s in its heading" % (old, new))
    return out


def _rename_entry(text, old, new, head):
    """Unchanged when that heading is not in `text` exactly once, so an entry of the same id
    written by someone else is never touched."""
    lines = text.split("\n")
    hits = [i for i, l in enumerate(lines) if l.strip() == head.strip()]
    if len(hits) != 1:
        return text
    i = hits[0]
    ents = [e for e in parse_entries(lines)[0] if e["line"] == i + 1]
    end = _entry_end(ents[0]) if ents else i + 1
    lines[i] = _rename_heading(lines[i], old, new)
    pref = old + "."
    for k in range(i + 1, min(end, len(lines))):
        m = NOTE_LINE_RE.match(lines[k]) if NOTE_MARK in lines[k] else None
        if m and m.group("nid").startswith(pref):
            lines[k] = _renumber_note_line(lines[k], m.group("nid"),
                                           new + m.group("nid")[len(old):])
    return "\n".join(lines)


def _rename_op(op, old, new):
    """-> True when the operation acted on that entry or one of its notes.
    """
    if not isinstance(op, dict):
        return False
    hit, pref = False, old + "."
    if op.get("entry") == old:
        op["entry"], hit = new, True
    nid = op.get("nid")
    if isinstance(nid, str) and nid.startswith(pref):
        nn = new + nid[len(old):]
        for k in ("line", "prev"):
            if op.get(k):
                op[k] = _renumber_note_line(op[k], nid, nn)
        op["nid"], hit = nn, True
    blk = op.get("block")
    if hit and blk and len(blk) > 1 and op.get("entry") == new:
        op["block"] = [_rename_heading(l, old, new) if k == 1 else l for k, l in enumerate(blk)]
    t = op.get("today")
    if isinstance(t, dict) and t.get("eid") == old:
        t["eid"], hit = new, True
        if t.get("block") and len(t["block"]) > 1:
            t["block"] = [_rename_heading(l, old, new) if k == 1 else l
                          for k, l in enumerate(t["block"])]
    return hit


def _note_onto_canonical(canon, mine, op, landed_before=frozenset(), avoid=(), skip=()):
    """
    -> dict(text, nid, carried, skipped, stuck, removed, renumbered), or dict(error=...).

    `op` is {"op": "add"|"edit"|"delete", "nid", "line" (the rendered note, not for delete),
    "prev" (the line as it was on disk BEFORE an edit or delete), "entry"}. A deleted
    instruction is "withdraw" (its note still on the item) or "retire" (none left; "item" is the
    item's lines as they were before the delete), both with "who" and "when".
    """
    lines = canon.split("\n")
    kind, nid = op.get("op"), op.get("nid")
    newline, eid, prev = op.get("line"), op.get("entry"), op.get("prev")
    carried, skipped, stuck, removed, renumbered = [], [], [], [], []

    d_lines = mine.split("\n")
    d_entries = parse_entries(d_lines)[0]
    d_notes = parse_notes(mine)
    d_eid = [_note_entry_id(dn, d_entries) for dn in d_notes]
    avoid = set(n["nid"] for n in d_notes) | set(e["id"] for e in d_entries) | set(avoid)
    skip = set(skip)
    d_live = set(e["id"] for e in d_entries if not e.get("archived"))
    filed = set(e["id"] for e in d_entries if e.get("archived")) - d_live
    if kind in ("withdraw", "retire"):
        filed.discard(eid)
    c_live = None

    # 0. The entry this change creates (an `instruct` W item, a §2.0 add), when main has since
    # given its id to a different entry: rename it to the next id free on main and here.
    own_nid = nid
    entries = []
    block = op.get("block")
    t_op = op.get("today") if kind == "today" else None
    made = None
    if block and eid and len(block) > 1:
        made, made_head = eid, block[1]
    elif isinstance(t_op, dict) and t_op.get("act") == "add" and t_op.get("eid") \
            and len(t_op.get("block") or ()) > 1:
        made, made_head = t_op["eid"], t_op["block"][1]
    if made:
        c_ents0 = parse_entries(lines)[0]
        have = [e for e in c_ents0 if e["id"] == made]
        main_head = lines[have[0]["line"] - 1] if have else ""
        own_there = bool(have) and bool(own_nid) and bool(newline) and any(
            c["nid"] == own_nid and c["text"] == _note_text(newline)
            for c in parse_notes(canon))
        if have and main_head.strip() != made_head.strip() \
                and (own_there or (not have[0].get("archived") and
                     _heading_after_id(main_head, made) == _heading_after_id(made_head, made))):
            if block and eid:
                block = [main_head if k == 1 else l for k, l in enumerate(block)]
            else:
                t_op = dict(t_op, block=[main_head if k == 1 else l
                                         for k, l in enumerate(t_op["block"])])
        elif have and main_head.strip() != made_head.strip():
            pre = re.match(r"[A-Z]+", made).group(0)
            new_id = next_id(c_ents0, pre, canon)
            while new_id in avoid:
                new_id = "%s%d" % (pre, int(new_id[len(pre):]) + 1)
            new_head = _rename_heading(made_head, made, new_id)
            entries.append((made, new_id, made_head, new_head))
            if block and eid:
                block = [new_head if k == 1 else l for k, l in enumerate(block)]
                if nid and nid.startswith(eid + "."):
                    new_nid = new_id + nid[len(eid):]
                    if newline:
                        newline = _renumber_note_line(newline, nid, new_nid)
                    nid = new_nid
                eid = new_id
            else:
                t_op = dict(t_op, eid=new_id,
                            block=[new_head if k == 1 else l for k, l in enumerate(t_op["block"])])

    # 1. Earlier stuck notes first, so the new one lands after them, as it was written.
    by_nid, lines_moved = None, False
    for k, dn in enumerate(d_notes):
        if dn["nid"] == own_nid:
            continue                                  # the operation itself, below
        if dn["nid"] in skip:
            continue                                  # its own queued landing carries it
        if kind == "withdraw" and d_eid[k] == eid:
            continue                                  # its deletion note: the op writes it
        if entries and d_eid[k] == entries[0][0]:
            # In the entry being renamed: main's entry of that id is someone else's, so the
            # note must not go there. Its own queued change lands it once the entry is renamed.
            stuck.append({"nid": dn["nid"], "text": dn["text"],
                          "why": "its entry %s lands as %s, and the note is not on main yet"
                                 % (entries[0][0], entries[0][1])})
            continue
        if by_nid is None:
            by_nid = {}
            for c in parse_notes("\n".join(lines)):
                by_nid.setdefault(c["nid"], []).append(c)
        here = by_nid.get(dn["nid"], [])
        same = [c for c in here if c["text"] == dn["text"]]
        acts = not same or (dn["ack"] and not any(c["ack"] for c in same))
        if acts and d_eid[k] in filed:
            if c_live is None:
                c_live = set(e["id"] for e in parse_entries(canon.split("\n"))[0]
                             if not e.get("archived"))
            if d_eid[k] in c_live:
                if not same:
                    stuck.append({"nid": dn["nid"], "text": dn["text"],
                                  "why": "%s is in §99 on this computer but still live on %s, "
                                         "so this note was not put on it"
                                         % (d_eid[k], CANONICAL_REF)})
                continue
        if same:
            if dn["ack"] and not any(c["ack"] for c in same):
                if lines_moved:
                    # Line numbers held in `by_nid` predate a placement: read them again.
                    lines_moved = False
                    by_nid = {}
                    for c in parse_notes("\n".join(lines)):
                        by_nid.setdefault(c["nid"], []).append(c)
                    same = [c for c in by_nid.get(dn["nid"], []) if c["text"] == dn["text"]]
                i = same[0]["line"] - 1
                removed.append(lines[i])
                lines[i] = d_lines[dn["line"] - 1]
                by_nid = None
                carried.append(dn["nid"] + " (ack)")
            continue
        if (dn["nid"], dn["text"]) in landed_before:
            if here:
                skipped.append("%s (an older text of a note that has since been edited on %s)"
                               % (dn["nid"], CANONICAL_REF))
            else:
                stuck.append({"nid": dn["nid"], "text": dn["text"],
                              "why": "it was on %s and has been removed there; it was not put "
                                     "back" % CANONICAL_REF})
            continue
        e = d_eid[k]
        if not e:
            stuck.append({"nid": dn["nid"], "text": dn["text"], "why": "it sits in no entry"})
            continue
        line, new_id = d_lines[dn["line"] - 1], dn["nid"]
        if here:
            new_id = _free_note_id(lines, dn["nid"], avoid)
            line = _renumber_note_line(line, dn["nid"], new_id)
        sib = [j for j in range(len(d_notes)) if d_eid[j] == e]
        pos = sib.index(k)
        why = _place_note_line(lines, e, line,
                               [d_notes[j]["nid"] for j in sib[:pos]],
                               [d_notes[j]["nid"] for j in sib[pos + 1:]],
                               where_text=CANONICAL_REF)  # `lines` is main's text here
        if why:
            by_nid = None                             # `lines` may have changed: read again
            stuck.append({"nid": dn["nid"], "text": dn["text"], "why": why})
            continue
        # The line is on `lines` now. Its note is added to `by_nid` without a parse, so a run of
        # carried notes does not read the document once each; the line numbers already held
        # are stale from here, which only the ack branch above uses (`lines_moved`).
        lines_moved = True
        _placed = parse_notes(line)
        if by_nid is not None and _placed:
            _placed[0]["line"] = None
            by_nid.setdefault(_placed[0]["nid"], []).append(_placed[0])
        else:
            by_nid = None
        carried.append(new_id if new_id == dn["nid"] else "%s (as %s)" % (dn["nid"], new_id))
        avoid.add(new_id)
        if new_id != dn["nid"]:
            renumbered.append((dn["nid"], new_id, dn["text"]))

    if block and eid:
        c_ents, c_secs = parse_entries(lines)
        have = [e for e in c_ents if e["id"] == eid]
        if have:
            if lines[have[0]["line"] - 1].strip() != block[1].strip():
                return {"error": "%s is already a different entry on %s" % (eid, CANONICAL_REF)}
        else:
            at, _t = _section_insert_at(lines, c_secs, op.get("block_kind") or "work",
                                        re.match(r"[A-Z]+", eid).group(0))
            lines[at:at] = list(block)

    # 2. The operation.
    final = nid
    hits = [c for c in parse_notes("\n".join(lines)) if c["nid"] == nid]
    if len(hits) > 1:
        return {"error": "note %s appears %d times on %s - fix that by hand first"
                         % (nid, len(hits), CANONICAL_REF)}
    main_line = lines[hits[0]["line"] - 1] if hits else None
    same_note = bool(hits) and prev is not None \
        and note_without_ack(main_line) == note_without_ack(prev)
    if kind == "today":
        # A §2.0 change: the same change, made on the ref's text (under its new id when step 0
        # renamed the item it adds).
        before = list(lines)
        why = apply_today(lines, t_op or {})
        if why:
            t_eid = (t_op or {}).get("eid") or ""
            c_all = [e for e in parse_entries(lines)[0] if e["id"] == t_eid] if t_eid else []
            if c_all and all(e.get("archived") for e in c_all):
                return {"error": "§2.0 on %s: %s" % (CANONICAL_REF, why),
                        "terminal": {"entry": t_eid, "change": today_change_words(t_op or {}),
                                     "why": "%s is archived on %s, and this change is not on it"
                                            % (t_eid, CANONICAL_REF.split("/", 1)[-1])}}
            return {"error": "§2.0 on %s: %s" % (CANONICAL_REF, why)}
        now = set(lines)
        removed.extend(l for l in before if l.strip() and l not in now)
    elif kind == "withdraw":
        branch = CANONICAL_REF.split("/", 1)[-1]
        if not (hits and same_note):
            return {"error": "instruction %s on %s is not the one deleted here" % (nid, CANONICAL_REF),
                    "plain": ("instruction %s on %s is not the one on this page" % (nid, branch))
                    if hits else ("instruction %s has not reached %s yet" % (nid, branch)),
                    "next": _catch_up_next(eid or nid) if hits else None}
        item = instruction_item(lines, eid) if eid else "no entry for %s" % nid
        if not isinstance(item, tuple):
            return {"error": "%s on %s: %s" % (eid, CANONICAL_REF, item),
                    "plain": "on %s, %s" % (branch, item)}
        if op.get("ins") is not None:
            theirs = set((x["nid"], x["text"]) for x in item[1])
            mine_ins = set(tuple(x) for x in op["ins"])
            extra = sorted(x[0] for x in theirs - mine_ins)
            if extra:
                return {"error": "%s on %s holds instruction %s, which this copy does not, so it "
                                 "was not deleted there" % (eid, CANONICAL_REF, extra[0]),
                        "plain": "%s has an instruction on %s (%s) that this page does not show"
                                 % (branch, eid, ", ".join(extra)),
                        "next": _catch_up_next(eid)}
            lack = sorted(x[0] for x in mine_ins - theirs)
            if lack:
                return {"error": "instruction %s is not on %s's %s, so it was not deleted there"
                                 % (lack[0], CANONICAL_REF, eid),
                        "plain": "instruction %s has not reached %s yet" % (lack[0], branch)}
        before = list(lines)
        got = withdraw_doc_instruction(lines, nid, op.get("who") or "", op.get("when") or "",
                                       seen=op.get("seen"))
        if not isinstance(got, tuple):
            return {"error": "instruction %s could not be moved to §99 on %s" % (nid, CANONICAL_REF),
                    "plain": ("%s could not be moved to §99 on %s: %s" % (eid, branch, got))
                    if isinstance(got, str) else None}
        now = set(lines)
        removed.extend(l for l in before if l.strip() and l not in now)
    elif kind == "retire":
        branch = CANONICAL_REF.split("/", 1)[-1]
        if not newline or not NOTE_LINE_RE.match(newline) or not eid:
            return {"error": "no note line to land for %s" % nid}
        item = instruction_item(lines, eid)
        if not isinstance(item, tuple):
            return {"error": "%s on %s: %s" % (eid, CANONICAL_REF, item),
                    "plain": "on %s, %s" % (branch, item)}
        if item[1]:
            return {"error": "%s on %s holds instruction %s, which this copy does not, so it was "
                             "not deleted there" % (eid, CANONICAL_REF, item[1][0]["nid"]),
                    "plain": "%s has an instruction on %s (%s) that this page does not show"
                             % (branch, eid, ", ".join(x["nid"] for x in item[1])),
                    "next": _catch_up_next(eid)}
        theirs = lines[item[0]["line"] - 1:_entry_end(item[0])]
        if _item_lines(theirs) != _item_lines(op.get("item") or []):
            return {"error": "%s on %s has changed since this copy was read, so it is not the "
                             "item deleted here" % (eid, CANONICAL_REF),
                    "plain": "%s on %s is not the same as %s on this computer, so deleting it "
                             "here could file away work done on it" % (eid, branch, eid),
                    "next": _catch_up_next(eid)}
        if hits:
            # The id is taken there by another note: land the deletion note under the next
            # free one, as an added note would.
            final = _free_note_id(lines, nid, avoid)
            newline = _renumber_note_line(newline, nid, final)
        before = list(lines)
        why = withdraw_instruction_item(lines, eid, op.get("who") or "", newline)
        if why:
            return {"error": "%s could not be moved to §99 on %s: %s" % (eid, CANONICAL_REF, why)}
        now = set(lines)
        removed.extend(l for l in before if l.strip() and l not in now)
    elif kind == "delete":
        if hits and same_note:
            i = hits[0]["line"] - 1
            removed.append(lines[i])
            del lines[i]
            if 0 < i < len(lines) and not lines[i].strip() and not lines[i - 1].strip():
                del lines[i]
        elif hits:
            skipped.append("%s on %s is a different note from the one deleted here, so it was "
                           "left alone" % (nid, CANONICAL_REF))
    elif kind == "ack":
        if not newline or not NOTE_LINE_RE.match(newline):
            return {"error": "no note line to land for %s" % nid}
        if not hits:
            return {"error": "note %s is not on %s, so its acknowledgement cannot land there"
                             % (nid, CANONICAL_REF)}
        if note_without_ack(main_line) != note_without_ack(newline):
            return {"error": "note %s on %s is not the note acknowledged here"
                             % (nid, CANONICAL_REF)}
        if not hits[0].get("ack"):
            i = hits[0]["line"] - 1
            removed.append(lines[i])
            lines[i] = newline
    elif kind in ("add", "edit"):
        if not newline or not NOTE_LINE_RE.match(newline):
            return {"error": "no note line to land for %s" % nid}
        if hits and kind == "edit" and same_note:
            i = hits[0]["line"] - 1
            removed.append(lines[i])
            lines[i] = newline
        elif hits and note_without_ack(main_line) == note_without_ack(newline):
            pass                                      # already there, word for word
        else:
            if hits:
                final = _free_note_id(lines, nid, avoid)
                newline = _renumber_note_line(newline, nid, final)
            if not eid:
                return {"error": "cannot tell which entry note %s belongs to" % nid}
            why = _place_note_line(lines, eid, newline)
            if why:
                return {"error": "note %s: %s on %s" % (nid, why, CANONICAL_REF)}
    else:
        return {"error": "unknown note operation %r" % kind}

    text = "\n".join(lines)
    gone = _lines_lost(canon, text, removed)
    if gone:
        return {"error": "building the landing from %s would still remove %d line(s) that are "
                         "on it - first: %s" % (CANONICAL_REF, len(gone), gone[0].strip()[:80])}
    return {"text": text, "nid": final, "carried": carried, "skipped": skipped,
            "stuck": stuck, "removed": removed, "renumbered": renumbered, "entries": entries}


def _lines_lost(before, after, allowed=()):
    """Non-blank lines of `before` that `after` does not have, other than `allowed`.

    A note line counts as present when the same note is there with or without an ack - acking
    rewrites the line and is not a loss.
    """
    out = set(after.split("\n"))
    out_norm = set(note_without_ack(l) for l in out if NOTE_MARK in l)
    ok = set(allowed)
    return [l for l in before.split("\n")
            if l.strip() and l not in out and l not in ok
            and not (NOTE_MARK in l and NOTE_LINE_RE.match(l)
                     and note_without_ack(l) in out_norm)]


def _lines_once_on_ref(rel, commit, lines):
    """True when one of `lines`, notes aside, was in a past version of `rel` at `commit`."""
    left = set(l for l in lines if not (NOTE_MARK in l and NOTE_LINE_RE.match(l)))
    return bool(left) and any(not left.isdisjoint(t.split("\n"))
                              for t in _past_versions(rel, commit))


def _hash_text(text, rel):
    """`git hash-object -w` for text that is not a file on disk. -> (rc, blob, err).

    Bytes in, not text: a text-mode pipe on Windows turns every newline into CRLF on the way
    in, and the blob would then differ from the same text written by `write_doc`.
    """
    import subprocess as _sp
    p = _sp.run(["git", "-C", str(PROJECTS), "hash-object", "-w", "--stdin", "--path", rel],
                input=text.encode("utf-8"), capture_output=True, timeout=60,
                creationflags=flags())
    return (p.returncode, p.stdout.decode("utf-8", "replace").strip(),
            p.stderr.decode("utf-8", "replace").strip())


def _apply_note_fixes(text, fixes):
    """`text` with each (old_nid, new_nid, note text) renumbering applied to the one note line
    that has that id and that text. A fix that matches no line, or two, changes nothing."""
    for old, new, ntext in fixes or ():
        ids = [n for n in parse_notes(text) if n["nid"] == old and n["text"] == ntext]
        if len(ids) == 1:
            dl = text.split("\n")
            i = ids[0]["line"] - 1
            dl[i] = _renumber_note_line(dl[i], old, new)
            text = "\n".join(dl)
    return text


def _keep_base(text, doc):
    """-> `text`'s blob id, stored or not.
    """
    try:
        _hash_text(text, os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/"))
    except Exception:
        pass                    # the refresh is then refused, as before
    return _text_blob(text)


def _base_but_for_notes(base, rel, commit):
    """A base that is exactly a version is `_version_blobs`' to answer. False when the blob was not
    stored."""
    rc, text, _ = git(["cat-file", "blob", base])
    if rc != 0 or not text:
        return False
    bare = _without_notes(text)
    for v in _past_versions(rel, commit):
        if _without_notes(v) == bare:       # stop here: 80 versions of a big doc take seconds
            return v.rstrip() != text.rstrip()
    return False


def _a2_refusal(cur, landed, rel, commit, chain_base=None):
    chain_ok = bool(chain_base) and (chain_base in _version_blobs(rel, commit)
                                     or _base_but_for_notes(chain_base, rel, commit))
    l_by = defaultdict(list)
    for n in parse_notes(landed):
        l_by[n["nid"]].append(n)
    older = []
    for n in parse_notes(cur):
        there = l_by.get(n["nid"], [])
        same = [x for x in there if x["text"] == n["text"]]
        if same:
            if n["ack"] and not any(x["ack"] for x in same):
                return "the ack on note %s is on this computer only" % n["nid"]
        elif there or chain_ok:
            older.append((n["nid"], n["text"]))
        else:
            return "note %s on this computer is not in what landed" % n["nid"]
    if older:
        known = _notes_on_past_versions(rel, commit, older)
        for pair in older:
            if pair not in known:
                return "note %s on this computer has text that is on no commit" % pair[0]
    if chain_ok:
        return ""
    mine_bare = _without_notes(cur)
    l_set = set(landed.split("\n"))
    extra = [l for l in cur.split("\n") if l.strip() and l not in l_set
             and not (NOTE_MARK in l and NOTE_LINE_RE.match(l))]
    never = set(extra)                      # lines of `extra` no version read so far has had
    for v in _past_versions(rel, commit):
        if _without_notes(v) == mine_bare:
            return ""
        if never:
            never.difference_update(v.split("\n"))
    example = [l for l in extra if l in never] or extra
    c_set = set(cur.split("\n"))
    miss = [l for l in landed.split("\n") if l.strip() and l not in c_set
            and not (NOTE_MARK in l and NOTE_LINE_RE.match(l))]
    return ("this computer's copy, notes aside, matches no version on %s - it "
            "holds an edit that has not landed%s"
            % (CANONICAL_REF,
               (" (for example the line: %s)" % example[0].strip()[:70]) if example
               else " (for example it lacks: %s)" % miss[0].strip()[:70]
               if miss else ""))


def _refresh_disk_after_landing(doc, rel, landed, commit, fixes=(), only_if=None, chain=None,
                                efixes=()):
    """
    The disk copy is replaced only when
      * every note on it is in the landed text by id and text, ack included - or is an OLDER
        text of a note the landed text still has under that id, and that older text was on the
        ref once (so it is in the history, and the note itself is not going anywhere); and
      * the disk copy with its note lines taken out equals, AS A WHOLE TEXT, some version of the
        file at or before `commit`, also with note lines taken out.
    """
    try:
        with _lock(doc):
            try:
                disk = doc.read_text(encoding="utf-8")
            except OSError as ex:
                return False, "could not re-read this computer's copy (%s)" % type(ex).__name__
            cur = disk
            for old, new, head, _new_head in efixes or ():
                cur = _rename_entry(cur, old, new, head)
            cur = _apply_note_fixes(cur, fixes)
            if cur != disk:
                write_for_reader(doc, cur, expect=disk)
            base = None
            if chain is not None:
                try:
                    got = chain()
                except Exception:
                    got = None
                if got and got[0] and got[1] and got[0] in (_text_blob(disk), _text_blob(cur)):
                    base = got[1]
            if only_if is not None and cur.rstrip("\n") != only_if.rstrip("\n"):
                try:
                    waiting = any((j.get("snapshot") or "").rstrip("\n") != only_if.rstrip("\n")
                                  for _p, j, _r in _jobs_for(doc))
                except Exception:
                    waiting = True
                if not waiting:
                    return False, ("this computer's copy was changed after this change was "
                                   "written, by something other than a queued save, so it is "
                                   "left as it is")
                return False, ("later changes on this computer are still waiting to land, and "
                               "the copy is refreshed when the last of them lands")
            if cur.rstrip("\n") == landed.rstrip("\n"):
                return True, ""
        why = _a2_refusal(cur, landed, rel, commit, chain_base=base)
        if why:
            return False, why
        with _lock(doc):
            # removes=True: `_a2_refusal` has just shown that this loses nothing.
            write_doc(doc, landed if landed.endswith("\n") else landed + "\n", expect=cur,
                      removes=True)
        return True, ""
    except DocPathError as ex:
        return False, "this computer's copy changed while it was being refreshed (%s)" % ex


def _cmd_note_list(args, doc):
    """Read notes. `--unseen` keeps only the ones nobody has acknowledged.
    """
    if (args.doc or "").strip().lower() == "all":
        docs = sorted(PROJECTS.glob("ORCHESTRATOR-DECISIONS-*.md"))
    else:
        docs = [doc]

    unseen_only = bool(getattr(args, "unseen", False))
    out, total = [], 0
    for d in docs:
        lines = d.read_text(encoding="utf-8", errors="replace").splitlines()
        notes = parse_notes("\n".join(lines))
        entries, _ = parse_entries(lines)

        if args.id:
            match = [e for e in entries if e["id"] == args.id]
            if not match:
                if len(docs) == 1:
                    _note_fail(args, "no entry with id %s in %s" % (args.id, d.name))
                    return 1
                continue

        for n in notes:
            n["doc"] = d.name
            n["entry"] = _note_entry_id(n, entries) or ""
        if args.id:
            notes = [n for n in notes if n["entry"] == args.id]

        if unseen_only:
            notes = [n for n in notes if not n.get("ack")]
        total += len(notes)
        if notes:
            out.append((d, notes))

    if args.json:
        print(json.dumps({"ok": True, "unseen_only": unseen_only,
                          "docs_examined": len(docs), "count": total,
                          "notes": [n for _d, ns in out for n in ns]}))
        return 0

    label = "unacknowledged note" if unseen_only else "note"
    scope = "all docs" if len(docs) > 1 else docs[0].name
    print("orchdoc note - %s - %d %s(s)" % (scope, total, label))
    if not total:
        print("  examined %d doc(s)%s." % (len(docs), " - nothing unacknowledged"
                                           if unseen_only else " - no notes"))
        return 0
    for d, notes in out:
        slug = d.name.replace("ORCHESTRATOR-DECISIONS-", "").replace(".md", "")
        if len(docs) > 1:
            print("")
            print("  %s" % d.name)
        for n in notes:
            where = n.get("entry") or "?"
            print("  %-5s %-6s %s (%s)" % (n["nid"], where, n["who"], n["when"]))
            print("        " + ("\n" + " " * 8).join(note_display(n).split("\n")))
            if n.get("ack"):
                print("        seen: %s" % n["ack"])
            link = reader_link(d.name, where) if where != "?" else ""
            print("        %s" % link)
            if not n.get("ack"):
                print("        mark seen: orchdoc.py note --doc %s --note %s --ack"
                      % (slug, n["nid"]))
    return 0

def _undo_unlanded_delete(doc, op, built):
    """Main refused a deleted instruction: put this computer's copy back as it was. -> restored?
    """
    branch = CANONICAL_REF.split("/", 1)[-1]
    op["plain"] = built.get("plain") or ("it could not be applied to %s: %s"
                                         % (branch, built.get("error")))
    op["next"] = built.get("next")
    if op.get("pre") is None or op.get("post") is None:
        return False
    try:
        with _lock(doc):
            write_for_reader(doc, op["pre"], expect=op["post"])
    except (DocPathError, OSError, SystemExit):
        return False
    op["restored"] = True
    return True


def _has_origin():
    """Whether the workspace is a git repo with a remote called origin, the one notes land on."""
    import subprocess as _sp
    try:
        return _sp.run(["git", "-C", str(PROJECTS), "remote", "get-url", "origin"],
                       capture_output=True, timeout=30, creationflags=flags()).returncode == 0
    except Exception:
        return False


def _unlanded_delete_words(detail):
    """A deleted instruction that did not reach main, for a reason other than main refusing it,
    in words for the page. -> the dict `_undo_unlanded_delete` reads.

    `detail` is what `land_note` said, or that it raised. A fetch that failed means main was
    never reached, and the page says just that; anything else is rare enough that the lander's
    own words go in brackets, for whoever is asked about it."""
    branch = CANONICAL_REF.split("/", 1)[-1]
    why = re.sub(r"\s+", " ", detail or "no reason given").strip()
    why = re.sub(r"\s*(?:The note|It) is saved locally\.?$", "", why)
    if why.startswith("could not fetch origin"):
        plain = "%s could not be reached" % branch
    else:
        plain = "it could not be put on %s (%s)" % (branch, why)
    return {"error": detail, "plain": plain,
            "next": "Try again in a few minutes. If it fails the same way again, tell an "
                    "orchestrator"}


def _follow_after_note(rel, commit_sha):
    """-> text to add to the detail, or "".

    `commit` moves a clean detached worktree to the commit it landed; `land_note` pushes its own
    commit and did not, so a session in a detached worktree (a lane's) stayed behind main after
    `note` or `ack`. The Reader's `land-job` runs in the main checkout, which `follow_landed`
    never moves, so it is skipped here without a word: only a DETACHED HEAD is followed.

    `follow_landed` makes the safety checks itself (the commit is on the canonical ref, the
    doc's lock, `_fl_keep_fresh`, `--no-overwrite-ignore`). Its printed lines are captured, not
    shown, because `land-job` reads this process's output; a short phrase goes into the detail
    instead. Never raises and never turns a landing into a failure.
    """
    import contextlib as _cl
    import io as _io
    try:
        _rc, _, _ = git(["symbolic-ref", "-q", "HEAD"], cwd=PROJECTS)
        if _rc == 0:
            return ""                       # on a branch: somebody's line of work, never moved
        git(["fetch", "--quiet", "origin"], cwd=PROJECTS)   # 60 s cap inside git()
        _buf = _io.StringIO()
        with _cl.redirect_stdout(_buf):
            _res = follow_landed(PROJECTS, rel, commit_sha, ref=CANONICAL_REF)
        if _res == "moved":
            return " - this worktree was moved to the landed commit"
        _line = (_buf.getvalue().strip().splitlines() or [""])[0][:160]
        return (" - this worktree was not moved: %s" % _line) if _line else ""
    except (Exception, SystemExit) as _e:    # noqa: BLE001 - the note is on the ref already
        return " - this worktree was not moved (%s)" % type(_e).__name__


LAND_NET_TIMEOUT = 60


def _land_fetch_args():
    remote, _, branch = CANONICAL_REF.partition("/")
    args = ["fetch", "--quiet", "--no-auto-maintenance"]
    return args + ([remote, branch] if remote and branch else ["origin"])


def push_refusal_reason(err):
    lines = [l.strip() for l in (err or "").splitlines() if l.strip()]
    if not lines:
        return "no reason"
    said = ([l for l in lines if "BLOCKED" in l or "REFUSED" in l]
            or [l for l in lines if l.startswith("! [")]
            or [l for l in lines if not l.startswith(("error:", "hint:", "To ", "remote:"))])
    return (said[0] if said else lines[-1])[:160]


def land_note(doc, message, removed=(), op=None, mine_text=None, before_push=None, avoid=(),
              skip=(), refresh_if=None, rebuild=False, chain=None, caller=None,
              stale_check=True, onto=None, push=True, was_built=None):
    """Put the human's note on the canonical ref. -> (ok, detail).

    `op` is what `cmd_note` did: {"op": "add"|"edit"|"delete", "nid", "line", "prev", "entry"}.
    On return it also carries `nid_final` when the note landed under a different id, and
    `stuck`: notes on this computer that are still not on the ref, each with the reason. A
    deleted instruction ("withdraw" or "retire") also carries `pre` and `post`, the file before
    and after the delete: if the ref refuses the delete, the file goes back to `pre` and `op`
    gets `restored` and `plain` (see `_undo_unlanded_delete`).
    """
    import subprocess as _sp

    rel = os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")

    def g(a, env=None, timeout=60):
        p = _sp.run(["git", "-C", str(PROJECTS)] + a, capture_output=True, text=True,
                    env=env, timeout=timeout, encoding="utf-8", errors="replace",
                    creationflags=flags())
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()

    def content_fail(why):
        """A failure that the same inputs will hit again."""
        if op is not None:
            op["fail"] = "content"
        return False, why

    if op is not None:
        op.pop("nid_final", None)
        op.pop("eid_final", None)
        op.pop("fail", None)
        op.pop("terminal", None)
        op["stuck"] = []
    message0 = message
    last = "no attempt was made"
    for attempt in range(1, 4):
        message = message0
        if onto:
            pinned = onto
        else:
            rc, _, err = g(_land_fetch_args(), timeout=LAND_NET_TIMEOUT)
            if rc != 0:
                return False, "could not fetch origin (%s)" % (err[:120] or "no reason given")
            rc, pinned, err = g(["rev-parse", "--verify", "%s^{commit}" % CANONICAL_REF])
            if rc != 0 or not pinned:
                return False, "could not resolve %s" % CANONICAL_REF
        # An older copy of this file WARNS and lands: see `_refuse_if_tool_is_stale`.
        _stale = _refuse_if_tool_is_stale(pinned) if attempt == 1 and stale_check else None
        if _stale:
            sys.stderr.write("[orchdoc] warning: %s The note lands anyway.\n"
                             % _stale.replace("\n", " "))

        # Not through `g`: that strips, and this text may become the file.
        _p = _sp.run(["git", "-C", str(PROJECTS), "show", "%s:%s" % (pinned, rel)],
                     capture_output=True, timeout=60, creationflags=flags())
        if _p.returncode != 0:
            return False, "could not read %s:%s (%s)" % (
                CANONICAL_REF, rel, _p.stderr.decode("utf-8", "replace").strip()[:100])
        canon = _p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        built, fixes, efixes, landed_text = None, [], [], canon

        def _refresh(commit_sha, detail):
            try:
                ok, why = _refresh_disk_after_landing(
                    doc, rel, landed_text, commit_sha, () if before_push else fixes,
                    only_if=refresh_if() if refresh_if else None,
                    chain=None if (op or {}).get("stuck") else chain,
                    efixes=() if before_push else efixes)
            except (Exception, SystemExit) as ex:
                # SystemExit too: `_lock` raises it when the doc stays locked, and the note is
                # on the ref by now, so that must read as "landed, not refreshed".
                ok, why = False, "the refresh raised %s" % type(ex).__name__
            detail += _follow_after_note(rel, commit_sha)
            if ok:
                return True, detail
            return True, ("%s - this computer's copy was NOT refreshed to match, because %s"
                          % (detail, why))

        # Already there word for word (a retry, or a note an orchestrator's landing merged in):
        # that is landed, not a failure to build a commit.
        def _with_notes(detail):
            if built and (built["carried"] or built["skipped"] or built.get("entries")):
                bits = []
                for old_e, new_e, _h0, _h1 in built.get("entries") or ():
                    bits.append("landed as %s, because %s already names a different entry on %s"
                                % (new_e, old_e, CANONICAL_REF))
                if built["carried"]:
                    bits.append("also landed %s, stuck on this computer until now"
                                % ", ".join(built["carried"]))
                if built["skipped"]:
                    bits.append("not landed: %s" % "; ".join(built["skipped"]))
                detail += " (" + "; ".join(bits) + ")"
            return detail

        def _done(commit_sha, detail, new):
            """The change is in `commit_sha`.
            """
            if push:
                return _refresh(commit_sha, detail)
            op["staged"] = {"commit": commit_sha, "new": new, "detail": detail,
                            "finish": lambda: _refresh(commit_sha, detail)}
            return True, detail

        if was_built and g(["merge-base", "--is-ancestor", was_built, pinned])[0] == 0:
            return _done(pinned, "already on %s at %s" % (CANONICAL_REF, pinned[:10]), False)

        if mine_text is not None:
            mine = mine_text
        else:
            try:
                mine = doc.read_text(encoding="utf-8", errors="replace")
            except Exception as ex:
                return False, "could not read the working copy (%s)" % type(ex).__name__

        # THE ONE GATE. Line-identity, same unit `cmd_commit`'s gate 1 uses.
        # A DELETE IS A REMOVAL BY DEFINITION, so "nothing may disappear" can never land one.
        # `removed` is exactly the line(s) THIS call took out, so everything else is still
        # protected and a delete can still go.
        allowed = set(l for l in removed if l and l.strip())
        gone = _lines_lost(canon, mine, allowed)
        built, fixes, efixes = None, [], []
        if op is not None:
            op.pop("nid_final", None)
            op.pop("eid_final", None)
        # Which OTHER notes on this computer are not on the ref, and which of those were on it
        # once. The note being saved is left out: it is new, and asking the history about it
        # would read up to 80 versions of the file on every save.
        c_pairs = _note_pairs(canon)
        own_id = (op or {}).get("nid")
        ask = [p for p in _note_pairs(mine) if p not in c_pairs and p[0] != own_id]
        try:
            past = _notes_on_past_versions(rel, pinned, ask) if ask else set()
        except Exception:
            past = set(ask)                   # cannot tell: treat them as landed once (kept off)
        c_ids = set(p[0] for p in c_pairs)
        revived = [p for p in ask if p in past and p[0] not in c_ids]
        skipping = [p for p in ask if p[0] in skip] if skip else []
        undone = (not gone and op and op.get("op") in ("add", "edit", "delete", "ack")
                  and _lines_once_on_ref(rel, pinned, _lines_lost(mine, canon)))
        if gone or ((revived or skipping or rebuild or undone) and op):
            if not op:
                return False, ("landing this copy would REMOVE %d line(s) that are on %s - so "
                               "it holds more than a note. Reconcile it by hand; the note is "
                               "saved locally." % (len(gone), CANONICAL_REF))
            try:
                built = _note_onto_canonical(canon, mine, op, past, avoid=avoid, skip=skip)
            except Exception as ex:
                built = {"error": "the note could not be applied to %s (%s)"
                                  % (CANONICAL_REF, type(ex).__name__)}
            if built.get("error"):
                if op.get("op") in ("withdraw", "retire") and _undo_unlanded_delete(doc, op, built):
                    return content_fail("%s refused the delete, so this computer's copy was put "
                                        "back as it was: %s" % (CANONICAL_REF, built["error"]))
                if built.get("terminal"):
                    op["fail"] = "terminal"
                    op["terminal"] = dict(built["terminal"])
                    return False, ("%s; it can no longer land, so it is not tried again: %s. "
                                   "It is saved on this computer only"
                                   % (built["terminal"]["why"], built["terminal"]["change"]))
                return content_fail("this computer's copy is behind %s and the note could not "
                                    "be moved onto it: %s. The note is saved locally."
                                    % (CANONICAL_REF, built["error"]))
            fixes = list(built["renumbered"])
            efixes = list(built.get("entries") or [])
            for old_e, new_e, _h0, _h1 in efixes:
                op["eid_final"] = new_e
                message = re.sub(r"(?<![\w.])%s(?!\w)" % re.escape(old_e), new_e, message)
            if built["nid"] != op.get("nid"):
                op["nid_final"] = built["nid"]
                message = re.sub(r"(?<![\w.])%s(?!\w)" % re.escape(op["nid"]), built["nid"],
                                 message)
                _m = NOTE_LINE_RE.match(op.get("line") or "")
                if _m and not efixes:
                    # (With an entry renamed, the renaming carries its notes.)
                    fixes.append((op["nid"], built["nid"], _m.group("text").strip()))
            op["stuck"] = list(built["stuck"])
            landed_text = built["text"] if built["text"].endswith("\n") else built["text"] + "\n"
            allowed_lost = set(built["removed"])
            rc, blob, err = _hash_text(landed_text, rel)
        elif mine_text is not None:
            _cr = _carriage_return_refusal(doc, rel, data=mine.encode("utf-8"))
            if _cr:
                _first = _cr.split("\n")[0]
                _name = pathlib.Path(doc).name + " "
                return content_fail("the text to land (the Reader's snapshot, not the file) "
                                    "%s The note is saved locally."
                                    % (_first[len(_name):] if _first.startswith(_name)
                                       else _first))
            landed_text = mine
            allowed_lost = allowed
            rc, blob, err = _hash_text(mine, rel)
        else:
            _cr = _carriage_return_refusal(doc, rel)
            if _cr:
                return content_fail("%s\nThe note is saved locally." % _cr)
            landed_text = mine
            allowed_lost = allowed
            # `--path rel`, as `_hash_text` passes in the branch above: attributes are looked up
            # by the path the blob lands at, not by the absolute path of the file on disk.
            rc, blob, err = g(["hash-object", "-w", "--path", rel, str(doc)])
            if rc == 0 and blob:
                _b = _sp.run(["git", "-C", str(PROJECTS), "cat-file", "-p", blob],
                             capture_output=True, timeout=60, creationflags=flags())
                if _b.returncode == 0:
                    landed_text = _b.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        if rc != 0 or not blob:
            return False, "could not hash the document (%s)" % (err[:100] or "no reason")

        rc, on_ref, _ = g(["rev-parse", "%s:%s" % (pinned, rel)])
        if rc == 0 and on_ref == blob:
            if before_push is not None and (fixes or efixes):
                # Nothing is pushed, but the renumberings must still reach the disk copy and
                # the later queued changes before this one is called landed.
                stop = before_push(fixes, efixes)
                if stop:
                    if op is not None:
                        op["fail"] = stop[0]
                    return False, stop[1]
            return _done(pinned, _with_notes("already on %s at %s"
                                             % (CANONICAL_REF, pinned[:10])), False)

        try:
            idx = temp_index_path("orchdoc-note-%s.index" % os.getpid())
        except OSError as e:
            return False, "could not make the scratch index folder (%s)" % str(e)[:160]
        env = dict(os.environ, GIT_INDEX_FILE=str(idx))
        try:
            if idx.exists():
                idx.unlink()
            for step, a in (("read-tree", ["read-tree", pinned]),
                            ("update-index", ["update-index", "--add", "--cacheinfo",
                                              "100644,%s,%s" % (blob, rel)])):
                rc, _, err = g(a, env)
                why = git_step_error(step, rc, err)
                if why:
                    return False, "could not build the commit: %s" % why
            rc, tree, err = g(["write-tree"], env)
            if rc != 0 or not tree:
                return False, "could not write the tree (%s)" % (err[:100] or "no reason")
        finally:
            try:
                idx.unlink()
            except OSError:
                pass

        _caller = " ".join(str(caller or reader_caller_value()).split())[:120]
        p = _sp.run(["git", "-C", str(PROJECTS), "commit-tree", tree, "-p", pinned],
                    input=("%s\n\n%s: %s\n%s: %s\n" % (message, LANDER_TRAILER, READER_LANDER,
                                                       READER_CALLER_TRAILER, _caller))
                    .encode("utf-8"),
                    capture_output=True, timeout=60, creationflags=flags())
        commit = p.stdout.decode("utf-8", "replace").strip()
        if p.returncode != 0 or not commit:
            return False, "could not build the commit"

        # Touches exactly the one path, or it does not go.
        rc, names, _ = g(["diff", "--name-only", pinned, commit])
        touched = sorted(n for n in names.splitlines() if n.strip())
        if touched != [rel]:
            return content_fail("the commit would touch %s, not just %s"
                                % (touched or "nothing", rel))

        rc, parent, _ = g(["rev-parse", "%s^" % commit])
        _pt = _sp.run(["git", "-C", str(PROJECTS), "show", "%s:%s" % (parent, rel)],
                      capture_output=True, timeout=60, creationflags=flags())
        _bt = _sp.run(["git", "-C", str(PROJECTS), "show", "%s:%s" % (commit, rel)],
                      capture_output=True, timeout=60, creationflags=flags())
        if rc != 0 or parent != pinned or _pt.returncode != 0 or _bt.returncode != 0:
            return False, "could not verify the commit against its parent"
        lost = _lines_lost(_pt.stdout.decode("utf-8", "replace").replace("\r\n", "\n"),
                           _bt.stdout.decode("utf-8", "replace").replace("\r\n", "\n"),
                           allowed_lost)
        if lost:
            return content_fail("the commit would remove %d line(s) that are on its parent - "
                                "first: %s" % (len(lost), lost[0].strip()[:80]))

        if before_push is not None:
            stop = before_push(fixes, efixes)
            if stop:
                if op is not None:
                    op["fail"] = stop[0]
                return False, stop[1]
        if not push:
            return _done(commit, _with_notes(commit[:10]), True)

        branch = CANONICAL_REF.split("/", 1)[-1]
        rc, _, err = g(["push", "origin", "%s:%s" % (commit, branch)], timeout=LAND_NET_TIMEOUT)
        if rc != 0:
            last = push_refusal_reason(err)
            if ("rejected" in err or "fetch first" in err or "non-fast-forward" in err) \
                    and attempt < 3:
                if before_push is not None and (fixes or efixes):
                    # `before_push` has renumbered the queue and the disk copy to match this
                    # attempt, and the next attempt would start from the old ids in memory. The
                    # next `land-job` run reads the renumbered job instead, at once.
                    if op is not None:
                        op["fail"] = "changed"
                    return False, ("%s moved while this change was landing; it is tried again "
                                   "(%s)" % (CANONICAL_REF, last))
                continue                          # main moved: start again from the new tip
            return False, "push refused (%s)" % last
        return _refresh(commit, _with_notes(commit[:10]))
    return False, ("%s moved during each of 3 attempts, so the note was not landed (%s). It is "
                   "saved locally." % (CANONICAL_REF, last))


def _dup_id_refusal(args, doc, eid, n, doing):
    """Refusing a note or a delete on an id `n` entries carry. -> the reason."""
    if not args.json:
        return "id %s appears %d times - fix E-DUPID first" % (eid, n)
    return ("%s is the id of %d entries in this doc, so it is not clear which one you meant. %s "
            "has to give one of them a new id before you can %s"
            % (eid, n, _orchdoc_slug_or_none(doc) or "The orchestrator that owns this doc",
               doing))


