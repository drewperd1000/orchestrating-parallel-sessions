# orchdoc part "commit": lines moved unchanged from orchdoc.py, run there by _include("commit"); not importable alone.


def _dry_key(p):
    return os.path.normcase(os.path.abspath(str(p)))


class _DryRunDoc(type(pathlib.Path())):
    """
    A dry run of `commit` computes the meta refresh and the auto-archive without writing the
    doc, and `cold-verify` judges a doc before and after a move. The gates after them read the
    doc through many helpers, each with its own `read_text`. The command passes this object as
    the doc, so those helpers read the text being judged and nothing else in the process does:
    a plain path to the same file still reads the file. `read_bytes`, `open` and `stat` see the
    file here too. A helper that needs a path uses `_doc_path(doc)`; `Path(str(doc))` would
    read the file.
    """
    dry_text = None

    def read_text(self, *a, **kw):
        return super().read_text(*a, **kw) if self.dry_text is None else self.dry_text

    def resolve(self, *a, **kw):
        p = type(self)(str(super().resolve(*a, **kw)))
        p.dry_text = self.dry_text
        return p


class _GateClock:
    """One line on stderr as each stage of `commit` starts and ends, with its elapsed seconds."""

    def __init__(self):
        self.label = None
        self.began = 0.0
        self.run_began = time.time()

    def _close(self):
        if self.label:
            print("  [time] %s: done in %.1fs" % (self.label, time.time() - self.began),
                  file=sys.stderr, flush=True)
            self.label = None

    def mark(self, label):
        self._close()
        self.label = label
        self.began = time.time()
        print("  [time] %s: start (%.1fs into the run)" % (label, self.began - self.run_began),
              file=sys.stderr, flush=True)

    def end(self):
        self._close()


_GATES = _GateClock()


MAX_PUSHES = 20
#: ...and how many pushes in a row may fail while main stands still. That is no race, so it is
#: not worth 20 tries.
MAX_STILL_PUSHES = 5
#: The random wait, in seconds, after a failed push, so two landings do not race in step.
PUSH_WAIT_S = (0.2, 1.5)


def _times_the_gates(fn):
    """Decorator: a fresh `_GATES` clock for the run, and its last stage closed on every return."""
    import functools as _ft

    @_ft.wraps(fn)
    def _timed(*a, **kw):
        global _GATES
        _GATES = _GateClock()
        try:
            return fn(*a, **kw)
        finally:
            _GATES.end()
    return _timed


# The override stamps the running `commit` wrote to disk: {_dry_key(doc): (doc, [line, ...])}.
_RUN_STAMPS = {}


def _takes_back_its_stamps(fn):
    """
    The stamp says a gate was overridden for a landing. Left in the copy by a refused run, it
    landed with the next one, which had overridden nothing, and each retry added another. A run
    that cannot tell whether its push reached the ref clears `_RUN_STAMPS`, so its stamp stays."""
    import functools as _ft

    @_ft.wraps(fn)
    def _run(*a, **kw):
        _RUN_STAMPS.clear()
        rc = fn(*a, **kw)
        if rc:
            for doc, stamps in list(_RUN_STAMPS.values()):
                _drop_stamps(doc, stamps)
        _RUN_STAMPS.clear()
        return rc
    return _run


def _drop_stamps(doc, stamps):
    """Take exactly `stamps` back out of the copy on disk, each with the blank line written above
    it. Never raises: a stamp that stays is what happened before."""
    try:
        with _lock(doc):
            txt = new = doc.read_text(encoding="utf-8")
            for s in stamps:
                new = new.replace("\n\n" + s + "\n", "\n", 1)
            if new != txt:
                write_for_reader(doc, new, expect=txt)
                print("  [override] this run landed nothing, so its override stamp is taken back"
                      " out of %s." % doc.name)
    except (OSError, UnicodeDecodeError, DocPathError, SystemExit) as e:
        print("  [override] the override stamp of this run stays in %s (%s)." % (doc.name, e))


def preflight_codes():
    """E-DECIDESELF and E-SYNCASK are not here: they come from the second reader, which only
    `commit` and `add` run."""
    return (set(landing_scoped_codes()) | set(ASK_SHAPE_CODES)
            | {"E-IDORDER", "E-NOTOWNERS", "E-STRICTCLAIM", "E-PRELABEL", "E-BURIEDASK",
               "E-WAKESOTHERS"})


def preflight_findings(doc, canon_text, deferred=None):
    """`deferred`, a list, gets the findings gate 0 would only note.
    """
    out = gate0_findings(doc, canon_text, classify=False, say=lambda s: None,
                         codes=preflight_codes())
    if deferred is not None:
        deferred.extend(out[3])
    return out[0]


def _print_deferred(deferred):
    """One line for each code gate 0 found only in what this landing did not change."""
    for _dc in sorted({f.code for f in deferred}):
        _dn = [f for f in deferred if f.code == _dc]
        if _dc in ASK_SHAPE_CODES:
            print("  [note] %s on %d ask%s this landing did not change or that is a to-do step (not blocking; see "
                  "`orchdoc.py check`): %s"
                  % (_dc, len(_dn), "" if len(_dn) == 1 else "s",
                     ", ".join(sorted({f.msg.split(None, 1)[0] for f in _dn}))))
            continue
        print("  [note] %s on %d entr%s this landing did not edit (not blocking; "
              "see `orchdoc.py check`)" % (_dc, len(_dn), "y" if len(_dn) == 1 else "ies"))


def gate0_findings(doc, canon_text, ref=None, old_lines=False, classify=True, say=print,
                   codes=None):
    """Gate 0 of `commit`, as one function: (blocking findings, the text checked, deferred
    E-STALEPROSE findings, other deferred findings).
    """
    # Only the codes kept below are asked for, so `check_doc` skips the slow blocks that can emit
    # nothing else (the same narrowing `check --codes` uses).
    global CHECK_ONLY, CHECK_IDS
    _prev_only, _prev_ids = CHECK_ONLY, CHECK_IDS
    CHECK_ONLY = codes or (set(BLOCKING) | set(LANDING_BLOCKING) | set(LANDING_WARN))
    if codes:
        try:
            _mine = doc.read_text(encoding="utf-8")
            _same = {i for _l, i in unedited_entries(_mine, canon_text, doc=doc)}
            CHECK_IDS = {e["id"] for e in parse_entries(_mine.splitlines(), doc=doc)[0]} - _same
        except Exception:                   # every entry counts as edited, as in the splits
            CHECK_IDS = None
    _g0_text = []
    try:
        _all_findings = check_doc(doc, text_out=_g0_text)
    finally:
        CHECK_ONLY, CHECK_IDS = _prev_only, _prev_ids
    say_unread_creation_times(say)
    _g0_text = _g0_text[0] if _g0_text else None
    findings = [f for f in _all_findings if (f.code in BLOCKING or f.code in LANDING_BLOCKING)
                and (not codes or f.code in codes)]
    _warns = [f for f in _all_findings if f.code in LANDING_WARN]
    for f in _warns[:10]:
        say("  [WARN]   %-18s L%d %s" % (f.code, f.line, f.msg[:160]))
    if len(_warns) > 10:
        say("  [WARN]   and %d more; `orchdoc.py check` lists the counts" % (len(_warns) - 10))
    if classify:
        try:
            if old_lines is False:
                findings.extend(owner_ask_classify_findings(doc, ref=ref, text=_g0_text, say=say))
            elif _g0_text is not None:
                findings.extend(owner_ask_classify_text(old_lines, _g0_text.split("\n"), say,
                                                       ask_ctx(doc), doc=doc))
        except Exception as _e:
            say("  [owner-asks] classifier could not run: %s" % str(_e)[:160])

    findings, _deferred_stale = split_unedited_stale(
        doc, findings, canon_text, mine_txt=_g0_text)
    findings, _deferred_nobox = split_unedited(
        doc, findings, canon_text,
        LANDING_BLOCKING - LINE_SCOPED_CODES - LENGTH_CODES
        - {"E-NOAPPROVE", "E-NOSTATUSALL", "E-STUBASK", "E-ASKELSEWHERE", "W-UNIDENTIFIED"},
        mine_txt=_g0_text)
    findings, _deferred_noappr = split_unedited(
        doc, findings, canon_text,
        {"E-NOAPPROVE", "E-NOSTATUSALL", "E-STUBASK", "E-ASKELSEWHERE"},
        norm=noapprove_norm, mine_txt=_g0_text)
    findings, _deferred_head = split_old_unidentified(findings, _g0_text, canon_text)
    findings, _deferred_lines = split_old_lines(findings, _g0_text, canon_text)
    findings, _deferred_long = length_gate(findings, _g0_text, canon_text, doc, say)
    findings, _deferred_asks = split_old_asks(doc, findings, canon_text, _g0_text)
    findings, _old_order = split_old_order(findings, _g0_text, canon_text, doc)
    for f in _old_order:
        say("  [note] E-IDORDER, there before this landing and not refused: %s. Fix: %s"
            % (f.msg[:200], f.detail.split("   (")[0]))
    return (findings, _g0_text, _deferred_stale, list(_deferred_nobox) + list(_deferred_noappr)
            + list(_deferred_head) + list(_deferred_lines) + list(_deferred_long)
            + list(_deferred_asks))


