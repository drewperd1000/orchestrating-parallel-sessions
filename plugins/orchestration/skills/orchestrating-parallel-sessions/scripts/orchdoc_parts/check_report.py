# orchdoc part "check_report": lines moved unchanged from orchdoc.py, run there by _include("check_report"); not importable alone.


def check_freshness(path, ref=CANONICAL_REF):
    """
    P5: the view a human opens must provably equal canonical state, or say it does not.
    """
    rel = os.path.relpath(str(path), str(PROJECTS)).replace("\\", "/")
    findings = []

    ok, why = fetch_ok()
    if not ok:
        return [Finding(
            "E-NOFETCH", 0,
            "cannot reach the remote, so freshness is UNKNOWN - not 'current'",
            why or "git fetch failed; refs/remotes may be a stale snapshot")], None

    rc, canon, _ = git(["show", "%s:%s" % (ref, rel)])
    if rc != 0:
        return [Finding("E-STALE", 0,
                        "doc does not exist on %s (untracked, or on another branch only)" % ref,
                        rel)], None

    try:
        local = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return [Finding("E-IO", 0, "cannot read: %s" % e)], None

    def _norm(t):
        return t.replace("\r\n", "\n").rstrip("\n")

    if _norm(local) == _norm(canon):
        return [], "identical to %s" % ref

    llines = local.splitlines()
    clines = canon.splitlines()
    _, behind, _ = git(["rev-list", "--count", "HEAD..%s" % ref])

    _, head_blob, _ = git(["rev-parse", "HEAD:%s" % rel])
    work_blob = ""
    try:
        # `--path rel`: git looks .gitattributes up by the path it is given, and HEAD's blob
        # was stored with the attributes of `rel`, not of an absolute path.
        p = subprocess.run(["git", "-C", str(PROJECTS), "hash-object", "--path", rel, str(path)],
                           capture_output=True, text=True, encoding="utf-8", timeout=30, creationflags=flags())
        work_blob = p.stdout.strip()
    except Exception:
        pass

    if head_blob and work_blob and head_blob != work_blob:
        cause = ("UNCOMMITTED EDITS - this content exists ONLY in the working tree. "
                 "Commit it to %s; a shared tree is not storage." % ref)
    else:
        cause = ("the checkout is %s commits behind %s - the newer content is safe on "
                 "the canonical ref, but anyone reading this file sees the older one"
                 % (behind or "?", ref))

    findings.append(Finding(
        "E-STALE", 0,
        "working-tree copy DIFFERS from %s (local %d lines, canonical %d lines)"
        % (ref, len(llines), len(clines)),
        cause))
    return findings, None


