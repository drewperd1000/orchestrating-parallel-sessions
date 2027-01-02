# orchdoc part "note_cmd": lines moved unchanged from orchdoc.py, run there by _include("note_cmd"); not importable alone.


def cmd_note(args):
    if (args.doc or "").strip().lower() == "all":
        if not getattr(args, "list_only", False):
            _note_fail(args, "--doc all is for reading. Name one doc to write a note.")
            return 2
        return _cmd_note_list(args, None)

    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        _note_fail(args, "no such doc: %s" % args.doc)
        return 2

    if getattr(args, "list_only", False):
        return _cmd_note_list(args, doc)

    if getattr(args, "show", None):
        want = args.show.strip()

        def _notes_in(p):
            # Read exactly as `_cmd_note_list` reads, so --show and --list see the same notes.
            return parse_notes("\n".join(
                p.read_text(encoding="utf-8", errors="replace").splitlines()))

        hit = [n for n in _notes_in(doc) if n.get("nid") == want]
        if not hit:
            for root in _picture_roots()[1:]:
                alt = root / doc.name
                if alt.is_file() and alt.resolve() != doc.resolve():
                    hit = [n for n in _notes_in(alt) if n.get("nid") == want]
                    if hit:
                        break
        if not hit:
            sys.stderr.write("no note %s in %s\n" % (want, doc.name))
            return 1
        sys.stdout.flush()
        sys.stdout.buffer.write(note_display(hit[0]).encode("utf-8"))
        sys.stdout.buffer.flush()
        return 0

    if not args.id and not args.note:
        _note_fail(args, "say which entry (--id) or which note (--note)")
        return 2
    if getattr(args, "ack", False):
        return _cmd_note_ack(args, doc)
    if not args.delete and args.text is None:
        _note_fail(args, "--text is required unless --delete")
        return 2
    if args.note and not NOTE_ID_RE.match(args.note):
        _note_fail(args, "a note id looks like D<N>.n<M> (or a legacy n3), not %r" % args.note)
        return 2
    want_kind = (getattr(args, "kind", None) or "").upper() or None
    if want_kind and want_kind not in NOTE_KINDS:
        _note_fail(args, "--kind is one of %s, not %r"
                   % (", ".join(k.lower() for k in NOTE_KINDS), args.kind))
        return 2

    if not args.delete and _orch_note_refusal(
            args, "a new note" if not args.note else "an edit of note %s" % args.note):
        return 1

    who = _orch_caller(args) or args.by or human_name().title()
    when = args.at or _stamp_human()
    _bad_field = note_field_problem(who, when)
    if _bad_field:
        _note_fail(args, _bad_field)
        return 2

    item_level = bool(args.delete and not args.note)
    _what = {"cmd": "note", "id": args.id or "", "note": args.note or "", "text": args.text,
             "delete": bool(args.delete), "kind": want_kind or ""}
    _ref_lines = None
    if args.id and not args.note and not args.delete:
        _rt = _ref_text(os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/"))
        _ref_lines = _rt.split("\n") if _rt is not None else None
    with _lock(doc):
        _seen, _bad = _sent_check(args, doc, _what)
        if _bad:
            _note_fail(args, _bad)
            return 2
        if _seen is not None:
            return _sent_reply(args, _seen)
        # The file byte for byte, so a deleted instruction that main then refuses can be put
        # back exactly as it was (see `_undo_unlanded_delete`). `lines` is what `read_text`
        # gives: universal newlines, then split.
        _raw = doc.read_bytes().decode("utf-8")
        lines = _raw.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        entries, _ = parse_entries(lines)
        existing = parse_notes("\n".join(lines))
        _pre = "\n".join(lines)
        note_id, retire, op_item, op_ins, op_seen = args.note, None, None, None, None

        if args.delete and _orch_caller(args):
            _theirs = [n for n in existing if n["nid"] == args.note]
            _cands = [n for n in existing if n["nid"] == args.note
                      or n["nid"].endswith("." + (args.note or "-"))]
            _list = "; ".join("%s (%s from %s, line %d)" % (n["nid"], n["kind"], n["who"],
                                                          n["line"]) for n in _cands)
            if item_level or not all(_ORCH_CALLER_RE.match(n["who"]) for n in _theirs):
                _orch_note_refusal(args, "a delete of the human's note or instruction%s" % (
                    " (candidates: %s)" % _list if _list else ""))
                return 1
            if len(_cands) > len(_theirs):
                _note_fail(args, "note id %s is ambiguous in %s; name the full id. Candidates: %s"
                           % (args.note, doc.name, _list))
                return 1

        if item_level:
            match = [e for e in entries if e["id"] == args.id]
            if not match:
                _note_fail(args, "no entry with id %s in %s" % (args.id, doc.name))
                return 1
            if len(match) > 1:
                _note_fail(args, _dup_id_refusal(args, doc, args.id, len(match), "delete it"))
                return 1
            item = instruction_item(lines, args.id, entries, existing)
            if not isinstance(item, tuple):
                if not args.json:
                    why = ("%s. --delete with no --note deletes a whole entry only when it is a "
                           "live instruction item, one `instruct` made. To delete one note, name "
                           "it with --note; an entry can hold several" % item)
                elif match[0].get("archived"):
                    why = ("%s is already in §99 on this computer, so there is nothing to delete. "
                           "Reload the page to see it there" % args.id)
                else:
                    why = "%s, so it cannot be deleted whole" % item
                _note_fail(args, why)
                return 2
            if item[1]:
                # Its instructions are still on it, so this is exactly what deleting one of
                # them does: `withdraw_doc_instruction` marks every one of them deleted.
                note_id = item[1][0]["nid"]
            else:
                retire = item[0]

        if note_id:
            hits = [n for n in existing if n["nid"] == note_id]
            if not hits:
                _note_fail(args, "no note %s in %s" % (note_id, doc.name))
                return 1
            if len(hits) > 1:
                _note_fail(args, "note %s appears %d times in %s - fix that by hand first. "
                                 "Candidates: %s"
                           % (note_id, len(hits), doc.name, "; ".join(
                               "line %d (%s from %s)" % (h["line"], h["kind"], h["who"])
                               for h in hits)))
                return 1
            i = hits[0]["line"] - 1
            op_entry = _note_entry_id(hits[0], entries)
            # The line as it was BEFORE this edit or delete: the lander acts on main's note
            # with this id only if main's line is this same note (an id can collide).
            op_prev = lines[i]
            if args.delete and op_entry:
                # Every instruction on the item as this copy has it, so the lander deletes the
                # item on main only when main's item holds exactly these.
                _it = instruction_item(lines, op_entry, entries, existing)
                op_ins = [(x["nid"], x["text"]) for x in _it[1]] if isinstance(_it, tuple) \
                    else None
                op_seen = _seen_by(_it[1]) if isinstance(_it, tuple) else None
            withdrawn = withdraw_doc_instruction(lines, note_id, who, when) \
                if args.delete else None
            if isinstance(withdrawn, str) or (item_level and not isinstance(withdrawn, tuple)):
                _note_fail(args, "instruction %s was NOT deleted: %s"
                           % (note_id, withdrawn if isinstance(withdrawn, str) else
                              "it could not be moved to §99"))
                return 1
            if isinstance(withdrawn, tuple):
                nid, newline = note_id, None
            elif args.delete:
                del lines[i]
                # A note removed from between two blank lines leaves a double gap.
                if 0 < i < len(lines) and not lines[i].strip() and not lines[i - 1].strip():
                    del lines[i]
                nid, newline = note_id, None
            else:
                nid = note_id
                kind = want_kind or hits[0].get("kind") or "NOTE"
                newline = render_note(nid, who, when, args.text, kind)
                lines[i] = newline
        elif retire is not None:
            withdrawn = None
            nid = _free_note_id(lines, "%s.n1" % args.id, avoid={"%s.n1" % args.id})
            newline = render_note(nid, who, when, "%s deleted this instruction on %s."
                                  % (who, when))
            op_entry, op_prev = args.id, None
            # The item as it stood, so the lander can tell whether the ref's copy is this one.
            op_item = lines[retire["line"] - 1:_entry_end(retire)]
            why = withdraw_instruction_item(lines, args.id, who, newline)
            if why:
                _note_fail(args, "%s was NOT deleted: %s" % (args.id, why))
                return 1
        else:
            withdrawn = None
            match = [e for e in entries if e["id"] == args.id]
            if not match:
                _note_fail(args, "no entry with id %s in %s" % (args.id, doc.name))
                return 1
            if len(match) > 1:
                _note_fail(args, _dup_id_refusal(args, doc, args.id, len(match),
                                                 "put a note on it"))
                return 1
            nid = next_note_id(lines, args.id)
            if _ref_lines is not None:
                _rn = next_note_id(_ref_lines, args.id)
                if int(_rn.split(".", 1)[1][1:]) > int(nid.split(".", 1)[1][1:]):
                    nid = _rn
            op_entry, op_prev = args.id, None
            kind = want_kind or "NOTE"
            newline = render_note(nid, who, when, args.text, kind)
            at, stacks = note_slot(lines, match[0])
            # A trailing blank keeps the note from being absorbed into the paragraph below it
            # by a markdown renderer that continues a blockquote across a non-blank line.
            block = [newline] if stacks else [newline, ""]
            lines[at:at] = block

        if not args.delete and newline and not isinstance(withdrawn, tuple) \
                and retire is None and _note_by_agent(who) and _write_guard_refuses(
                    doc, _pre + "\n", "\n".join(lines) + "\n", "note",
                    fail=lambda _m: _note_fail(args, _m)):
            return 1

        _post = "\n".join(lines) + "\n"
        _op = {"op": "delete" if args.delete else ("edit" if args.note else "add"),
               "nid": nid, "line": newline, "entry": op_entry, "prev": op_prev}
        _subject = "%s %s on %s (%s)" % (
            "Deleted" if (isinstance(withdrawn, tuple) or args.delete)
            else ("Edited" if args.note else "Added"), nid, doc.name, sanitize_field(who, 40))
        # `pre` and `post`: the file before and after this delete, so the lander can put it
        # back if main refuses the delete (`_undo_unlanded_delete`).
        if isinstance(withdrawn, tuple):
            _op.update(op="withdraw", who=who, when=when, ins=op_ins, seen=op_seen, pre=_raw,
                       post=_post)
        elif retire is not None:
            _op.update(op="retire", who=who, when=when, item=op_item, pre=_raw, post=_post)
            # Not "Deleted <nid>": the note with that id was ADDED, and the subject would say
            # the opposite. The Orchdoc-Lander trailer is what marks it as a Reader landing.
            _subject = "Deleted instruction %s on %s (%s)" % (args.id, doc.name,
                                                             sanitize_field(who, 40))
        _new_set = set(_post.split("\n"))
        _queued = []
        if _op["op"] in ("withdraw", "retire") and not getattr(args, "no_land", False):
            _queued = [j for _p, j, _r in _jobs_for(doc)]
            _held = [j for j in _queued if (j.get("op") or {}).get("entry") == _op["entry"]]
            if _held:
                _note_fail(args, "%s has a change that has not reached %s yet (%s), so it cannot "
                                 "be deleted until that change has landed. Nothing was deleted. "
                                 "Try again once the page shows it landed"
                           % (_op["entry"], CANONICAL_REF.split("/", 1)[-1],
                              _held[0].get("message") or "a queued change"))
                return 1
        _job = _queue_job(
            args, doc, _subject,
            [l for l in _pre.split("\n") if l.strip() and l not in _new_set], _op, _post,
            pre=_raw)
        try:
            write_for_reader(doc, _post)
        except BaseException:
            _drop_job(_job, doc)
            raise
        _sent = _sent_record(args, doc, _what, {
            "ok": True, "nid": nid, "doc": doc.name, "id": args.id or "",
            "action": ("deleted" if (isinstance(withdrawn, tuple) or args.delete)
                       else "edited" if args.note else "added"),
            "queued": _job.stem if _job is not None else None})

        _back = doc.read_text(encoding="utf-8", errors="replace")
        # What this call took OUT, so the lander can allow exactly that and nothing else.
        _now = set(_back.split("\n"))
        _removed_lines = [l for l in _pre.split("\n") if l.strip() and l not in _now]
        after = parse_notes(_back)
        got = [n for n in after if n["nid"] == nid]
        _why = None
        if isinstance(withdrawn, tuple):
            _ents = parse_entries(_back.split("\n"))[0]
            _ins = set(x[0] for x in (op_ins or [])) | {nid}
            if not (len(got) == 1 and any(n["nid"] == withdrawn[1] for n in after)
                    and all(n["ack"] for n in after if n["nid"] in _ins)
                    and not any(e["id"] == withdrawn[0] and not e.get("archived")
                                for e in _ents)):
                _why = "instruction %s was NOT moved to §99 as written" % nid
            verb, shown = "DELETED", ""
        elif retire is not None:
            _ents = parse_entries(_back.split("\n"))[0]
            _home = [e for e in _ents if e["id"] == args.id and e.get("archived")
                     and WITHDRAWN_LABEL in e["title"] and len(got) == 1
                     and e["line"] <= got[0]["line"] < e["line"] + len(e["body"].splitlines())]
            if not _home or any(e["id"] == args.id and not e.get("archived") for e in _ents):
                _why = "%s was NOT moved to §99 as written" % args.id
            verb, shown = "DELETED", ""
        elif args.delete:
            if got:
                _why = "note %s is STILL in %s after the delete" % (nid, doc.name)
            verb, shown = "DELETED", ""
        elif not got:
            _why = "note %s is NOT in %s after the write - it did NOT take" % (nid, doc.name)
        else:
            verb, shown = ("EDITED" if args.note else "ADDED"), got[0]["text"]
            kind = got[0].get("kind") or "NOTE"
        if _why:
            _drop_job(_job, doc)
            _sent_drop(_sent)
            _note_fail(args, _why + _undo_failed_write(doc, _raw, _post))
            return 1

    landed, land_detail, stuck = (False, "not attempted", [])
    if _job is not None:
        landed, land_detail = None, QUEUED_DETAIL % CANONICAL_REF
    elif not getattr(args, "no_land", False):
        # The queued changes this copy holds stay out of the delete (see `_queued` above).
        _skip, _avoid = set(), set()
        for _j in _queued:
            _s = _j.get("snapshot") or ""
            _skip.add((_j.get("op") or {}).get("nid"))
            _avoid |= set(n["nid"] for n in parse_notes(_s))
            _avoid |= set(e["id"] for e in parse_entries(_s.split("\n"))[0])
        _skip.discard(None)
        _skip.discard(nid)
        try:
            landed, land_detail = land_note(
                doc, _subject, removed=_removed_lines, op=_op, mine_text=_post,
                rebuild=bool(_queued), skip=_skip, avoid=_avoid,
                chain=lambda: (_text_blob(_post), _keep_base(_raw, doc)))
        except Exception as _ex:
            landed, land_detail = False, "the lander raised %s" % type(_ex).__name__
        if _op.get("op") == "delete":
            _op.update(pre=_raw, post=_post)
        if (not landed and _op.get("op") in ("withdraw", "retire", "delete")
                and not _op.get("restored") and _has_origin()):
            _undo_unlanded_delete(doc, _op, _unlanded_delete_words(land_detail))
        if _op.get("restored"):
            _sent_drop(_sent)
            _eid = withdrawn[0] if isinstance(withdrawn, tuple) else (args.id or nid)
            _next = _op.get("next")
            if args.json:
                print(json.dumps({"ok": False, "restored": True, "landed": False,
                                  "land_detail": land_detail, "doc": doc.name, "id": _eid,
                                  "error": "%s. Nothing was deleted, on this computer or on %s%s"
                                           % (_op.get("plain"),
                                              CANONICAL_REF.split("/", 1)[-1],
                                              (". " + _next) if _next else "")}))
            else:
                print("[REFUSE] %s was NOT deleted: %s. This computer's copy is back as it was."
                      % (_eid, _op.get("plain")), file=sys.stderr)
                if _next:
                    print("  %s." % _next, file=sys.stderr)
                print("  Reason given by the lander: %s" % land_detail, file=sys.stderr)
            return 1
        if _op.get("nid_final"):
            # The id was taken on the canonical ref, so the note landed under the next free
            # one and this copy was renumbered to match. Report the id it actually has.
            nid = _op["nid_final"]
        # Notes on this computer that are still not on the canonical ref, and why - shown by
        # the Reader even when THIS note landed, so a stuck one is never silent.
        stuck = list(_op.get("stuck") or [])
        after = parse_notes(doc.read_text(encoding="utf-8"))

    _reply = {"ok": True, "action": verb.lower(), "nid": nid,
              "landed": landed, "land_detail": land_detail, "stuck": stuck,
              "queued": _job.stem if _job is not None else None,
              "doc": doc.name, "id": args.id or "",
              "kind": ("" if args.delete else kind),
              "who": who, "when": when, "text": shown,
              "notes": [n for n in after]}
    _sent_update(_sent, _reply)
    if args.json:
        print(json.dumps(_reply))
        return 0
    print("[%s %s] %s in %s%s"
          % (("INSTRUCTION" if item_level else "NOTE" if args.delete else kind), verb,
             args.id if item_level else nid, doc.name,
             "" if landed or landed is None else
             ("  \u26a0\ufe0f NOT ON %s: %s" % (CANONICAL_REF, land_detail))))
    if shown:
        print("  %s (%s): %s" % (who, when, shown[:100]))
    if item_level:
        print("  Kept for the record in \u00a799 as \"%s\"; note %s says %s deleted it."
              % (WITHDRAWN_LABEL, withdrawn[1] if isinstance(withdrawn, tuple) else nid, who))
    print()
    if landed is None:
        print("  %s (job %s)." % (land_detail[:1].upper() + land_detail[1:], _job.stem))
    elif landed:
        print("  It is on %s (%s), so every session sees it wherever they read from -"
              % (CANONICAL_REF, land_detail))
        print("  including an orchestrator working in a worktree.")
    else:
        print("  \u26a0\ufe0f IT IS IN THIS COPY ONLY, so a session reading %s will NOT see it."
              % CANONICAL_REF)
        print("  Reason: %s" % land_detail)
        print("  Land it once that is resolved:")
        print("    python <scripts>/orchdoc.py commit --doc %s -m \"...\"" % doc.name)
    return 0