def _print_gate0_refusal(args, doc, findings, gate="gate 0"):
    """Record and print a refusal of gate 0, or of the pre-flight that runs part of it first."""
    try:
        _refused_lines = doc.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        _refused_lines = None
    log_refusal(doc, findings, _refused_lines)
    print("  [REFUSE] %s - %d blocking finding(s). Nothing was pushed."
          % (gate, len(findings)))
    for f in findings[:8]:
        print("           %-18s %s %s"
              % (f.code, ("L%d" % f.line) if f.line else "doc", f.msg[:78]))
    if len(findings) > 8:
        print("           ... and %d more - orchdoc.py check --doc %s"
              % (len(findings) - 8, args.doc))
    print_wakes_refusal([f for f in findings if f.code == "E-WAKESOTHERS"])
    print_prelabel_refusal([f for f in findings if f.code == "E-PRELABEL"])
    print_buried_ask_refusal([f for f in findings if f.code == "E-BURIEDASK"])
    print_notowners_refusal([f for f in findings
                            if f.code in ("E-NOTOWNERS", "E-DECIDESELF", "E-SYNCASK")])
    print_copy_guard_remedies(findings)
    print()
    print("  Fix them, or land anyway WITH A WRITTEN REASON:")
    print("    orchdoc.py commit --doc %s --commit \\" % args.doc)
    print("      --override %s \\"
          % ",".join(sorted(set(f.code for f in findings))))
    print("      --because \"<each entry id it fired on, and why this must land before it "
          "is clean, %d+ chars>\"" % MIN_ATTESTATION_CHARS)


def _message_intents(message, expect, doc_text):
    """Gate 4's list of (what the commit message says it does, whether `doc_text` holds it).
    """
    subject = (message or "").splitlines()[0] if message else ""
    intents = []

    _pfx = "|".join(sorted(KIND_SECTION_NUM, key=len, reverse=True))
    _subject = re.sub(r"\bo\d+:[A-Za-z-]*\d+", " ", subject)
    for m in re.finditer(r"(?<![A-Z][A-Z]-)\b((?:%s)\d{1,3})\b" % _pfx, _subject):
        intents.append(("entry " + m.group(1),
                        _heading_names_id(doc_text, m.group(1))))
    for exp in (expect or []):
        intents.append(("%r" % exp[:48], exp in doc_text))
    return intents


@_times_the_gates
def _unseen_reasons(doc, rel, ref, unseen, base, mine):
    """[(sentence, [line, ...])]: why gate 1 counts each of `unseen` as never in this copy."""
    me = running_orchestrator() or doc_owner_id(doc)
    other = _added_after_base(rel, ref, base, me)
    own = _own_lines_not_in_copy(rel, ref, base, me, mine)
    groups = {"other": [], "own": [], "stamp": [], "time": [], "unread": []}
    for l in unseen:
        t = l.strip()
        m = re.search(r"\*\*Attested-by:\*\*\s*(o\d+)\b", l)
        groups["unread" if other is None or own is None else
               "other" if t in other else
               "own" if t in own else
               "stamp" if m and m.group(1).lower() != (me or "").lower() else
               "time"].append(l)
    say = {
        "other": "added after your copy was taken, by a commit of another orchestrator, of one of "
                 "its lanes, or of the Reader",
        "own": "added after your copy was taken by another session or lane of %s: your copy holds "
               "no line of that commit" % (me or "yours"),
        "stamp": "a review stamp another orchestrator wrote",
        "time": "on %s only since your copy was last written" % ref,
        "unread": "git could not say when they reached %s, so they count as never in your copy"
                  % ref}
    return [(say[k], v) for k, v in groups.items() if v]


