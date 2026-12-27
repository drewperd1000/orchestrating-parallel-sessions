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
            and not NOTE_LINE_RE.match(r) and not PRIORITY_LINE_RE.match(r)]
    st = status_of(body or "")
    return "owner:%s\nlive:%s\n%s" % (owner_text(body or ""), st is None or st in LIVE_STATUS,
                                      "\n".join(rows))


def unedited_entries(mine_txt, canon_txt, norm=None, doc=None):
    """[(heading line, id)] of the entries in `mine_txt` whose body matches the canonical copy, by
    the test `split_unedited` documents (acks and Priority lines dropped, or `norm`). An
    entry not on the canonical copy, or whose id appears there twice, is never unedited.
    Raises on a parse failure; callers treat that as "every entry edited"."""
    def _unacked(e):
        if norm is not None:
            return norm(e.get("body") or "")
        return "\n".join(note_without_ack(ln) for ln in
                         (e.get("body") or "").strip().splitlines()
                         if not PRIORITY_LINE_RE.match(ln))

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
    out = {"E-STALEPROSE": None}
    for c in LANDING_BLOCKING:
        out[c] = noapprove_norm if c in ("E-NOAPPROVE", "E-NOSTATUSALL", "E-STUBASK") else None
    return out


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
    print()
    print("stale entries: %d" % total)
    return 0


def cmd_check(args):
    if getattr(args, "stale_sweep", False):
        return cmd_stale_sweep(args)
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
