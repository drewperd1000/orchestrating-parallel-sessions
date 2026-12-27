# orchdoc part "landjob": lines moved unchanged from orchdoc.py, run there by _include("landjob"); not importable alone.


def cmd_land_job(args):
    """`reader_landing.py` runs this.
"""
    def out(**kw):
        res = {"ok": True, "job": Path(args.job).name, "landed": False, "land_detail": "",
               "fail": None, "stuck": [], "nid_final": None, "eid_final": None, "gone": False}
        res.update(kw)
        print(json.dumps(res))
        return 0

    qdir = reader_landing_dir()
    kept = False
    try:
        path = Path(args.job).resolve()
        kept = path.parent == reader_failed_dir().resolve()
        inside = kept or path.parent == qdir.resolve()
    except OSError:
        inside = False
    if not inside or not JOB_NAME_RE.match(path.name):
        print(json.dumps({"ok": False, "error": "%s is not a job in this workspace's landing "
                                                "queue (%s)" % (args.job, qdir)}))
        return 2
    raw = _job_bytes(path)
    if raw is None:
        return out(gone=True, land_detail="it is no longer queued")
    try:
        job = json.loads(raw.decode("utf-8"))
        if not isinstance(job, dict) or job.get("v") != 1:
            raise ValueError("unknown queue entry format")
        doc = _confine(Path(PROJECTS) / job["doc"])
        snapshot = job["snapshot"]
        if not isinstance(snapshot, str) or not isinstance(job.get("op"), dict) \
                or not isinstance(job.get("message"), str):
            raise ValueError("a field is missing")
    except Exception as ex:
        return out(fail="content", land_detail="the queue entry could not be read (%s: %s)"
                   % (type(ex).__name__, str(ex)[:120]))
    if not doc.exists():
        return out(fail="content", land_detail="%s is no longer on this computer" % job["doc"])

    state = {"raw": raw, "snapshot": snapshot}
    own = job["op"].get("nid")
    seq = int(job.get("seq") or 0)

    def pat(nid):
        return r"(?<![\w.])%s(?!\w)" % re.escape(nid)

    def _ids(o):
        t = o.get("today") if isinstance(o.get("today"), dict) else {}
        return {"nid": o.get("nid") or "", "entry": o.get("entry") or t.get("eid") or ""}

    def _keep_was(j, before):
        """A queued change keeps the ids it was saved under: the page knows it by them."""
        w = j.get("was") if isinstance(j.get("was"), dict) else {}
        j["was"] = {"nid": w.get("nid") or before["nid"],
                    "entry": w.get("entry") or before["entry"]}

    def before_push(fixes, efixes=()):
        """Under the doc's lock: is this still the queued change? Then apply `efixes` (the entry
        this change creates, landing under a new id) and `fixes` (renumbered notes)."""
        with _lock(doc):
            if _job_bytes(path) != state["raw"]:
                return ("changed", "this change's entry in the landing queue changed while it "
                                   "was landing")
            if not fixes and not efixes:
                return None
            queued = [(p, j) for p, j, _r in _jobs_for(doc) if p.name != path.name]
            if any(int(j.get("seq") or 0) < seq for _p, j in queued):
                return ("content", "an earlier change to %s is still waiting to land, and this "
                                   "one would land %s, so it waits for that one"
                        % (doc.name, ("entry %s as %s" % (efixes[0][0], efixes[0][1])) if efixes
                           else ("note %s as %s" % (fixes[0][0], fixes[0][1]))))
            disk0 = doc.read_text(encoding="utf-8")
            used = set(n["nid"] for n in parse_notes(disk0))
            e_used = set(e["id"] for e in parse_entries(disk0.split("\n"))[0])
            for _p, j in queued:
                used |= set(n["nid"] for n in parse_notes(j.get("snapshot") or ""))
                e_used |= set(e["id"] for e in
                              parse_entries((j.get("snapshot") or "").split("\n"))[0])
            for old, new, _h0, _h1 in efixes:
                if new in e_used:
                    return ("changed", "entry id %s was given to another entry on this computer "
                                       "while this change was landing" % new)
            for old, new, _t in fixes:
                if new in used:
                    return ("changed", "note id %s was given to another note on this computer "
                                       "while this change was landing" % new)
                if old != own and any((j.get("op") or {}).get("nid") == old for _p, j in queued):
                    return ("changed", "a later change acts on note %s, which this landing "
                                       "would renumber" % old)
            disk, snap = disk0, state["snapshot"]
            later = [(p, json.loads(json.dumps(j))) for p, j in queued]
            mine = json.loads(json.dumps(job))
            for old, new, head, _nh in efixes:
                # The entry this change creates, renamed wherever it is: in this change's text
                # and operation, in the copy on disk, and in each later change - whose own
                # operation on it (a note added to it, a §2.0 tick) follows it to its new id.
                snap = _rename_entry(snap, old, new, head)
                disk = _rename_entry(disk, old, new, head)
                b = _ids(mine["op"])
                if _rename_op(mine["op"], old, new):
                    _keep_was(mine, b)
                mine["message"] = re.sub(pat(old), new, mine["message"])
                for _p, j in later:
                    j["snapshot"] = _rename_entry(j.get("snapshot") or "", old, new, head)
                    jo = j.get("op") if isinstance(j.get("op"), dict) else None
                    if jo is not None:
                        b = _ids(jo)
                        if _rename_op(jo, old, new):
                            _keep_was(j, b)
                            j["message"] = re.sub(pat(old), new, j.get("message") or "")
            for old, new, text in fixes:
                snap = _apply_note_fixes(snap, [(old, new, text)])
                if old != own:
                    # A note this change carried: rename it wherever it is, by id and text.
                    for _p, j in later:
                        j["snapshot"] = _apply_note_fixes(j.get("snapshot") or "",
                                                          [(old, new, text)])
                    disk = _apply_note_fixes(disk, [(old, new, text)])
                    continue
                # This change's own note: its operation and its commit subject...
                mo = mine["op"]
                b = _ids(mo)
                mo["nid"] = new
                if mo.get("line"):
                    mo["line"] = _renumber_note_line(mo["line"], old, new)
                _keep_was(mine, b)
                mine["message"] = re.sub(pat(old), new, mine["message"])
                # ...then each later change, oldest first, while the note is still there: an
                # edit or delete of THIS note (same line before it, ack aside) is renamed, and
                # the note is renamed in each later text as it stood after that change.
                cur, here = job["op"].get("line") or "", True
                for _p, j in later:
                    jo = j.get("op") or {}
                    if here and jo.get("nid") == old and jo.get("prev") \
                            and note_without_ack(jo["prev"]) == note_without_ack(cur):
                        nxt = jo.get("line") or cur
                        b = _ids(jo)
                        jo["nid"] = new
                        jo["prev"] = _renumber_note_line(jo["prev"], old, new)
                        if jo.get("line"):
                            jo["line"] = _renumber_note_line(jo["line"], old, new)
                        _keep_was(j, b)
                        j["message"] = re.sub(pat(old), new, j.get("message") or "")
                        if jo.get("op") == "edit":
                            cur = nxt
                        elif jo.get("op") == "delete":
                            here = False
                    if here:
                        j["snapshot"] = _apply_note_fixes(j.get("snapshot") or "",
                                                          [(old, new, _note_text(cur))])
                if here:
                    disk = _apply_note_fixes(disk, [(old, new, _note_text(cur))])
            if disk != disk0:
                write_doc(doc, disk, expect=disk0)
                # The copy is still the Reader's own last write, renamed: the run goes on.
                tip = _tip_read(doc)
                if tip and tip.get("tip") == _text_blob(disk0):
                    tip["tip"] = _text_blob(disk)
                    _tip_write(doc, tip)
            for (p, j), (_p0, j0) in zip(later, queued):
                if j != j0:
                    _job_write(p, j)
            mine["snapshot"] = snap
            state["raw"] = _job_write(path, mine)
            state["snapshot"] = snap
        return None

    def chain():
        """(tip, base) of the Reader's run of writes to this doc, once this change is the last
        of them still queued; else None (see `_tip_note`). Called under the doc's lock."""
        if any(p.name != path.name for p, _j, _r in _jobs_for(doc)):
            return None
        rec = _tip_read(doc)
        if not rec or path.name not in (rec.get("jobs") or []):
            return None
        return rec.get("tip"), rec.get("base")

    others = [(p, j) for p, j, _r in _jobs_for(doc) if p.name != path.name]
    avoid = set()
    try:
        _disk = doc.read_text(encoding="utf-8")
        avoid |= set(n["nid"] for n in parse_notes(_disk))
        avoid |= set(e["id"] for e in parse_entries(_disk.split("\n"))[0])
    except OSError:
        pass
    for _p, j in others:
        avoid |= set(n["nid"] for n in parse_notes(j.get("snapshot") or ""))
        avoid |= set(e["id"] for e in parse_entries((j.get("snapshot") or "").split("\n"))[0])
    skip = set(filter(None, ((j.get("op") or {}).get("nid") for _p, j in others)))
    skip.discard(own)
    # An earlier change to this doc still queued (the worker lets a later one past a change it
    # has parked) is in this snapshot too: build from main, never land the snapshot whole.
    rebuild = any(int(j.get("seq") or 0) < seq for _p, j in others)

    op = json.loads(json.dumps(job["op"]))            # land_note writes into it
    try:
        landed, detail = land_note(doc, job["message"], removed=job.get("removed") or [], op=op,
                                   mine_text=snapshot, before_push=before_push, avoid=avoid,
                                   skip=skip, refresh_if=lambda: state["snapshot"],
                                   rebuild=rebuild, chain=chain,
                                   caller=job.get("caller") or READER_CALLER_UNKNOWN,
                                   stale_check=False)
        fail = None if landed else (op.get("fail") or "transient")
    except SystemExit as ex:                          # `_lock` gives up with SystemExit
        landed, fail = False, "transient"
        detail = "the doc stayed locked (%s)" % (str(ex)[:160] or "no reason given")
    except Exception as ex:
        landed, fail = False, "transient"
        detail = "the lander raised %s (%s)" % (type(ex).__name__, str(ex)[:160])
    if (not landed and not op.get("restored") and op.get("op") in ("withdraw", "retire")
            and "is still waiting to land" not in str(detail)
            and (fail == "content" or str(detail).startswith("push refused"))):
        try:
            _undo_unlanded_delete(doc, op, _unlanded_delete_words(detail))
        except Exception:
            pass
    if not landed and op.get("restored"):
        try:
            _job_unlink(path)
        except OSError:
            pass
        return out(ok=False, restored=True, gone=True, land_detail=detail,
                   stuck=list(op.get("stuck") or []),
                   error="%s. Nothing was deleted, on this computer or on %s"
                         % (op.get("plain") or detail, CANONICAL_REF.split("/", 1)[-1]))
    if not landed and fail == "terminal":
        term = dict(op.get("terminal") or {})
        try:
            rec = dict(job, failed={"at": _now_iso(), "why": detail, "entry": term.get("entry"),
                                    "change": term.get("change")})
            _job_write(reader_failed_dir() / path.name, rec)
            if not kept:         # a kept job IS that file: it stays
                _job_unlink(path)
        except OSError as ex:
            return out(fail="content", land_detail="%s (its queue entry could not be moved to "
                                                   "%s: %s)" % (detail, READER_FAILED_REL,
                                                                type(ex).__name__))
        return out(ok=False, terminal=True, gone=True, land_detail=detail, fail="terminal",
                   entry=term.get("entry") or "", change=term.get("change") or "",
                   stuck=list(op.get("stuck") or []),
                   error="Not on %s: %s; it can no longer land there (%s). It is kept in %s/%s"
                         % (CANONICAL_REF.split("/", 1)[-1], term.get("change") or "a change",
                            term.get("why") or detail, READER_FAILED_REL, path.name))
    if landed and str(detail).startswith("already on "):
        try:
            _job_write(reader_sent_dir() / path.name,
                       {"v": 1, "job": path.name, "doc": job.get("doc"), "op": job.get("op"),
                        "message": job.get("message"), "at": _now_iso(),
                        "reason": "already applied: %s" % detail})
        except OSError:
            pass
    if landed:
        try:
            _job_unlink(path)
        except OSError as ex:
            detail += ("; its queue entry could not be deleted (%s), and the next run finds it "
                       "already landed" % type(ex).__name__)
    return out(landed=bool(landed), land_detail=detail, fail=fail,
               stuck=list(op.get("stuck") or []), nid_final=op.get("nid_final"),
               eid_final=op.get("eid_final"))