@_takes_back_its_stamps
def cmd_commit(args):
    """
    Land ONE OrchDoc on the canonical ref, safely, from a dirty shared working tree.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2
    _nonmd = non_markdown_doc_refusal(doc)
    if _nonmd:
        print("  [REFUSE] %s Nothing was written." % _nonmd, file=sys.stderr)
        return 2
    rel = os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")
    ref = CANONICAL_REF

    _cr = _carriage_return_refusal(doc, rel)
    if _cr:
        print("  [REFUSE] %s\n           Nothing was written or pushed."
              % _cr.replace("\n", "\n           "), file=sys.stderr)
        return 1

    print("orchdoc commit - %s -> %s" % (doc.name, ref))
    if args.dry_run:
        print("  DRY RUN: --commit was not given, so this will NOT land anything (exit 0 means "
              "the gates passed, not that the doc landed).")
    _GATES.mark("setup (fetch, meta refresh, archive, merge of notes)")

    # The fetch and the pin come BEFORE the meta refresh and the auto-archive below, which
    # both write the doc, so an out-of-date copy of this tool is refused before it writes
    # anything - with the one fetch this command already made, and no second one.
    git(["fetch", "--quiet", "origin"])

    _rc_pin, pinned, _e_pin = git(["rev-parse", "--verify", "%s^{commit}" % ref])
    pinned = (pinned or "").strip()
    if _rc_pin != 0 or not re.fullmatch(r"[0-9a-f]{40}", pinned):
        print("  [REFUSE] could not resolve %s to a commit (%s). Nothing was pushed."
              % (ref, _e_pin or "git gave no reason"), file=sys.stderr)
        return 1
    print("           %s is pinned at %s for every check below." % (ref, pinned[:10]))
    _stale = None if args.dry_run else _refuse_if_tool_is_stale(pinned)
    if _stale:
        print("  [REFUSE] %s\n           It declines to land. Nothing was written or pushed."
              % _stale.replace("\n", "\n           "), file=sys.stderr)
        return 1

    _edit = _EditTime(doc)
    if args.dry_run:
        doc = _DryRunDoc(str(doc))
        _dry_new = meta_refreshed_text(doc, doc.read_text(encoding="utf-8", errors="replace"),
                                       landing_now=True)
        if _dry_new is not None:
            doc.dry_text = _dry_new
            print("           meta block refreshed from the commit log in memory (dry run: the"
                  " doc is not written).")
    elif refresh_meta(doc, landing_now=True):
        print("           meta block refreshed from the commit log before landing.")

    try:
        _ns = argparse.Namespace(doc=doc if args.dry_run else args.doc, dry_run=bool(args.dry_run),
                                 into="RESOLVED - kept for the record",
                                 not_mine=getattr(args, "not_mine", False), text_out=[])
        cmd_archive(_ns)
        if args.dry_run and _ns.text_out:
            doc.dry_text = _ns.text_out[-1]
    except Exception as _e:                    # never let tidy-up block a landing
        print("           [note] auto-archive skipped: %s" % _e)
    if not args.dry_run:
        _edit.keep()

    print("           landing your WORKING-TREE copy (%d lines), not HEAD - make sure it"
          % len(doc.read_text(encoding="utf-8", errors="replace").splitlines()))
    print("           is coherent; half-finished edits in the file WILL be landed.")
    print()

    _GATES.mark("order pre-check (E-IDORDER only)")
    if "E-IDORDER" not in {c.strip().upper() for c in (args.override or "").split(",")}:
        _pre_order = id_order_of_doc(doc)
        if _pre_order:
            _rc_o, _canon_o, _ = git(["show", "%s:%s" % (pinned, rel)])
            _pre_order = split_old_order(
                _pre_order, doc.read_text(encoding="utf-8", errors="replace"),
                _canon_o if _rc_o == 0 else "", doc)[0]
        if _pre_order:
            _pre_lines = None
            try:
                _pre_lines = doc.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                pass
            log_refusal(doc, _pre_order, _pre_lines)
            print("  [REFUSE] E-IDORDER - this landing puts entries out of number order, found "
                  "before gate 0 ran. Nothing was pushed.")
            for f in _pre_order:
                print("           L%d %s" % (f.line, f.msg[:300]))
            print("  NOT LANDED. Fix the order: orchdoc.py reorder --doc %s --commit, then run "
                  "this again." % args.doc)
            return 1
    _GATES.mark("message pre-check (gate 4's entry ids and --expect)")
    _pre_unmet = [n for n, ok in _message_intents(
        args.message, args.expect, doc.read_text(encoding="utf-8", errors="replace")) if not ok]
    if _pre_unmet:
        for _n in _pre_unmet:
            print("  [REFUSE] gate 4 (checked before gate 0) - %s is named in the message but is "
                  "NOT in %s." % (_n, doc.name))
        print("           If you meant ANOTHER orchestrator's entry, QUALIFY it: `o99:D9905`, not "
              "`D9905`.")
        print("  NOT LANDED. Nothing was pushed.")
        return 1
    _GATES.mark("pre-flight (the entries this landing edits)")
    _rc_w, _canon_w, _ = git(["show", "%s:%s" % (pinned, rel)])
    _over = {c.strip().upper() for c in (args.override or "").split(",") if c.strip()}
    _no_such = sorted(_over - set(BLOCKING) - set(LANDING_BLOCKING) - GATE_OVERRIDE_CODES)
    if _no_such:                # a mistyped code is named first, before a list of other faults
        print("  REFUSED - `--override %s`: no check that refuses a landing has that code. Use the "
              "CODE, not the label a message printed. Nothing was written." % ",".join(_no_such),
              file=sys.stderr)
        return 1
    _pre_old = []
    _pre = [f for f in preflight_findings(doc, _canon_w if _rc_w == 0 else "", _pre_old)
            if f.code not in _over]
    if _pre:
        _print_deferred(_pre_old)
        _print_gate0_refusal(args, doc, _pre, "pre-flight")
        print("  The rest of gate 0 has not run. See this list again in seconds: "
              "orchdoc.py check --doc %s --edited" % args.doc)
        return 1
    _GATES.mark("gate 0 (every invariant)")
    findings, _g0_text, _deferred_stale, _deferred_nobox = gate0_findings(
        doc, _canon_w if _rc_w == 0 else "")
    _lands_text = _g0_text
    _print_deferred(_deferred_nobox)
    if _deferred_stale:
        _ids = []
        for _f in _deferred_stale:
            _m = re.search(r"entry '([^']+)'", _f.msg)
            _ids.append(_m.group(1) if _m else "line %s" % _f.line)
        print("  [note] E-STALEPROSE on %d entr%s this landing did not edit (not blocking; "
              "owner re-reads: `orchdoc.py check --stale-sweep`): %s"
              % (len(_ids), "y" if len(_ids) == 1 else "ies", ", ".join(_ids)))

    override_codes = [c.strip().upper() for c in (args.override or "").split(",") if c.strip()]

    if args.override:
        if not args.because or len(args.because) < MIN_ATTESTATION_CHARS \
                or RUBBER_STAMP_RE.match(args.because):
            print("  [REFUSE] --override needs --because with a real reason (%d+ chars)."
                  % MIN_ATTESTATION_CHARS, file=sys.stderr)
            print("           An override held to a lower bar than an attestation "
                  "becomes 'needed to ship'.", file=sys.stderr)
            return 1
        _asked = override_codes
        _present = sorted(set(f.code for f in findings) | GATE_OVERRIDE_CODES)
        _unknown = [c for c in _asked if c not in _present]
        if _unknown:
            print("  REFUSED - `--override %s` matches no finding on this doc, so it would "
                  "record an attestation that overrides nothing." % ",".join(_unknown),
                  file=sys.stderr)
            print("  Codes actually present: %s"
                  % (", ".join(_present) if _present else "(none - the doc is clean)"),
                  file=sys.stderr)
            print("  Use the CODE, not the label a message printed. Nothing was written.",
                  file=sys.stderr)
            return 1
        from orchdoc_ids import missing_ids as _missing_ids, parse_report as _parse_report
        _gap = _missing_ids(_parse_report("\n".join(
            "%s  line %s %s" % (f.code, f.line, f.msg) for f in findings
            if f.code in _asked), _asked), args.because)
        if _gap and not getattr(args, "blanket_ok", False):
            for _c, _g in _gap.items():
                print("  REFUSED - %s fired on %s; --because does not name them."
                      % (_c, ", ".join(_g)), file=sys.stderr)
            print("  Open each entry and write its id in --because, as in:  --because \"%s: "
                  "opened each; <what you found>\"" % ", ".join(sorted(
                      set(i for _g in _gap.values() for i in _g))), file=sys.stderr)
            print("  Or add --blanket-ok to land without naming them; the stamp then records "
                  "which entries went unnamed. Nothing was written.", file=sys.stderr)
            return 1
        who = actor_for(doc)
        for _code in _asked:
            _unnamed = ("[blanket-ok, not named: %s] " % ", ".join(_gap[_code])
                        if _code in _gap else "")
            stamp = "<!-- ORCHDOC:OVERRIDE %s by=%s at=%s --> %s%s" % (
                _code, who, _now_iso(), _unnamed, sanitize_body(args.because))
            if args.dry_run:
                print("  [override] %s would be recorded by %s (DRY RUN - not written)."
                      % (_code, who))
                continue
            with _lock(doc):
                txt = doc.read_text(encoding="utf-8")
                if stamp.split("-->")[0] not in txt:
                    # `expect=txt` because this is a read-modify-write like any other: the window
                    # is small, but a landing inside it would be ERASED rather than merged over,
                    # and an override stamp is the one line that records why a gate was bypassed.
                    write_doc(doc, txt.rstrip("\n") + "\n\n" + stamp + "\n", expect=txt)
                    _RUN_STAMPS.setdefault(_dry_key(doc), (doc, []))[1].append(stamp)
            if _lands_text is not None and stamp.split("-->")[0] not in _lands_text:
                _lands_text = _lands_text.rstrip("\n") + "\n\n" + stamp + "\n"
            print("  [override] %s recorded by %s - it will surface in every later check."
                  % (_code, who))
        findings = [f for f in findings if f.code not in _asked]
        if not args.dry_run:
            _edit.keep()

    if findings:
        _print_gate0_refusal(args, doc, findings)
        return 1
    print("  [ok] gate 0 - no blocking findings")
    print_needle_hints(doc, entries_changed_since(doc, rel, ref))

    _GATES.mark("gate 1 (no line on the ref is lost)")
    _, base, _ = git(["merge-base", pinned, "HEAD"])
    def _authored(text, label):
        """
        Non-empty lines EXCLUDING the derived region, which changes by construction and
        would otherwise report as content loss. Returns None if the boundary cannot be
        located - an oracle that cannot find its own boundary must refuse, not guess.
        """
        lines_ = text.splitlines()
        spans, why = derived_spans(lines_)
        if why:
            print("  [REFUSE] gate 1 - %s (%s)." % (why, label), file=sys.stderr)
            print("           Cannot tell derived content from hand-authored, so this",
                  file=sys.stderr)
            print("           gate cannot prove anything. Fix the markers first.",
                  file=sys.stderr)
            return None
        out = []
        for i, l in enumerate(lines_):
            if not l.strip():
                continue
            if any(lo <= i <= hi for lo, hi in spans):
                continue          # ANY generated region - see DERIVED_REGIONS
            f = _authored_form(l)
            if f:
                out.append(f)
        return out

    _B1_LANDS.pop(_dry_key(doc), None)
    _B1_DISK.pop(_dry_key(doc), None)
    if not args.dry_run and _lands_text is not None:
        _B1_GATED[_dry_key(doc)] = _lands_text
    try:
        _b1_ok, _b1_dry_text = _merge_notes_before_landing(doc, rel, pinned,
                                                           dry_run=bool(args.dry_run))
    finally:
        _B1_GATED.pop(_dry_key(doc), None)
        _b1_lands = _B1_LANDS.pop(_dry_key(doc), None)
        _b1_disk = _B1_DISK.pop(_dry_key(doc), None)
    if not args.dry_run:
        _edit.keep()
    if not _b1_ok:
        return 1
    if _b1_lands is not None:
        _lands_text = _b1_lands
    if _b1_dry_text is None and args.dry_run:
        _b1_dry_text = doc.dry_text
    if _b1_dry_text is not None:
        # A dry run writes nothing, so the merged text is hashed from memory instead.
        _rc_h, _doc_blob, _e_h = _hash_text(_b1_dry_text, rel)
    elif not args.dry_run:
        if _lands_text is None:
            print("  [REFUSE] %s: gate 0 kept no copy of the text it checked, so the bytes to"
                  " land are unknown. Nothing was pushed; re-run." % doc.name, file=sys.stderr)
            return 1
        try:
            _disk_now = doc.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            _disk_now = None
        if _disk_now != _lands_text and (_b1_disk is None or _disk_now != _b1_disk):
            print("  [note] %s changed on disk after gate 0 read it. This landing holds the text"
                  " the gates checked;" % doc.name)
            print("         the later change stays on disk, not landed, and the next landing"
                  " checks it.")
        _rc_h, _doc_blob, _e_h = _hash_text(_lands_text, rel)
    else:
        # `--path rel`, as `_hash_text` passes on the dry run: attributes are looked up by the
        # path the blob lands at, so a dry run and a real run hash the same file the same way.
        _rc_h, _doc_blob, _e_h = git(["hash-object", "-w", "--path", rel, str(doc)])
    _doc_blob = _doc_blob.strip()
    if _rc_h != 0 or not _doc_blob:
        print("  [REFUSE] could not hash %s, so no gate below could be about the bytes that"
              % doc.name, file=sys.stderr)
        print("           would land: %s" % (_e_h or "git gave no reason"), file=sys.stderr)
        return 1

    _rc_c, canon_txt, _e_c = git(["show", "%s:%s" % (pinned, rel)])
    if _rc_c != 0:
        _rc_e, _o_e, _ = git(["cat-file", "-e", "%s:%s" % (pinned, rel)])
        if _rc_e == 0:
            print("  [REFUSE] gate 1 - %s IS on %s but could not be read back:"
                  % (rel, ref), file=sys.stderr)
            print("           %s" % (_e_c or "git gave no reason"), file=sys.stderr)
            print("           Refusing rather than treating an unreadable canonical copy as",
                  file=sys.stderr)
            print("           an empty one, which would pass this gate on every landing.",
                  file=sys.stderr)
            return 1
        canon_txt = ""      # genuinely not on the ref yet - a first landing preserves nothing
    canon_lines = _authored(canon_txt, "on %s" % ref)
    if canon_lines is None:
        return 1

    # The copy about to be landed is the BLOB, not the file. If the file changes between now
    # and the push, the blob does not, and the blob is what `build_on` commits.
    _rc_m, _mine_txt, _e_m = git(["cat-file", "-p", _doc_blob])
    if _rc_m != 0:
        print("  [REFUSE] could not read back the object just written for %s: %s"
              % (doc.name, _e_m or "git gave no reason"), file=sys.stderr)
        return 1
    mine_l = _authored(_mine_txt, "in the commit about to be built")
    if mine_l is None:
        return 1
    _b1_new, _b1_changes, _b1_refusals = merge_canonical_notes(canon_txt, _mine_txt,
                                                               moved_txt=cold_text(doc))
    if _b1_refusals or _b1_changes:
        print("  [REFUSE] B1 - the copy changed while landing, and the commit about to be built")
        print("           no longer holds every note on %s. Nothing was pushed; re-run."
              % ref)
        for nid in ([r["nid"] for r in _b1_refusals] or [c[0] for c in _b1_changes])[:5]:
            print("             - note %s" % nid)
        return 1
    mine = set(mine_l)
    _joined = "\n".join(mine_l)
    lost = [l for l in canon_lines if l not in mine and l.strip() not in _joined]
    # What this gate lets the landing remove, if it passes: checked again, against the built
    # commit's ACTUAL parent, right before every push. Lines moved to the archive file are in it.
    _approved_removals = set(lost)
    if lost and cold_path(doc).is_file():
        try:
            _cb = read_cold(cold_path(doc).read_bytes().decode("utf-8"))
            _cold_l = set(_authored("\n".join("\n".join(b) for b in _cb[0].values()),
                                    "in %s" % cold_rel(doc)) or ()) if not _cb[2] else set()
        except (OSError, UnicodeDecodeError):
            _cold_l = set()
        _kept = [l for l in lost if l in _cold_l]
        if _kept:
            print("  [ok] gate 1 - %d line(s) moved to %s, unchanged" % (len(_kept), cold_rel(doc)))
            lost = [l for l in lost if l not in _cold_l]
    reword = bool(lost) and "GATE1-REWORD" in override_codes
    seen, unseen = lost, []
    if lost:
        seen, unseen = _split_by_seen(doc, rel, pinned, lost, base=base, mine=mine_l,
                                      edited_ns=_edit.ns)
        _gone = [] if reword else entries_missing_from(canon_txt, _mine_txt, doc)
        if _gone:
            print("  [REFUSE] gate 1 - landing this would remove %d entr%s from %s: %s"
                  % (len(_gone), "y" if len(_gone) == 1 else "ies", ref, ", ".join(_gone[:12])))
            print("           Your copy is older than %s, or the entry was deleted by hand." % ref)
            print("           An old copy: git diff %s -- %s, then redo the edit on a fresh one."
                  % (ref, rel))
            print("           A deletion on purpose: --override GATE1-REWORD --because \"<why>\"")
            return 1
    if reword:
        print("  [override] gate 1 reconciliation recorded by %s - %d line(s) leave %s: %d your "
              "copy had, %d it NEVER had" % (actor_for(doc), len(lost), ref, len(seen),
                                             len(unseen)))
        for l in seen[:6]:
            print("             was: %s" % l.strip()[:88])
        if unseen:
            print("           [WARN] not a reword - this landing deletes lines that were "
                  "never in your copy:")
            for why, ls in _unseen_reasons(doc, rel, pinned, unseen, base, mine_l):
                print("           %d %s:" % (len(ls), why))
                for l in ls[:20]:
                    print("             - %s" % l.strip()[:88])
                if len(ls) > 20:
                    print("             and %d more" % (len(ls) - 20))
            print("           Put back any that should stay: git show %s:%s" % (pinned[:10], rel))
        lost, seen, unseen = [], [], []
    if unseen:
        print("  [REFUSE] gate 1 - landing this would remove %d line(s) on %s that your copy"
              % (len(unseen), ref))
        print("           never had, so this is a stale copy and not a rewrite:")
        for why, ls in _unseen_reasons(doc, rel, pinned, unseen, base, mine_l):
            print("           %d %s:" % (len(ls), why))
            for l in ls[:5]:
                print("             - %s" % l.strip()[:88])
        print("           Reconcile:  git diff %s -- %s" % (ref, rel))
        print("           Then re-read the file and redo the edit on top of it.")
        return 1
    if seen:
        print("  [ok] gate 1 - %d line(s) removed, all in your copy when you took it (on your"
              % len(seen))
        print("       checkout's base, or added by your own landings).")
        print("       You had them and chose; that is editing, not loss. First:")
        for l in seen[:3]:
            print("             - %s" % l.strip()[:88])
    lost = unseen
    if lost:
        print("  [REFUSE] gate 1 - landing this would REMOVE %d line(s) that are on %s."
              % (len(lost), ref))
        print("           Someone else's content, or a stale copy of yours. First:")
        for l in lost[:5]:
            print("             - %s" % l.strip()[:88])
        print("           Reconcile:  git diff %s -- %s" % (ref, rel))
        print()
        print("           ⭐ FIRST TRY RELOCATING, not overriding. This gate objects to lines")
        print("           leaving the DOCUMENT, not the section - so moving text VERBATIM into")
        print("           a finding passes with no override. A reworded copy does not: that is")
        print("           the gate holding you to the move you said you made.")
        print()
        print("           Genuinely a rewrite? --override %s --because \"<why>\""
              % "GATE1-REWORD")
        return 1
    print("  [ok] gate 1 - every line on %s survives; landing is additive and can"
          % ref)
    print("       revert nobody%s"
          % ("" if not base else " (merge-base %s)" % base[:8]))

    _canon_set, _canon_joined = set(l.strip() for l in canon_lines), "\n".join(canon_lines)
    _extra = [l for l in mine_l if l.strip() not in _canon_set and l.strip() not in _canon_joined
              and not NOTE_LINE_RE.match(l)] if canon_lines else []
    _undone = _put_back_by_copy(rel, pinned, _extra, base=base, edited_ns=_edit.ns)
    if _undone is None:
        print("  [REFUSE] could not read what was removed from %s on %s since your copy was"
              % (rel, ref))
        print("           taken, so this cannot say whether landing puts any of it back. Re-run.")
        return 1
    if _undone and "GATE1-REWORD" in override_codes:
        print("  [override] %d line(s) removed on %s are put back by this landing, recorded by %s"
              % (len(_undone), ref, actor_for(doc)))
    elif _undone:
        print("  [REFUSE] landing this would put back %d line(s) that were removed on %s after"
              % (len(_undone), ref))
        print("           your copy was taken. First:")
        for l in _undone[:5]:
            print("             + %s" % l.strip()[:88])
        print("           See who removed them:  git log -p -- %s   then take them out of your"
              " copy." % rel)
        print("           They belong there after all:  --override GATE1-REWORD --because \"<why>\"")
        return 1

    _GATES.mark("gates 1b and 1c (stamps on new entries and rulings)")
    try:
        _canon_ids = {e["id"] for e in parse_entries(canon_txt.split("\n"))[0] if e.get("id")}
        _mine_entries = parse_entries(_mine_txt.replace("\r\n", "\n").split("\n"))[0]
    except Exception:
        _canon_ids, _mine_entries = None, []
    _opened_new = []
    if _canon_ids is not None:
        for _e in _mine_entries:
            if not _e.get("id") or _e["id"] in _canon_ids:
                continue
            for _l in (_e.get("body") or "").split("\n"):
                if OPENED_DAY_ONLY_RE.search(_l):
                    _opened_new.append("%s - %s" % (_e["id"], _l.strip()))
                    break
    if _opened_new:
        print(file=sys.stderr)
        print("  [REFUSE] gate 1c - %d entr(ies) this landing ADDS carry a date-only **Opened:**."
              % len(_opened_new), file=sys.stderr)
        for l in _opened_new[:5]:
            print("             %s" % l.strip()[:92], file=sys.stderr)
        print(file=sys.stderr)
        print("           An item has an AGE, and a bare date cannot express one.", file=sys.stderr)
        print(file=sys.stderr)
        print("           `orchdoc.py add` stamps the full time for you. Written by hand?",
              file=sys.stderr)
        print("           **Opened:** %s" % _now_iso(), file=sys.stderr)
        print(file=sys.stderr)
        print("           Capturing an item created EARLIER, whose time is genuinely unknown?",
              file=sys.stderr)
        print("           --override E-DAYONLYOPENED --because \"<whose item, and why the time",
              file=sys.stderr)
        print("           cannot be recovered>\"", file=sys.stderr)
        if "E-DAYONLYOPENED" not in override_codes:
            return 1
        print("  [override] E-DAYONLYOPENED recorded - the entr(ies) stay date-only.")

    try:
        _canon_by_id = {e["id"]: (e.get("body") or "")
                        for e in parse_entries(canon_txt.split("\n")) [0] if e.get("id")}
        _mine_by_id = parse_entries(_mine_txt.replace("\r\n", "\n").split("\n"))[0]
    except Exception:
        _canon_by_id, _mine_by_id = None, []
    _day_new = []
    if _canon_by_id is not None:
        for _e in _mine_by_id:
            if not _e.get("id"):
                continue
            _was = set(l.strip() for l in _canon_by_id.get(_e["id"], "").split("\n"))
            for _l in (_e.get("body") or "").split("\n"):
                if RESOLVED_DAY_ONLY_RE.search(_l) and _l.strip() not in _was:
                    _day_new.append("%s - %s" % (_e["id"], _l.strip()))
                    break
    if _day_new:
        print(file=sys.stderr)
        print("  [REFUSE] gate 1b - %d ruling(s) this landing ADDS are stamped to the day only."
              % len(_day_new), file=sys.stderr)
        for l in _day_new[:5]:
            print("             %s" % l.strip()[:92], file=sys.stderr)
        print(file=sys.stderr)
        print("           A ruling is the field every 'which one is current?' question turns",
              file=sys.stderr)
        print("           on. Two rulings on one day cannot be ordered by a date, and the",
              file=sys.stderr)
        print("           answer that comes back is whichever the parser happened to reach.",
              file=sys.stderr)
        print(file=sys.stderr)
        print("           `orchdoc.py resolve` stamps the full time for you. If you wrote the",
              file=sys.stderr)
        print("           line by hand, give it one:  **Resolved %s:**" % _now_iso(),
              file=sys.stderr)
        print(file=sys.stderr)
        print("           Recording a ruling made EARLIER, whose time is genuinely unknown?",
              file=sys.stderr)
        print("           --override E-DAYONLYRULING --because \"<whose ruling, and why the",
              file=sys.stderr)
        print("           time cannot be recovered>\"", file=sys.stderr)
        if "E-DAYONLYRULING" not in override_codes:
            return 1
        print("  [override] E-DAYONLYRULING recorded - the ruling(s) stay date-only.")

    wanted = [rel]
    for extra in (args.also or []):
        ep = Path(extra) if Path(extra).exists() else (PROJECTS / extra)
        if not ep.exists():
            print("  [REFUSE] --also path does not exist: %s" % extra, file=sys.stderr)
            return 1
        wanted.append(os.path.relpath(str(ep), str(PROJECTS)).replace("\\", "/"))
    _others = [w for w in wanted if w != rel
               and re.search(r"(^|/)ORCHESTRATOR-DECISIONS-o\d+\.md$", w, re.I)]
    if _others:
        print("  [REFUSE] --also names another orchestrator's OrchDoc: %s" % ", ".join(_others),
              file=sys.stderr)
        print("           Its owner lands it with `orchdoc.py commit --doc <theirs>`; a copy "
              "from this", file=sys.stderr)
        print("           disk can be older than what they landed and would undo it.",
              file=sys.stderr)
        return 1
    wanted = sorted(set(wanted))
    _imgs = _images_to_land(doc, pinned, _blob_text(_doc_blob))
    if _imgs:
        wanted = sorted(set(wanted) | set(_imgs))
        print("  [ok] %d picture(s) the doc embeds land with it: %s"
              % (len(_imgs), ", ".join(_imgs[:4]) + (" ..." if len(_imgs) > 4 else "")))

    _cold = _cold_to_land(doc, pinned, _blob_text(_doc_blob))
    if _cold is None:
        return 1
    if _cold:
        wanted = sorted(set(wanted) | set(_cold))
        print("  [ok] %s lands with the doc" % _cold[0])

    _lander = running_orchestrator() or doc_owner_id(doc)
    _built_blobs = {}       # {path: object id} from the first build, which every rebuild reuses

    def build_on(parent):
        """Build a commit = parent + exactly `wanted`, without touching the tree.
        Returns the commit, or None after printing a [REFUSE] line that names the failed git
        step and git's own error."""
        def refuse(why):
            print("  [REFUSE] could not build the commit: %s. Nothing was pushed." % why,
                  file=sys.stderr)
            return None
        try:
            idx = temp_index_path("orchdoc-%s.index" % os.getpid())
        except OSError as e:
            return refuse("cannot make the scratch index folder %s (%s)"
                          % (Path(tempfile.gettempdir()) / TEMP_INDEX_DIR, e))
        env = dict(os.environ, GIT_INDEX_FILE=str(idx))

        def g(a, timeout=60):
            """-> (rc, stdout, stderr). A timeout is rc BUILD_TIMEOUT_RC, never a raise."""
            try:
                p = subprocess.run(["git", "-C", str(PROJECTS)] + a, capture_output=True,
                                   text=True, encoding="utf-8", env=env, timeout=timeout,
                                   creationflags=flags())
            except subprocess.TimeoutExpired:
                return BUILD_TIMEOUT_RC, "", "timed out after %ds" % timeout
            return p.returncode, p.stdout.strip(), p.stderr.strip()
        try:
            if idx.exists():
                idx.unlink()
            rc, _, err = g(["read-tree", parent])
            if rc == BUILD_TIMEOUT_RC:
                print("  [warn] git read-tree timed out after 60s; trying once more with %ds"
                      % READ_TREE_RETRY_TIMEOUT, file=sys.stderr)
                if idx.exists():
                    idx.unlink()
                rc, _, err = g(["read-tree", parent], timeout=READ_TREE_RETRY_TIMEOUT)
            why = git_step_error("read-tree %s into %s" % (parent[:10], idx), rc, err)
            if why:
                return refuse("could not read the parent tree: %s" % why)
            for w in wanted:
                if w.startswith(COLD_DIR + "/"):
                    why = cold_parent_problem(parent, w, (PROJECTS / w).read_bytes().decode("utf-8"))
                    if why:
                        return refuse(why)
            for w in wanted:
                if w == rel:
                    blob = _doc_blob
                elif w in _built_blobs:
                    blob = _built_blobs[w]
                else:
                    rc, blob, err = g(["hash-object", "-w", "--path", w, str(PROJECTS / w)])
                    why = git_step_error("hash-object %s" % w, rc, err)
                    if why or not blob:
                        return refuse(why or "git hash-object %s printed no object id" % w)
                    _built_blobs[w] = blob
                rc, _, err = g(["update-index", "--add", "--cacheinfo",
                                "100644,%s,%s" % (blob, w)])
                why = git_step_error("update-index %s" % w, rc, err)
                if why:
                    return refuse(why)
            rc, tree, err = g(["write-tree"])
            why = git_step_error("write-tree", rc, err)
            if why or not tree:
                return refuse(why or "git write-tree printed no tree id")
            msg = args.message or ("%s: update" % doc.name)
            p = subprocess.run(
                ["git", "-C", str(PROJECTS), "commit-tree", tree, "-p", parent],
                input=(msg + ("\n\n%sCo-Authored-By: %s <noreply@anthropic.com>\n"
                              % (("%s: %s\n" % (LANDER_TRAILER, _lander)) if _lander else "",
                                 sanitize_field(os.environ.get("CLAUDE_MODEL_NAME", "Claude"),
                                                40)))).encode("utf-8"),
                capture_output=True, timeout=60, creationflags=flags())
            why = git_step_error("commit-tree", p.returncode,
                                 p.stderr.decode("utf-8", "replace"))
            commit = p.stdout.decode("utf-8", "replace").strip()
            if why or not commit:
                return refuse(why or "git commit-tree printed no commit id")
            return commit
        finally:
            try:
                idx.unlink()
            except (OSError, UnicodeDecodeError):
                pass

    _GATES.mark("build the commit")
    commit = build_on(pinned)
    if not commit:
        print("  [REFUSE] could not build the commit", file=sys.stderr)
        return 1

    _GATES.mark("gate 2 (only the named files change)")
    def _touched_by(parent, new):
        _, names, _ = git(["diff", "--name-only", "-z", parent, new])
        return sorted(n for n in names.split("\0") if n.strip())
    touched = _touched_by(pinned, commit)
    extra = [n for n in touched if n not in wanted]
    if extra:
        print("  [REFUSE] gate 2 - the commit would touch %d file(s) you did not name:"
              % len(extra))
        for n in extra[:10]:
            print("           %s   <- NOT YOURS" % n)
        return 1
    if not touched:
        print("  [REFUSE] gate 2 - nothing to land: every named file already matches %s."
              % ref)
        return 1
    if touched == [rel] and _rc_c == 0:
        def _unstamped(text):
            return [l for l in text.replace("\r\n", "\n").split("\n")
                    if not STAMP_ROW_RE.match(l)]
        if _unstamped(canon_txt) == _unstamped(_mine_txt):
            print("  [REFUSE] gate 2 - nothing to land but the stamp: %s differs from %s only in"
                  % (doc.name, ref))
            print("           the `Last updated` / `Driven by` rows this landing writes itself.")
            if args.dry_run:
                return 1
            def _key(l):
                return re.sub(r"\s+", "", STAMP_ROW_RE.match(l).group(0))
            _canon_lf = canon_txt.replace("\r\n", "\n").strip()
            _ref_rows = {}
            for l in _canon_lf.split("\n"):
                if STAMP_ROW_RE.match(l):
                    _ref_rows.setdefault(_key(l), l)
            try:
                with _lock(doc):
                    _disk = doc.read_text(encoding="utf-8")
                    if _unstamped(_disk.strip()) == _unstamped(_canon_lf):
                        _back = "\n".join(
                            (_ref_rows[_key(l)] if STAMP_ROW_RE.match(l) else l)
                            for l in _disk.split("\n")
                            if not STAMP_ROW_RE.match(l) or _key(l) in _ref_rows)
                        if _back != _disk and _back.strip() == _canon_lf:
                            write_doc(doc, _back, expect=_disk)
                            print("           The stamp written above is put back to %s's, so"
                                  " the copy on disk matches it." % ref)
            except (OSError, DocPathError) as e:
                print("           (the stamp written above stays on disk: %s)" % e)
            return 1
    unchanged = [n for n in wanted if n not in touched]
    _GATES.mark("gate 5 (bold)")
    if "BOLDWALL" not in override_codes:
        try:
            import bold_wall
            # `histogram`, so a landing that moves entries is not read as ADDING them all.
            _, _bd, _ = git(["diff", "--unified=0", "--diff-algorithm=histogram",
                             pinned, commit, "--", str(doc.name)])
            _bd = _drop_fenced_adds(_bd, _blob_text(_doc_blob))
            _block, _advise = bold_wall.findings_in_diff(_bd)
        except Exception:
            _block, _advise = [], []
        if _block:
            _nwall = sum(1 for f in _block if f["kind"] == "WALL")
            _nscat = len(_block) - _nwall
            print("  [REFUSE] gate 5 - %d passage(s) this landing ADDS misuse bold:"
                  % len(_block))
            print("           %d almost entirely bold, %d with bold"
                  % (_nwall, _nscat))
            print("           scattered %d+ times and opening nothing."
                  % bold_wall.SCATTER_RUNS)
            for f in _block[:3]:
                print("             %-7s %.0f%% bold, %d runs, %d chars: %s"
                      % (f["kind"], f["share"] * 100, f["runs"], f["chars"],
                         f["text"].replace("\n", " ")[:76]))
            print()
            print("           Bold the OPENING clause so it states the premise, the way a")
            print("           bullet summarises, and leave the rest plain, so a reader decides")
            print("           from that clause whether to read on. The backlog is")
            print("           untouched; this reads only what you are adding.")
            print("           If a passage genuinely needs it:")
            print("             --override BOLDWALL --because \"<why, %d+ chars>\""
                  % MIN_ATTESTATION_CHARS)
            log_refusal(doc, [Finding("E-BOLDWALL" if f["kind"] == "WALL"
                                      else "E-BOLDSCATTER", 0,
                                      "%.0f%% bold, %d runs: %s"
                                      % (f["share"] * 100, f["runs"],
                                         f["text"].replace("\n", " ")[:120]))
                              for f in _block])
            return 1
        if _advise:
            _nlead = sum(1 for f in _advise if f["kind"] == "NOLEAD")
            _nmulti = len(_advise) - _nlead
            print("  [ok] gate 5 - no passage is mostly bold, no scattered bold")
            print("       note: %d passage(s) where bold does not open the passage, %d"
                  % (_nlead, _nmulti))
            print("             where it opens it but more bold follows. The rule is one")
            print("             bold opening that states the premise. Not a refusal.")
            worst = _advise[0]
            print("             worst: %d runs, %.0f%% bold: %s"
                  % (worst["runs"], worst["share"] * 100,
                     worst["text"].replace("\n", " ")[:70]))
            log_refusal(doc, [Finding("A-BOLDLEAD", 0,
                                      "%d nolead, %d multi; worst %d runs %.0f%%: %s"
                                      % (_nlead, _nmulti, worst["runs"],
                                         worst["share"] * 100,
                                         worst["text"].replace("\n", " ")[:90]))])
        else:
            print("  [ok] gate 5 - bold opens each passage and nothing else is bold")

    _wmode = "warn"
    try:
        import hook_mode
        _wmode = hook_mode.mode("wall_of_text_commit", default="warn")
    except Exception:
        pass
    if _wmode != "off":
        try:
            import wall_of_text
            _, _wd, _ = git(["diff", "--unified=0", "--diff-algorithm=histogram",
                             pinned, commit, "--", str(doc.name)])
            _wd = _drop_fenced_adds(_wd, _blob_text(_doc_blob))
            _wold = _blob_text("%s:%s" % (pinned, rel))
            if _rc_c == 0 and not _wold:
                raise OSError("could not read %s on the ref" % rel)
            _wf = wall_of_text.landing_findings(_wd, _blob_text(_doc_blob), _wold)
        except Exception as _e:        # a check that cannot run must not stop a landing
            print("  [note] wall_of_text could not run: %s" % str(_e)[:120])
            _wf = []
        _wbad = [f for f in _wf if not f.get("warn")]      # check 8 and 9 never refuse
        if _wbad and _wmode == "block" and "WALLTEXT" not in override_codes:
            print("  [REFUSE] wall_of_text - %d passage(s) this landing ADDS are hard to read:"
                  % len(_wbad))
            for f in _wbad[:10]:
                print("           line %s, check %d: %s: %s"
                      % (f["line"] or "?", f["check"], f["why"], f["text"][:70]))
            if len(_wbad) > 10:
                print("           ... and %d more" % (len(_wbad) - 10))
            for r in wall_of_text.remedy(sorted(set(f["check"] for f in _wbad))):
                print("           " + r)
            print("           Old text is not read. If a passage must stay as it is:")
            print("             --override WALLTEXT --because \"<why, %d+ chars>\""
                  % MIN_ATTESTATION_CHARS)
            log_refusal(doc, [Finding("E-WALLTEXT", 0, "check %d: %s: %s"
                                      % (f["check"], f["why"], f["text"][:100]))
                              for f in _wbad[:10]])
            return 1
        if _wf:
            _wchecks = sorted(set(f["check"] for f in _wf))
            print("  [warn] wall_of_text - %d passage(s) this landing ADDS are hard to read "
                  "(checks %s). Not a refusal." % (len(_wf), ", ".join(map(str, _wchecks))))
            for f in _wf[:3]:
                print("           check %d: %s: %s" % (f["check"], f["why"], f["text"][:70]))
            for r in wall_of_text.remedy(_wchecks):
                print("           " + r)
            log_refusal(doc, [Finding("A-WALLTEXT", 0, "check %d: %s: %s"
                                      % (f["check"], f["why"], f["text"][:100]))
                              for f in _wf[:10]])

    print("  [ok] gate 2 - commit touches %d file(s), all named%s"
          % (len(touched),
             "; %d named file(s) unchanged" % len(unchanged) if unchanged else ""))

    _GATES.mark("gate 4 (the write did what it was for)")
    _rc_g4, _committed, _ = git(["show", "%s:%s" % (commit, rel)])
    if _rc_g4 != 0 or not _committed.strip():
        print("  [REFUSE] gate 4 - could not read %s back out of the commit just built."
              % rel, file=sys.stderr)
        print("           Refusing rather than verifying against the file on disk, which is",
              file=sys.stderr)
        print("           what let an entry go missing while the landing reported success.",
              file=sys.stderr)
        return 1
    doc_text = _committed

    intents = _message_intents(args.message, args.expect, doc_text)
    unmet = [name for name, ok in intents if not ok]
    if unmet:
        print("  [REFUSE] gate 4 - the commit says it does something THE COMMIT does not"
              " contain:")
        print("           \u26d4 CHECKED INSIDE THE BUILT COMMIT, NOT ON DISK. If the text is")
        print("           in your file but not here, another session wrote between the build")
        print("           and now - re-run, and the rebuild will carry it.")
        for name in unmet:
            print("           %s is named in the message but is NOT in %s"
                  % (name, doc.name))
        if any(n.startswith("entry ") for n in unmet):
            print()
            print("           If you meant ANOTHER orchestrator's entry, QUALIFY it -"
                  " `o99:D9905`, not `D9905`.")
           # The gate is right to refuse an unresolvable reference and was useless for
           # describing the problem without the remedy: the only obvious escape was to
           # DELETE the reference, which loses the traceability the qualifier exists for.
            print("           A qualified id is skipped here by construction, and it is"
                  " what keeps the")
            print("           cross-doc trail readable. Deleting the reference is the one"
                  " fix that costs something.")
        print()
        print("           Gates 1-3 are SAFETY and all pass on a no-op. This one asks")
        print("           whether the write actually happened. It did not.")
        return 1
    _rc_cb, _cblob, _ = git(["rev-parse", "%s:%s" % (commit, rel)])
    if _rc_cb != 0 or (_cblob or "").strip() != _doc_blob:
        print("  [REFUSE] gate 4 - the %s inside the built commit (%s) is not the object gate 1"
              " approved (%s)." % (doc.name, (_cblob or "unknown").strip()[:10], _doc_blob[:10]),
              file=sys.stderr)
        print("           Nothing was pushed. Re-run, and the rebuild will carry what you wrote.",
              file=sys.stderr)
        return 1
    if intents:
        print("  [ok] gate 4 - all %d intent(s) named in the message are present"
              % len(intents))
    else:
        print("  [note] gate 4 - no entry id in the commit subject and no --expect, so no entry"
              " was checked; only that the commit holds the exact bytes gate 1 approved.")

    _GATES.mark("wake notice and the check before the push")
    for _od in [n for n in touched
                if re.match(r"ORCHESTRATOR-DECISIONS-[^/\\]*\.md$", pathlib.Path(n).name)]:
        try:
            _t0 = time.time()
            print_landing_wakes(landing_wakes(_od, pinned, commit), time.time() - _t0)
        except Exception as _e:        # a notice that fails must not stop a landing
            print("  [note] could not work out which other entries this landing flags: %s"
                  % str(_e)[:120])

    def _verify_parent(c):
        """None, or why commit `c` must not be pushed - checked against its ACTUAL parent.
        """
        _r1, parent, _ = git(["rev-parse", "%s^" % c])
        parent = (parent or "").strip()
        if _r1 != 0 or parent != pinned:
            return ("its parent is %s, not the pinned %s" % (parent[:10] or "unknown",
                                                              pinned[:10]))
        _r2, ptxt, _ = git(["show", "%s:%s" % (parent, rel)])
        if _r2 != 0:
            if git(["cat-file", "-e", "%s:%s" % (parent, rel)])[0] == 0:
                return "could not read %s on its parent" % rel
            return None                    # a first landing: nothing on the parent to keep
        _r3, btxt, _ = git(["show", "%s:%s" % (c, rel)])
        if _r3 != 0:
            return "could not read %s back out of the built commit" % rel
        _n, _ch, _rf = merge_canonical_notes(ptxt, btxt, moved_txt=cold_text(doc))
        if _ch or _rf:
            return ("note(s) on its parent are missing or changed in it: %s"
                    % ", ".join(sorted(set([x[0] for x in _ch] + [r["nid"] for r in _rf]))))
        p_auth = _authored(ptxt, "on the parent")
        b_auth = _authored(btxt, "in the built commit")
        if p_auth is None or b_auth is None:
            return "could not compare it with its parent"
        _bset, _bj = set(b_auth), "\n".join(b_auth)
        extra = [l for l in p_auth if l not in _bset and l.strip() not in _bj
                 and l not in _approved_removals]
        if extra:
            return ("it would remove %d line(s) from its parent that gate 1 did not approve - "
                    "first: %s" % (len(extra), extra[0].strip()[:80]))
        return None

    _why_parent = _verify_parent(commit)
    if _why_parent:
        print("  [REFUSE] before push - the built commit fails its own check: %s. Nothing"
              % _why_parent)
        print("           was pushed.")
        return 1
    print("  [ok] verified against its actual parent %s: every note kept, and only the"
          % pinned[:10])
    print("       removals gate 1 approved.")

    if args.dry_run:
        print()
        print("  DRY RUN. Built %s on top of %s (%s), pushed nothing."
              % (commit[:10], ref, pinned[:10]))
        print("  Re-run with --commit to fast-forward push it.")
        print("  NOT LANDED - dry run: --commit was not given, so nothing was pushed.")
        return 0

    branch = ref.split("/")[-1]

    if not re.fullmatch(r"[0-9a-f]{7,40}", (commit or "").strip()):
        print("  [REFUSE] refusing to push: the source ref is not a commit sha (%r)."
              % commit, file=sys.stderr)
        print("           An empty source would make this `push origin :refs/heads/%s`,"
              % branch, file=sys.stderr)
        print("           which DELETES the branch. Nothing was pushed.", file=sys.stderr)
        return 1
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch or ""):
        print("  [REFUSE] refusing to push: implausible branch name %r" % branch,
              file=sys.stderr)
        return 1

    import random as _random
    sent = []
    still = 0                       # pushes in a row that failed while main stood still
    for attempt in range(1, MAX_PUSHES + 1):
        if commit not in sent:
            sent.append(commit)
        rc, out, err = git(["-c", "credential.helper=!gh auth git-credential",
                            "push", "origin", "%s:refs/heads/%s" % (commit, branch)])
        if rc == 0:
            break
        blob = (err or out).strip()
        if "could not read Username" in blob or "/dev/tty" in blob:
            print("  [REJECTED] auth, not a race: %s" % blob[:150])
            print("             `gh auth login` in an interactive shell, then re-run.")
            print("             Nothing was clobbered.")
            return EXIT_REJECTED
        time.sleep(_random.uniform(*PUSH_WAIT_S))
        for _try in range(3):
            _fetched = git(["fetch", "--quiet", "origin"])[0] == 0
            if _fetched:
                break
        _rc_new, _new, _ = git(["rev-parse", "--verify", "%s^{commit}" % ref])
        _new = (_new or "").strip()
        if _rc_new != 0 or not re.fullmatch(r"[0-9a-f]{40}", _new):
            print("  [REFUSE] could not resolve %s after it moved. Nothing was pushed." % ref)
            _RUN_STAMPS.clear()          # a push may have arrived: keep the stamp on disk
            return 1
        if _new == pinned:
            still += 1
            if still == MAX_STILL_PUSHES and not _fetched:
                print("  [REJECTED] the push failed %d times in a row and %s could not be fetched,"
                      " so this cannot say whether" % (still, ref))
                print("             one of them landed: %s" % (blob[-300:] or "git gave no reason"))
                print("             Look before you re-run: git fetch origin && git merge-base"
                      " --is-ancestor %s %s" % (commit[:10], ref))
                _RUN_STAMPS.clear()      # as above
                return EXIT_REJECTED
            if still == MAX_STILL_PUSHES:
                print("  [REJECTED] the push failed %d times in a row and %s has not moved, so"
                      " this is not a race: %s" % (still, ref, blob[-300:] or "git gave no reason"))
                print("             Nothing was clobbered. Re-run.")
                return EXIT_REJECTED
            print("  [retry] the push failed and %s has not moved; pushing the same commit again"
                  " (attempt %d)" % (ref, attempt))
            continue
        still = 0
        # Is one of them this landing's own? `pinned` holds none of them (each retry looked before
        # it moved on), so one that landed is in pinned..new, and being listed there is what makes
        # it an ancestor of the ref. By commit id only: another session's commit with the same
        # bytes, or another landing by this group, is not this one.
        for _try in range(3):       # a timeout under load is rc 1 too
            _rc_own, _between, _e_own = git(["rev-list", "%s..%s" % (pinned, _new)])
            if _rc_own == 0:
                break
        if _rc_own != 0:
            print("  [REFUSE] main moved, and git could not list what landed (%s), so this cannot"
                  " say whether" % (_e_own or "no reason given")[:120])
            print("           your push is among it. Look before you re-run: git merge-base"
                  " --is-ancestor %s %s" % (commit[:10], ref))
            _RUN_STAMPS.clear()          # as above
            return 1
        _own = [c for c in sent if c in _between.split()]
        if _own:
            commit = _own[0]
            print("  [ok] the push of %s was reported as failed (%s), but it reached %s."
                  % (commit[:10], blob[-120:] or "git gave no reason", ref))
            break
        print("  [race] main moved; checking that it left your file(s) alone (attempt %d)"
              % attempt)
        _rc_chg, _chg, _e_chg = git(["diff", "--name-only", pinned, _new, "--"] + wanted)
        if _rc_chg != 0:
            print("  [REFUSE] while retrying, could not compare your file(s) between %s and %s:"
                  % (pinned[:10], _new[:10]))
            print("           %s" % (_e_chg or "git diff failed")[:150])
            print("           Nothing was pushed. Re-run.")
            return 1
        others = ""
        if _chg.strip():
            _, others, _ = git(["log", "--oneline", "%s..%s" % (pinned, _new), "--"] + wanted)
            others = others.strip() or ("(changed between %s and %s)"
                                        % (pinned[:10], _new[:10]))
        if others.strip():
            print("  [REFUSE] while retrying, another session landed changes to your")
            print("           file(s). Reconcile rather than overwrite:")
            for ln in others.splitlines()[:5]:
                print("             %s" % ln[:92])
            _rcg, _grp, _ = git(["log", "--format=%H%x09%(trailers:key=" + LANDER_TRAILER
                                 + ",valueonly,separator=%x2C)%x09%s",
                                 "%s..%s" % (pinned, _new), "--"] + wanted)
            _rows = [r.split("\t", 2) for r in (_grp or "").splitlines() if r.strip()]
            if _rcg == 0 and _rows and all(
                    len(r) == 3 and _commit_origin(
                        r[2], [x for x in r[1].split(",") if x.strip()], _lander) == "own"
                    for r in _rows):
                print("           NOTE: the commit(s) above, %s, were this group's own landing"
                      " (%s)." % (", ".join(r[0][:10] for r in _rows[:3]), _lander))
                print("           Your earlier push may have succeeded: re-check the ref"
                      " (git log %s -- <doc>) rather than retrying." % ref)
            return 1
        if attempt == MAX_PUSHES:
            print("  [REJECTED] main is moving faster than this can rebuild: %d pushes, each"
                  " behind a new commit on %s. Re-run." % (attempt, ref))
            print("             Nothing was clobbered.")
            return EXIT_REJECTED
        pinned = _new
        commit = build_on(pinned)
        if not commit:
            return 1                     # build_on printed the failed git step
        if _touched_by(pinned, commit) != touched:
            print("  [REFUSE] rebuilt commit no longer matches the named file set.")
            return 1
        _why_parent = _verify_parent(commit)
        if _why_parent:
            print("  [REFUSE] the rebuilt commit fails its own check: %s. Nothing was pushed."
                  % _why_parent)
            return 1

    print()
    print("  LANDED. %s is now current on %s (commit %s)." % (doc.name, ref, commit[:10]),
          flush=True)
    _GATES.mark("gate 3 (verify from the remote)")
    _anc = False
    for _try in range(3):
        git(["fetch", "--quiet", "origin"])
        rc2, _, _ = git(["merge-base", "--is-ancestor", commit, ref])
        if rc2 == 0:
            _anc = True
            break
    if _anc:
        print("  [ok] gate 3 - verified: %s is an ancestor of %s" % (commit[:10], ref))
    else:
        print("  [WARN] post-push verification (fetch + ancestry) could not confirm %s on %s"
              " - the push itself succeeded, so this is still a landing. Re-check with"
              " `git fetch origin` and `git log %s`." % (commit[:10], ref, ref),
              file=sys.stderr, flush=True)
    def _follow():
        if _anc:
            follow_landed(PROJECTS, rel, commit, also=[w for w in wanted if w != rel], ref=ref)
        else:
            print("  worktree: not moved - gate 3 could not confirm %s on %s, and this step moves"
                  " a worktree only to a confirmed landing." % (commit[:10], ref))

    for _step_name, _step in (("report-delivery", lambda: _report_delivery(doc)),
                              ("deliver-landed-files", _deliver_landed_files),
                              ("republish-mirrors", lambda: _republish_mirrors(touched)),
                              ("follow-landed", _follow)):
        try:
            _step()
        except Exception as _e:  # noqa: BLE001 - a landed commit must not become exit 1
            print("  [WARN] post-push step %s failed (%s: %s); the landing above stands."
                  % (_step_name, type(_e).__name__, str(_e)[:150]), file=sys.stderr, flush=True)
    return 0