def report(path, findings, quiet=False, strict=False):
    """
    Print one doc's result. BLOCKING first and in full; advisory as one summary line.
    """
    name = path.name
    counts = defaultdict(int)
    for f in findings:
        counts[f.code] += 1
    blocking = [f for f in findings if f.code in BLOCKING or strict]
    advisory = [f for f in findings if f.code not in BLOCKING and not strict]

    if not findings:
        if not quiet:
            print("  [OK]    %s" % name)
        return 0

    if blocking:
        print("  [BLOCK] %s  -  %d blocking" % (name, len(blocking)))
        _nn_shown = 0
        for f in blocking:
            if f.code == "W-PRODUCTNONEEDLE":
                _nn_shown += 1
                if _nn_shown > PRODUCT_NONEEDLE_STRICT_CAP:
                    continue
            loc = ("line %d" % f.line) if f.line else "doc"
            print("          %-16s %-9s %s" % (f.code, loc, f.msg))
            if f.detail:
                print("          %-16s %-9s   -> %s" % ("", "", f.detail[:100]))
        if _nn_shown > PRODUCT_NONEEDLE_STRICT_CAP:
            print("          %-16s %-9s and %d more W-PRODUCTNONEEDLE entries"
                  % ("", "", _nn_shown - PRODUCT_NONEEDLE_STRICT_CAP))
        if any(f.code == "E-STALEPROSE" and "#" not in (f.detail or "") for f in blocking):
            print("          note: an E-STALEPROSE above cites a FILE with no `#needle`, so ANY")
            print("                commit to that file restales the entry. You CAN narrow it:")
            print("                     **Depends:** `path/to/doc.md#<id>`")
            print("                counts only commits touching a line naming that id.")
            print("          \u26d4 THE BACKTICKS GO ROUND THE PATH AND THEY ARE LOAD-BEARING.")
            print("                A citation outside backticks does not parse. It is not a")
            print("                narrowed edge and not a whole-file edge - it is NO edge, so")
            print("                the entry can never restale and nothing ever says so.")
            pass
            print("          ⛔ BUT WORK THE ENTRY FIRST, AND NARROW ONLY WHAT STAYS NOISY.")
            print("                a session worked nine of these instead of narrowing")
            print("                or overriding: SEVEN carried a sentence that had gone FALSE.")
            print("                A ~78% hit rate on a check their doc had overridden 183")
            print("                times. Narrowing a high-hit-rate entry trades away the")
            print("                fires that were right.")
        if any(f.code == "E-PICTUREPAGE" for f in blocking):
            print("          note: E-PICTUREPAGE - the human looks at pictures IN the entry, folded,")
            print("                never on a page of their own. Print")
            print("                the block to paste into the entry with:")
            print('                  python <scripts>/orchdoc.py pictures "<the page named'
                  ' above>" --what "<what they show>"')
            print("                A link to the page may stay beside the block.")
        print_copy_guard_remedies(blocking)
        print_wakes_refusal([f for f in blocking if f.code == "E-WAKESOTHERS"])
    else:
        print("  [warn]  %s  -  nothing blocking" % name)

    if advisory:
        adv = defaultdict(int)
        for f in advisory:
            adv[f.code] += 1
        print("          advisory (not blocking): %s"
              % ", ".join("%s x%d" % (c, n) for c, n in sorted(adv.items())))
        print("          %d advisory finding(s) have LINE NUMBERS - see them with:  "
              "orchdoc.py check --doc <doc> --strict" % len(advisory))
        _cloudref = [f for f in advisory if f.code == "W-CLOUDREF"]
        if _cloudref:
            print("          note: %d citation(s) were downgraded from E-DEADREF because THIS"
                  % len(_cloudref))
            print("                environment cannot settle them, not because they are alive:")
            print("                     %s" % (_cloudref[0].detail.split(" - ", 1)[-1]))
            print("                They still block on a full checkout, where the sibling repos and")
            print("                the full history are present. A cloud session cannot clear")
            print("                them and must not pretend it did.")
        if adv.get("W-PRODUCTNONEEDLE"):
            print("          %d entries cite product files with no #needle - staleness cannot"
                  " be tracked for them" % adv["W-PRODUCTNONEEDLE"])

    return 1 if blocking else 0


def split_unedited_stale(doc, findings, canon_txt, mine_txt=None):
    """E-STALEPROSE's split; see `split_unedited`."""
    return split_unedited(doc, findings, canon_txt, ("E-STALEPROSE",), mine_txt=mine_txt)


def noapprove_norm(body):
    rows = [r.rstrip() for r in (body or "").splitlines()
            if r.strip() and not _WD_STATUS_LINE_RE.match(r) and not STAMP_LINE_RE.match(r)
            and not NOTE_LINE_RE.match(r) and not PRIORITY_LINE_RE.match(r)
            and not CLASS_LINE_RE.match(r)]
    st = status_of(body or "")
    return "owner:%s\nlive:%s\n%s" % (owner_text(body or ""), st is None or st in LIVE_STATUS,
                                      "\n".join(rows))


def unedited_entries(mine_txt, canon_txt, norm=None, doc=None):
    """[(heading line, id)] of the entries in `mine_txt` whose body matches the canonical copy, by
    the test `split_unedited` documents (acks, Priority and Class lines dropped, or `norm`).
    An entry not on the canonical copy, or whose id appears there twice, is never unedited.
    Raises on a parse failure; callers treat that as "every entry edited"."""
    def _unacked(e):
        if norm is not None:
            return norm(e.get("body") or "")
        return "\n".join(note_without_ack(ln) for ln in
                         (e.get("body") or "").strip().splitlines()
                         if not PRIORITY_LINE_RE.match(ln) and not CLASS_LINE_RE.match(ln))

    canon = {}
    for e in parse_entries(canon_txt.splitlines(), doc=doc)[0]:
        if e.get("id"):
            # A duplicated id is never "unedited": its copies cannot be told apart.
            canon[e["id"]] = None if e["id"] in canon else _unacked(e)
    out = []
    for e in parse_entries(mine_txt.splitlines(), doc=doc)[0]:
        if not e.get("id") or canon.get(e["id"]) is None:
            continue
        if canon[e["id"]] == _unacked(e):
            out.append((e["line"], e["id"]))
    return out


def landing_scoped_codes():
    """ASK_SHAPE_CODES are not here: they are refused per ask, so the hook reads `aged_asks` for
    them."""
    out = {"E-STALEPROSE": None}
    for c in LANDING_BLOCKING - ASK_SHAPE_CODES:
        out[c] = noapprove_norm if c in ("E-NOAPPROVE", "E-NOSTATUSALL", "E-STUBASK",
                                         "E-ASKELSEWHERE") else None
    return out