def _cmd_note_ack(args, doc):
    """Mark ONE instruction as SEEN.
"""
    if not args.note or not NOTE_ID_RE.match(args.note or ""):
        _note_fail(args, "--ack needs --note n<N> - it acknowledges one instruction")
        return 2
    m = re.search(r"ORCHESTRATOR-DECISIONS-(o\d+)", doc.name)
    who = m.group(1) if m else "orchestrator"
    when = _stamp_human()

    with _lock(doc):
        _orig = doc.read_bytes().decode("utf-8")
        lines = _orig.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        hits = [n for n in parse_notes("\n".join(lines)) if n["nid"] == args.note]
        if not hits:
            _note_fail(args, "no note %s in %s" % (args.note, doc.name))
            return 1
        if len(hits) > 1:
            _note_fail(args, "note %s appears %d times in %s - fix that by hand first"
                       % (args.note, len(hits), doc.name))
            return 1
        n = hits[0]
        if n.get("ack"):
            if args.json:
                print(json.dumps({"ok": True, "action": "already-acked",
                                  "nid": n["nid"], "doc": doc.name, "ack": n["ack"]}))
            else:
                print("[INSTRUCTION already acknowledged] %s in %s - %s"
                      % (n["nid"], doc.name, n["ack"]))
            return 0
        lines[n["line"] - 1] = render_note(n["nid"], n["who"], n["when"], n["text"],
                                           n.get("kind") or "NOTE", (who, when), stored=True,
                                           enc=n.get("enc"))
        _new = "\n".join(lines) + "\n"
        write_doc(doc, _new)

        after = [x for x in parse_notes(doc.read_text(encoding="utf-8"))
                 if x["nid"] == args.note]
        if not after or not after[0].get("ack"):
            _note_fail(args, ("%s is still unacknowledged in %s after the write - it did NOT "
                              "take" % (args.note, doc.name))
                       + _undo_failed_write(doc, _orig, _new))
            return 1
        try:
            _eid = _note_entry_id(n, parse_entries(lines)[0])
        except Exception:
            _eid = None                               # the ack op does not need it
        _op = {"op": "ack", "nid": args.note, "line": lines[n["line"] - 1],
               "prev": _orig.replace("\r\n", "\n").replace("\r", "\n").splitlines()[n["line"] - 1],
               "entry": _eid}
    landed, land_detail = None, None
    if not getattr(args, "no_land", False) and _in_main_worktree(doc.parent) and _has_origin():
        _skip, _avoid = set(), set()
        for _p, _j, _r in _jobs_for(doc):
            _s = _j.get("snapshot") or ""
            _skip.add((_j.get("op") or {}).get("nid"))
            _avoid |= set(x["nid"] for x in parse_notes(_s))
            _avoid |= set(e["id"] for e in parse_entries(_s.split("\n"))[0])
        _skip.discard(None)
        _skip.discard(args.note)
        try:
            landed, land_detail = land_note(
                doc, "Acknowledged %s on %s (%s)" % (args.note, doc.name, who), op=_op,
                mine_text=_new, rebuild=True, skip=_skip, avoid=_avoid,
                chain=lambda: (_text_blob(_new), _text_blob(_orig)))
        except Exception as _ex:
            landed, land_detail = False, "the lander raised %s" % type(_ex).__name__
    if args.json:
        print(json.dumps({"ok": True, "action": "acked", "nid": args.note,
                          "doc": doc.name, "ack": after[0]["ack"],
                          "text": after[0]["text"], "landed": landed,
                          "land_detail": land_detail}))
        return 0
    print("[INSTRUCTION acknowledged] %s in %s by %s" % (args.note, doc.name, who))
    if landed is not None:
        print("  %s %s" % ("[landed]" if landed else "[NOT landed]", land_detail))
    try:
        _st, _n, _ = (("landed", 0, None) if landed
                      else behind_canonical(doc.parent, fetch=False))
    except Exception:
        _st, _n = "unknown", 0
    if _st == "behind":
        print("\n  \u26a0\ufe0f THIS ACK WILL NOT SURVIVE A LANDING FROM ANOTHER TREE.",
              file=sys.stderr)
        print("     %s is %d commit(s) behind %s, so `commit` from here would be REFUSED"
              % (doc.parent, _n, CANONICAL_REF), file=sys.stderr)
        print("     as stale - which means this marker cannot travel with a commit made here.",
              file=sys.stderr)
        print("     A `git reset --hard` in the worktree you land from will erase it, and the",
              file=sys.stderr)
        print("     only symptom is the note reappearing as unacknowledged.\n", file=sys.stderr)
        print("     DO THIS: ack in the tree you will LAND from, so the marker and the prose",
              file=sys.stderr)
        print("     travel in one commit.\n", file=sys.stderr)
    print("  %s" % after[0]["text"][:120])
    print()
    print("  Acknowledged means SEEN, not done. What you do about it goes in the entry.")
    if not landed:
        print("  Land it with:")
        print("    python <scripts>/orchdoc.py commit --doc %s -m \"...\"" % doc.name)
    return 0


def _in_main_worktree(path):
    """False when git cannot tell, so an ack there is not landed, as before.
    """
    try:
        p = subprocess.run(["git", "-C", str(path), "rev-parse", "--path-format=absolute",
                            "--git-dir", "--git-common-dir"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, creationflags=flags())
        dirs = (p.stdout or "").split("\n")
        if p.returncode != 0 or len(dirs) < 2 or not dirs[0].strip():
            return False
        return (os.path.normcase(os.path.realpath(dirs[0].strip()))
                == os.path.normcase(os.path.realpath(dirs[1].strip())))
    except Exception:
        return False


def _note_fail(args, why):
    """One refusal path, in both shapes. The browser needs JSON; a terminal needs a sentence.
    """
    if getattr(args, "json", False):
        print(json.dumps({"ok": False, "error": why}))
    else:
        print("[REFUSE] %s" % why, file=sys.stderr)


def _stamp_human():
    """
    Deliberately not the ISO stamp `restamp` writes: an attestation is a machine-comparable
    record and a note is a sentence somebody wrote on a Tuesday afternoon.
    """
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M")