# Fields the TOOL writes, and therefore derived. Stripped before any content comparison
# so a field rewrite is never mistaken for lost prose. Attested-by / Resolved / Depends
# are NOT here: they carry authored reasoning, and losing one would be real damage.
MACHINE_FIELD_RE = re.compile(
    r"\*\*(?:Status|Owner|Opened|Enriched):\*\*\s*[^*\n]*", re.IGNORECASE)


def strip_machine_fields(line):
    """Remove tool-written field tokens, keep any free text the author added."""
    t = MACHINE_FIELD_RE.sub("", line)
    t = re.sub(r"^[\s\-\u00b7|]+", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def _authored_form(l):
    """Gate 1's unit for ONE line: what the author wrote, or None if it carries nothing authored.

    Used by gate 1's `_authored` (which also drops the derived regions, a whole-document
    question) and by `_split_by_seen`, which has to reduce an ADDED line the same way before it
    can recognise it among the lost ones.
    """
    if NOTE_LINE_RE.match(l):
        return note_without_ack(l)
    if MACHINE_FIELD_RE.search(l):
        # A field line: keep only what the author wrote around the fields, so a status
        # rewrite is invisible but an attestation is still protected.
        return strip_machine_fields(l) or None
    m = re.match(r"^(#{1,6})\s+(.*)$", l)
    if m:
        bare = _strip_markers(m.group(2))
        idm = ID_RE.match(bare)
        if not idm:
            # An ARCHIVED heading carries its id mid-line, not at the start.
            idm = ARCHIVED_ID_RE.search(bare)
        return ("ENTRY:%s" % idm.group(1)) if idm else "%s %s" % (m.group(1), bare)
    return l


def _strip_markers(title):
    """
    Remove everything `normalize` GENERATES: the status glyph and, for terminal items,
    the status WORD it inserts after the id.

    Both are derived from the Status field, so both must come out before any content
    comparison - otherwise gate 1 reports normalize's own output as lost content, which
    is exactly what it did across 28 headings.
    """
    t = title
    for mk in set(STATUS_MARKER.values()):
        t = t.replace(mk, "")
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"^([A-Z]{1,3}(?:\d+[a-z]?|-[A-Z][A-Z0-9]*\d*))\s*-\s*(?:%s)\s*-\s*"
               % "|".join(sorted(TERMINAL_STATUS)), r"\1 - ", t)
    return t.strip()