def aged_asks(mine_txt, canon_txt, doc=None):
    """`old` is True when the canonical copy of the same entry already holds the same ask, in the
    same words and with the same code. So a new or reworded ask is not old, nor is a second
    copy of one, nor an ask in an entry that was closed or not the human's before. An id
    that stands twice on the canonical copy has no old asks. Raises when either copy cannot
    be parsed.
    """
    import collections

    def _asks(txt):
        lines = without_attestations(txt).splitlines()
        entries = parse_entries(lines, doc=doc)[0]
        return entries, [(code, line, eid, " ".join(text.split()))
                         for code, line, eid, text in bad_asks(entries, lines)]

    canon_entries, canon_asks = _asks(canon_txt)
    seen = collections.Counter(e["id"] for e in canon_entries)
    left = collections.Counter((code, eid, text) for code, _ln, eid, text in canon_asks
                               if seen[eid] == 1)
    out = []
    for code, line, eid, text in _asks(mine_txt)[1]:
        old = left[(code, eid, text)] > 0
        if old:
            left[(code, eid, text)] -= 1
        out.append((code, line, eid, old or (code == "W-ASKNOREC" and eid[:1] == "T")))
    return out


def split_old_asks(doc, findings, canon_txt, mine_txt):
    """A landing answers for the asks it adds or edits; an old ask stays a warning whatever else
    changed in its entry. `mine_txt` is the text the findings were numbered from. When the
    asks cannot be compared, nothing is deferred."""
    if mine_txt is None or not any(f.code in ASK_SHAPE_CODES for f in findings):
        return findings, []
    try:
        old = {(code, line) for code, line, _id, is_old in aged_asks(mine_txt, canon_txt or "", doc)
               if is_old}
    except Exception:
        return findings, []
    return ([f for f in findings if (f.code, f.line) not in old],
            [f for f in findings if (f.code, f.line) in old])


def _id_order_groups(entries):
    """{(section, prefix): [(line, number, id)] in document order}. `_reorder_slots` groups the
    same way."""
    groups = {}
    for e in entries:
        m = re.match(r"^([A-Z]{1,3})(\d+)$", e["id"])
        if m:
            groups.setdefault((e.get("section") or "?", m.group(1)), []).append(
                (e["line"], int(m.group(2)), e["id"]))
    for items in groups.values():
        items.sort()
    return groups


def id_order_steps(entries):
    """[(line, id, the id above it, section)] for each entry whose number is lower than the one
    above it in its section (E-IDORDER)."""
    return [(b[0], b[2], a[2], sec) for (sec, _p), items in sorted(_id_order_groups(entries).items())
            for a, b in zip(items, items[1:]) if b[1] < a[1]]


def id_order_finding(steps, doc):
    """E-IDORDER for a document: one line, naming the first step and the command."""
    line, eid, above, sec = steps[0]
    more = ["%s after %s" % (s[1], s[2]) for s in steps[1:9]]
    return Finding(
        "E-IDORDER", line, "%s appears after %s in '%s'%s: the numbers do not run in order" % (
            eid, above, str(sec)[:34],
            " (and %s%s)" % (", ".join(more), ", ..." if len(steps) > 9 else "") if more else ""),
        "orchdoc.py reorder --doc %s --commit   (moves whole entries, changes no line)"
        % (_orchdoc_slug_or_none(doc) or Path(doc).name))


def id_order_findings(entries, doc):
    """[E-IDORDER] when a number in `entries` is out of order, else []. Read by `check_doc` and by
    `commit` before gate 0."""
    steps = id_order_steps(entries)
    return [id_order_finding(steps, doc)] if steps else []


def id_order_of_doc(doc):
    """The E-IDORDER findings `check_doc(doc)` gives, from the entry list alone. [] when the file
    cannot be read: gate 0 refuses that as E-IO."""
    try:
        lines = doc.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    return id_order_findings(parse_entries(lines, doc=doc)[0], doc)


def split_old_order(findings, mine_txt, canon_txt, doc):
    """A landing answers for the order it changes: two entries that already stood in this order on
    the canonical copy do not refuse it."""
    if mine_txt is None or not any(f.code == "E-IDORDER" for f in findings):
        return findings, []
    was = {}
    for (_sec, pre), items in _id_order_groups(parse_entries((canon_txt or "").splitlines())[0]).items():
        for n, (_l, _n, eid) in enumerate(items):
            was[eid] = ((_sec, pre), n)

    def old(eid, above):
        a, b = was.get(above), was.get(eid)
        return bool(a and b and a[0] == b[0] and a[1] < b[1])
    new = [s for s in id_order_steps(parse_entries(mine_txt.splitlines())[0]) if not old(s[1], s[2])]
    kept = [f for f in findings if f.code != "E-IDORDER"]
    deferred = [f for f in findings if f.code == "E-IDORDER"]
    if new:
        return kept + [id_order_finding(new, doc)], []
    return kept, deferred


def split_old_unidentified(findings, mine_txt, canon_txt):
    """A heading with no id has no entry to ask `split_unedited` about, so it is kept only when its
    line is one this landing adds and it stands in section 2 or 3. `mine_txt` is the text
    the findings were numbered from."""
    if not any(f.code == "W-UNIDENTIFIED" for f in findings):
        return findings, []
    if mine_txt is None:
        return findings, []                       # cannot say which are old: refuse
    mine = mine_txt.splitlines()
    added = set(_added_rows((canon_txt or "").splitlines(), mine))
    section = _governing_outside_fences(mine)
    kept, deferred = [], []
    for f in findings:
        i = f.line - 1
        if f.code != "W-UNIDENTIFIED" or (
                i in added and str(section[i]).split(".")[0] in ("2", "3")):
            kept.append(f)
        else:
            deferred.append(f)
    return kept, deferred


def split_old_lines(findings, mine_txt, canon_txt):
    """`mine_txt` is the text the findings were numbered from; without it nothing is deferred.
    """
    if mine_txt is None or not any(f.code in LINE_SCOPED_CODES for f in findings):
        return findings, []
    added = set(_added_rows((canon_txt or "").splitlines(), mine_txt.splitlines()))
    old = [f for f in findings if f.code in LINE_SCOPED_CODES and f.line - 1 not in added]
    return [f for f in findings if f not in old], old


def split_unedited(doc, findings, canon_txt, codes, norm=None, mine_txt=None):
    """

    A landing answers only for the entries IT edited. An entry whose cited facts moved because
    other work landed is stale whether or not this landing touches it, so refusing for it made
    every landing a fight over someone else's entry and the override routine. Those findings
    come back as `deferred` and are listed for their owner; `check` and `check --stale-sweep`
    still report all of them.

    EDITED = the entry's body differs from the canonical copy, or it is not on it yet. If either
    copy cannot be parsed, nothing is deferred (refuse rather than guess).
    """
    if not any(f.code in codes for f in findings):
        return findings, []
    try:
        if mine_txt is None:
            mine_txt = doc.read_text(encoding="utf-8")
        unedited_lines = {ln for ln, _id in unedited_entries(mine_txt, canon_txt, norm, doc=doc)}
    except Exception:
        return findings, []
    kept, deferred = [], []
    for f in findings:
        if f.code in codes and f.line in unedited_lines:
            deferred.append(f)
        else:
            kept.append(f)
    return kept, deferred


@_one_touches_read()
def cmd_stale_sweep(args):
    """
    Never blocks (exit 0). A scheduled task runs `orchdoc.py check --stale-sweep`.
    """
    docs = resolve_docs(args)
    if not docs:
        print("no OrchDocs found", file=sys.stderr)
        return 2
    total = 0
    print("orchdoc stale-sweep - %d doc(s); E-STALEPROSE only, not blocking" % len(docs), flush=True)
    global CHECK_ONLY
    _prev_only = CHECK_ONLY
    CHECK_ONLY = {"E-STALEPROSE"}
    try:
        for d in docs:
            hits = [f for f in check_doc(d) if f.code == "E-STALEPROSE"]
            if not hits:
                print("  %s: no stale entries" % d.name, flush=True)
                continue
            total += len(hits)
            print()
            print("  %s: %d stale entr%s - owner walks and re-attests" % (
                d.name, len(hits), "y" if len(hits) == 1 else "ies"))
            for f in hits:
                m = re.search(r"entry '([^']+)'", f.msg)
                print("    %-6s line %-6s %s" % (m.group(1) if m else "?", f.line,
                                                (f.detail or "")[:110]))
            sys.stdout.flush()
    finally:
        CHECK_ONLY = _prev_only
    say_unread_creation_times()
    print()
    print("stale entries: %d" % total)
    return 0