def cmd_normalize(args):
    """
    Regenerate every entry heading's visual marker from its Status field.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "normalize", getattr(args, "not_mine", False)):
        return 1
    with _lock(doc):
        lines = doc.read_text(encoding="utf-8").splitlines()
        entries, _ = parse_entries(lines)
        changes = []
        for e in entries:
            if e.get("archived"):
                continue
            st = status_of(e["body"])
            mk = STATUS_MARKER.get(st or "")
            if not mk:
                continue
            i = e["line"] - 1
            m = re.match(r"^(#{1,6})\s+(.*)$", lines[i])
            if not m:
                continue
            hashes, title = m.group(1), m.group(2)
            bare = _strip_markers(title)
            if st in TERMINAL_STATUS and not re.match(r"^\S+\s*-\s*%s\b" % st, bare):
                bare = re.sub(r"^(%s)\s*-\s*" % re.escape(e["id"]),
                              r"\1 - %s - " % st, bare, count=1)
            new = "%s %s %s" % (hashes, mk, bare)
            if new != lines[i]:
                changes.append((e["line"], lines[i], new))
                if not args.dry_run:
                    lines[i] = new
        if changes and not args.dry_run:
            write_doc(doc, "\n".join(lines) + "\n")

    print("orchdoc normalize - %s - %s"
          % (doc.name, "DRY RUN (nothing written)" if args.dry_run else "APPLIED"))
    print()
    for ln, old, new in changes[:14]:
        print("  line %-5d %s" % (ln, new[:96]))
    if len(changes) > 14:
        print("  ... and %d more" % (len(changes) - 14))
    if not changes:
        print("  every heading marker already matches its Status field.")
    elif args.dry_run:
        print()
        print("  Re-run with --commit to write.")
    return 0