@_one_touches_read()
def cmd_check_edited(args):
    worst = 0
    for d in resolve_docs(args):
        rel = os.path.relpath(str(d.resolve()), str(Path(PROJECTS).resolve())).replace("\\", "/")
        rc, canon, _ = git(["show", "%s:%s" % (CANONICAL_REF, rel)])
        worst |= report(d, preflight_findings(d, canon if rc == 0 else ""), quiet=args.quiet,
                        strict=True)
    print("\nedited entries only, against %s as last fetched. `commit` runs this first, then the "
          "rest of gate 0 (`check` without --edited) and the second reader of asks." % CANONICAL_REF)
    print("\npre-flight %s" % ("REFUSES" if worst else "PASSES"))
    return worst


@_one_touches_read()
def cmd_check(args):
    if getattr(args, "stale_sweep", False):
        return cmd_stale_sweep(args)
    if getattr(args, "edited", False):
        return cmd_check_edited(args)
    docs = resolve_docs(args)
    if not docs:
        print("no OrchDocs found", file=sys.stderr)
        return 2
    global CHECK_ONLY
    only = getattr(args, "codes", None)
    CHECK_ONLY = ({c.strip() for c in only.split(",") if c.strip()} or None) if only else None
    print("orchdoc check - %d doc(s)%s%s" % (
        len(docs), "  [STRICT]" if args.strict else "",
        "  [CODES %s]" % ",".join(sorted(CHECK_ONLY)) if CHECK_ONLY else ""))
    worst = 0
    totals = defaultdict(int)
    for d in docs:
        f = check_doc(d)
        if CHECK_ONLY is not None:
            f = [x for x in f if x.code in CHECK_ONLY]
        for x in f:
            totals[x.code] += 1
        worst |= report(d, f, quiet=args.quiet, strict=args.strict)

    if CHECK_ONLY is not None:
        _bad_local, _bad_all = {}, {}
    else:
        _, _bad_local = touches_since(None, None, rev="%s..HEAD" % CANONICAL_REF)
        _, _bad_all = touches_since(None, None)
    _unq = {t: v for t, v in _bad_local.items() if "unqualified" in v[2]}
    _old = {t: v for t, v in _bad_all.items()
            if "unqualified" in v[2] and t not in _unq}
    if _unq:
        print()
        print("  [BLOCK] %d UNLANDED commit trailer(s) name an entry without saying WHICH"
              % len(_unq))
        print("          doc, so they update nothing. Entry ids are PER-DOC: several docs")
        print("          all have a D9901. These are still amendable - fix before pushing.")
        for t, (when, subject, _why) in sorted(_unq.items()):
            print("            Touches: %-6s -> say o<N>:%-6s  (%s)"
                  % (t, t, subject[:52]))
        worst = 1
    if _old:
        print()
        print("  [note]  %d unqualified trailer(s) in LANDED history, unfixable without"
              % len(_old))
        print("          rewriting shared history. Reported, not blocking.")
        for t, (when, subject, _why) in sorted(_old.items()):
            print("            %s  %s  (%s)" % (when[:10], t, subject[:52]))

    say_unread_creation_times()

    if PRODUCT_NOTES:
        print()
        print("  [note]  product-repo citations not checked for staleness:")
        for (doc, label, why), n in sorted(PRODUCT_NOTES.items()):
            print("            %s: %s - %s (%d cited path%s)"
                  % (doc, label, why, n, "" if n == 1 else "s"))

    blk = {c: n for c, n in totals.items() if c in BLOCKING}
    adv = {c: n for c, n in totals.items() if c not in BLOCKING}
    _orphans = untracked_orchdocs()
    if _orphans:
        print("\n⛔ ON NO REF AT ALL - the human reads a file git has never seen:")
        for _o in _orphans:
            print("     %s" % _o)
        print("   Land it through this tool. Until then no freshness check can see it,")
        print("   and every anchor you give the human points into a file that may lack the entry.")

    print("\nBLOCKING: " + (", ".join("%s=%d" % (c, n) for c, n in sorted(blk.items()))
                            or "none"))
    print("ADVISORY: " + (", ".join("%s=%d" % (c, n) for c, n in sorted(adv.items()))
                          or "none"))
    print("\ngate %s" % ("REFUSES" if worst else "PASSES"))
    return worst


def cmd_freshness(args):
    docs = resolve_docs(args)
    print("orchdoc freshness - canonical ref %s" % CANONICAL_REF)
    worst = 0
    for d in docs:
        f, ok = check_freshness(d)
        if ok:
            print("  [OK]   %s  %s" % (d.name, ok))
        else:
            worst |= report(d, f)
    return worst


def resolve_docs(args):
    if getattr(args, "doc", None):
        return [resolve_doc_arg(args.doc)]
    return sorted(PROJECTS.glob("ORCHESTRATOR-DECISIONS-*.md"))
