# orchdoc part "strike": lines moved unchanged from orchdoc.py, run there by _include("strike"); not importable alone.
# A path or URL a reader might need to OPEN. Deliberately narrow: a bare word with a dot in
# it is not an asset, and a link list padded with noise is one nobody reads.
ASSET_URL_RE = re.compile(r"https?://[^\s)\]<>\"']+")
ASSET_PATH_RE = re.compile(
    r"(?<![\w/.])((?:[A-Za-z]:[\\/]|\.{0,2}[\\/]|\.shared[\\/]|[\w.-]+[\\/])"
    r"[\w.\\/-]*\.(?:md|py|ts|tsx|json|ps1|sh|txt|ya?ml))")


def _asset_path_exists(raw):
    """Whether the path `raw` resolves under the workspace or any root worth trying."""
    probe = raw
    # A leading "/.claude/..." is almost always "~/.claude/..." with the tilde eaten by
    # the surrounding markdown. Resolving it against the workspace reports a LIVE file
    # as dead - and a checker that confidently calls a real asset dead is the damaging
    # direction, not the harmless one.
    if probe.startswith(("/.claude", "\\.claude")):
        probe = str(Path(os.path.expanduser("~")) / probe.lstrip("/\\"))
    pp = Path(probe)
    if not pp.is_absolute():
        pp = PROJECTS / probe
    if pp.exists():
        return True
    for alt in (Path(os.path.expanduser("~")) / probe.lstrip("/\\"),
                PROJECTS.parent / probe.lstrip("/\\")) + tuple(
                    base / probe.lstrip("/\\")
                    for r in _EXTERNAL_REPOS for base in (r, r.parent)):
        if alt.exists():
            return True
    return False


def harvest_assets(lines, doc):
    """Every URL and path the doc mentions, with whether it RESOLVES.

    The point is not to list strings - it is to distinguish a pointer a reader can follow
    from one that is already dead. An unverified link list is the same false comfort as an
    unverified status field.
    """
    body = "\n".join(lines)
    found = {}
    for m in ASSET_URL_RE.finditer(body):
        # Strip markdown punctuation that abuts a URL in prose. A trailing backtick
        # produced a row labelled "`" pointing at a 404 - a dead pointer manufactured BY
        # the section whose job is to prevent dead pointers.
        u = m.group(0).rstrip(".,;:`*_”’'\"")
        found.setdefault(u, {"kind": "url", "exists": None})
    probes = {}
    for m in ASSET_PATH_RE.finditer(body):
        raw = m.group(1).strip()
        if raw in probes or raw.startswith(("http", "#")):
            continue
        if "..." in raw or "<" in raw:
            continue          # an ELISION in prose ("_legacy/.../Foo.ts"), not a path
        probes[raw] = None
    results = _parallel(_asset_path_exists, list(probes))
    for raw in probes:
        found.setdefault(raw, {"kind": "path", "exists": bool(results.get(raw))})
    return found


def section_span(lines, num):
    """(start, end) of a §-numbered section, or None."""
    start = None
    for i, l in enumerate(lines):
        m = SECTION_RE.match(l)
        if m and m.group(1) == num:
            start = i
        elif start is not None and l.startswith("## "):
            return start, i
    return (start, len(lines)) if start is not None else None


STRUCK_RE = re.compile(r"~~.*?~~", re.S)
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
FENCE_RE = re.compile(r"^```.*?^```", re.S | re.M)


def still_asserted(text):
    """The doc with every RETRACTED span removed, so a search hits only live claims.

    Grepping for the claim found all three. Two of those hits were the CORRECTIONS - so the
    output looked like thorough coverage of a handled problem, and the one live copy was
    indistinguishable from the two dead ones. **A partially corrected document reads as
    corrected**, and the more carefully it was corrected the more hits the grep returns.

    Note this cuts the OTHER way too and that is deliberate: a claim quoted inside a fence - the
    way this docstring quotes one - is not an assertion by the document either.
    """
    blank = lambda m: "\n" * m.group(0).count("\n")     # noqa: E731
    text = FENCE_RE.sub(blank, text)
    text = HTML_COMMENT_RE.sub(blank, text)
    return STRUCK_RE.sub(blank, text)


def folded_spans(text):
    """Line ranges inside <details> - content a reader does not see unless they expand it.

    Returned as 1-indexed (start, end) pairs. Nesting is not tracked; the first </details>
    closes, which is correct for this corpus and errs toward reporting MORE lines as folded
    rather than fewer - the safe direction for a warning.
    """
    spans, open_at = [], None
    for i, line in enumerate(text.split("\n"), 1):
        low = line.lower()
        if "<details" in low:
            open_at = i
        elif "</details>" in low and open_at:
            spans.append((open_at, i))
            open_at = None
    if open_at:                      # unclosed fold runs to the end of the document
        spans.append((open_at, len(text.split("\n"))))
    return spans


def cmd_strike(args):
    """Apply the full settled-sub-item form to every done sub-item in a LIVE entry.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % args.doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "strike", getattr(args, "not_mine", False)):
        return 2

        # `expect` is the RAW text, so a landing that arrives between this
    # read and the write below refuses instead of being erased.
    _before_txt = doc.read_text(encoding="utf-8")
    lines = _before_txt.split("\n")
    entries, _ = parse_entries(lines)
    out = list(lines)
    changed, ambiguous, spans_only = [], [], []
    _fenced = fenced_lines(lines)

    for i, raw in enumerate(out):
        if STAMP_LINE_RE.match(raw) or NOTE_LINE_RE.match(raw):
            continue
        if i in _fenced:
            continue
        if GREY_SPAN_RE.search(raw):
            fixed = GREY_SPAN_RE.sub("", raw).replace("</span>", "")
            if fixed != raw:
                out[i] = fixed
                spans_only.append(i + 1)

    for e in entries:
        if e.get("archived") or status_of(e["body"]) not in LIVE_STATUS:
            continue
        if e["id"][:1] not in ("D", "T", "W", "A"):
            continue
        for off, raw in enumerate(e["body"].splitlines()[1:]):
            i = e["line"] + off                      # 0-indexed into `out`
            if i >= len(out) or out[i] != raw:
                continue
            if i in _fenced:
                continue
            if NOTE_LINE_RE.match(raw):
                continue
            if not re.match(r"^\s*[-*+]\s", raw):
                continue
            txt = re.sub(r"`[^`]*`", "", raw)
            if NOTDONE_MARK_RE.search(txt):
                continue
            if not DONE_MARK_RE.search(NOTDONE_MARK_RE.sub(" ", txt)):
                continue
            if looks_open(txt):
                ambiguous.append((i + 1, e["id"], why_open(txt), raw))
                continue
            if CHECKED_BOX_RE.search(raw) and not GREY_SPAN_RE.search(raw):
                continue

            m = re.match(r"^(\s*)([-*+]|\d+\.)\s+(?:\[[ xX]\]\s*)?(.*)$", raw)
            if not m:
                continue
            indent, _bullet, body = m.group(1), m.group(2), m.group(3)
            body = GREY_SPAN_RE.sub("", body).replace("</span>", "").strip()
            if body.startswith("~~") and body.endswith("~~"):
                body = body[2:-2].strip()
            # Rebuilt from parts, never patched, so a second run cannot double anything.
            new = "%s- [x] %s" % (indent, body)
            if new != raw:
                out[i] = new
                changed.append((i + 1, e["id"]))

    print("orchdoc strike - %s" % doc.name)
    print("  %d entr(ies) examined" % len(entries))
    if spans_only:
        print("  %d literal <span> tag(s) stripped (they render as visible text here): L%s"
              % (len(spans_only), ", L".join(str(n) for n in spans_only[:8])))

    if ambiguous:
        print()
        print("  ⚠️  %d line(s) REFUSED - each carries a done marker AND an openness signal, so"
              % len(ambiguous))
        print("      only their owner can say. Mark them by hand, or reword the line.")
        for ln, eid, word, raw in ambiguous[:8]:
            print("      L%-5d %-6s says %-12r %s" % (ln, eid, word, raw.strip()[:56]))
        if len(ambiguous) > 8:
            print("      ... and %d more" % (len(ambiguous) - 8))

    if not changed and not spans_only:
        print()
        print("  nothing to convert: every settled sub-item in a live entry already carries the")
        print("  checked-checkbox form.")
        return 0
    if changed:
        print()
        print("  %d sub-item(s) across %d entr(ies) get the full form"
              % (len(changed), len(set(c[1] for c in changed))))
        for ln, eid in changed[:8]:
            print("    L%-5d %-6s %s" % (ln, eid, out[ln - 1].strip()[:74]))
        if len(changed) > 8:
            print("    ... and %d more" % (len(changed) - 8))
    if args.dry_run:
        print("  DRY RUN - nothing written. Re-run with --commit.")
        return 0
    write_doc(doc, "\n".join(out), expect=_before_txt,
              removes=[lines[n - 1] for n in spans_only + [c[0] for c in changed]])
    print("  written.")
    return 0


def _reorder_slots(lines, entries):
    """(groups, spans) for the reorder - one group per (section, prefix), in document order.

    A SLOT is where a numbered entry sits: `(start, body_end, end, entry)`, all 0-indexed.
    `start..body_end` is the block that MOVES; `body_end..end` is a pinned TAIL.
    """
    NUM = re.compile(r"^([A-Z]{1,3})(\d+)$")
    starts = {s["line"] - 1 for s in _parse_entries(lines)[1] if s["starts"]}
    spans = []
    for idx, e in enumerate(entries):
        start = e["line"] - 1
        end = entries[idx + 1]["line"] - 1 if idx + 1 < len(entries) else len(lines)
        body_end = end
        fenced = False
        for j in range(start + 1, end):
            if lines[j].lstrip().startswith("```"):
                fenced = not fenced
                continue
            if not fenced and j in starts:
                body_end = j
                break
        spans.append((start, body_end, end, e))

    groups = {}
    for s, be, en, e in spans:
        m = NUM.match(e["id"])
        if not m:
            continue                      # a non-canonical id (E-IDSHAPE) is left exactly alone
        groups.setdefault((e.get("section") or "?", m.group(1)), []).append(
            (s, be, en, e, int(m.group(2))))
    return groups, spans


def cmd_reorder(args):
    """Sort entry numbers within each section. Moves whole entries; verifies nothing changed.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % args.doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "reorder", getattr(args, "not_mine", False)):
        return 2

        # `expect` is the RAW text, so a landing that arrives between this
    # read and the write below refuses instead of being erased.
    _before_txt = doc.read_text(encoding="utf-8")
    lines = _before_txt.split("\n")
    entries, _ = parse_entries(lines)
    groups, spans = _reorder_slots(lines, entries)

    def _inversions(gs):
        n = 0
        for members in gs.values():
            seq = [m[4] for m in sorted(members)]
            n += sum(1 for a, b in zip(seq, seq[1:]) if b < a)
        return n

    before_inv = _inversions(groups)

    moved, plans, touched = 0, [], 0
    for key, members in sorted(groups.items()):
        members = sorted(members)                      # document order
        if len(members) < 2:
            continue
        blocks = [(m[4], lines[m[0]:m[1]], m[3]["id"]) for m in members]
        ordered = sorted(blocks, key=lambda b: b[0])
        if [b[2] for b in ordered] == [b[2] for b in blocks]:
            continue
        touched += 1
        moved += sum(1 for a, b in zip(blocks, ordered) if a[2] != b[2])
        for m, blk in zip(members, ordered):
            plans.append((m[0], m[1], blk[1]))         # slot start, slot body_end, new block
        if args.dry_run:
            print("  %-34s %s" % (str(key[0])[:34], " ".join(b[2] for b in blocks)))
            print("  %-34s -> %s" % ("", " ".join(b[2] for b in ordered)))

    out = list(lines)
    for start, body_end, blk in sorted(plans, key=lambda p: -p[0]):   # bottom-up
        out[start:body_end] = blk

    if not moved:
        print("orchdoc reorder - %s" % doc.name)
        print("  nothing to permute. %d entr(ies) examined, %d section/prefix group(s)."
              % (len(entries), len(groups)))
        if before_inv:
            print("  ⚠️ %d out-of-order step(s) REMAIN and this command cannot fix them:"
                  % before_inv)
            for key, members in sorted(groups.items()):
                seq = [(m[4], m[3]["id"]) for m in sorted(members)]
                for (na, ia), (nb, ib) in zip(seq, seq[1:]):
                    if nb < na:
                        print("     %-30s %s after %s" % (str(key[0])[:30], ib, ia))
            print("  check --doc %s reports these as E-IDORDER." % doc.name)
            return 2
        print("  every section/prefix group runs in ascending order (measured).")
        return 0

    before_blocks = sorted("\n".join(lines[s:be]) for s, be, _en, _e in spans)
    new_entries, _ = parse_entries(out)
    _new_groups, new_spans = _reorder_slots(out, new_entries)
    after_blocks = sorted("\n".join(out[s:be]) for s, be, _en, _e in new_spans)
    if before_blocks != after_blocks or len(out) != len(lines):
        print("  ⛔ REFUSING - the entry blocks are not identical after the sort.")
        print("     %d before, %d after; %d lines -> %d. Nothing written."
              % (len(before_blocks), len(after_blocks), len(lines), len(out)))
        return 2
    after_inv = _inversions(_new_groups)
    if after_inv:
        # The objective, restated as an oracle. A sort that leaves inversions has not done
        # the job it was called to do, and must not report success.
        print("  ⛔ REFUSING - %d out-of-order step(s) would REMAIN after the sort."
              % after_inv)
        return 2

    print("orchdoc reorder - %s" % doc.name)
    print("  %d entr(ies) would move, across %d section/prefix group(s)" % (moved, touched))
    print("  verified: %d entry blocks byte-identical, %d -> %d out-of-order step(s)"
          % (len(before_blocks), before_inv, after_inv))
    if args.dry_run:
        print("  DRY RUN - nothing written. Re-run with --commit.")
        return 0
    write_doc(doc, "\n".join(out), expect=_before_txt)
    print("  written.")
    return 0


def cmd_asserted(args):
    """Search what a doc still CLAIMS, not what it merely mentions.

    Reports what it EXAMINED - docs scanned, spans removed - because "0 live copies" and
    "the search never ran" must not print the same way.
    """
    try:
        pat = re.compile(args.pattern, re.I)
    except re.error as e:
        # A broken pattern is not "no matches". A failed search must not
        # render as a clean one.
        print("  BAD PATTERN - this is NOT a clean result: %s" % e, file=sys.stderr)
        return 2

    docs = ([resolve_doc_arg(args.doc)] if args.doc
            else sorted(Path(".").glob("ORCHESTRATOR-DECISIONS-o*.md"))
            + sorted(Path(".").glob("*bridge*.md")))
    docs = [d for d in docs if d and d.exists()]
    if not docs:
        print("  no docs matched - nothing was examined", file=sys.stderr)
        return 2

    print("orchdoc asserted - /%s/" % args.pattern)
    print("  examined %d doc(s)" % len(docs))
    print()
    live_total = retracted_total = 0
    for d in docs:
        raw = d.read_text(encoding="utf-8", errors="replace")
        live = still_asserted(raw)
        n_raw = len(pat.findall(raw))
        n_live = len(pat.findall(live))
        retracted = n_raw - n_live
        live_total += n_live
        retracted_total += retracted
        if not n_raw:
            print("  %-34s -" % d.name)
            continue
        flag = "  <- STILL ASSERTED" if n_live else ""
        print("  %-34s live=%-3d retracted/quoted=%-3d%s" % (d.name, n_live, retracted, flag))
        if n_live:
            folded = folded_spans(raw)
            # Line numbers are preserved by still_asserted(), so this indexes the SAME lines as
            # the raw file - a struck span shows up here as blanked, which is the liveness test.
            live_lines = live.split("\n")
            for i, line in enumerate(raw.split("\n"), 1):
                if not pat.search(live_lines[i - 1] if i <= len(live_lines) else ""):
                    continue
                note = ""
                if any(a <= i <= b for a, b in folded):
                    note = " ⚠️ INSIDE A COLLAPSED <details> - invisible when read"
                elif line.lstrip().startswith(">"):
                    note = " ⚠️ IN A BLOCKQUOTE - quotation or callout? read before acting"
                print("       L%-5d %s%s" % (i, line.strip()[:88], note))

    print()
    print("  %d live claim(s); %d already retracted or quoted" % (live_total, retracted_total))
    print("  A plain grep would have reported %d and made no distinction." %
          (live_total + retracted_total))
    return 1 if live_total else 0


def cmd_links(args):
    """Harvest the doc's own assets and propose a §1 table. PROPOSES; does not overwrite."""
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % args.doc, file=sys.stderr)
        return 2
    lines = doc.read_text(encoding="utf-8").split("\n")
    assets = harvest_assets(lines, doc)

    span = section_span(lines, "1")
    listed = "\n".join(lines[span[0]:span[1]]) if span else ""
    missing = {k: v for k, v in assets.items() if k not in listed}

    print("orchdoc links - %s" % doc.name)
    print("  %d asset(s) cited in the doc, %d NOT listed in §1"
          % (len(assets), len(missing)))
    if not missing:
        print("  §1 already accounts for everything this doc points at.")
        return 0

    dead = [k for k, v in missing.items() if v["kind"] == "path" and v["exists"] is False]
    for k, v in sorted(missing.items()):
        mark = "  " if v["exists"] is not False else "  \u26a0 DOES NOT EXIST"
        print("    %-62s %s%s" % (k[:62], v["kind"], mark))
    if dead:
        print()
        print("  \u26d4 %d cited path(s) DO NOT EXIST. Those are dead pointers TODAY, and"
              % len(dead))
        print("     listing them in §1 would publish them as navigable. Fix or drop them.")

    print()
    print("  Paste-ready §1 rows (yours to edit - a harvested link is a CANDIDATE, not")
    print("  necessarily an asset you own):")
    print()
    print("| what | where |")
    print("|---|---|")
    for k, v in sorted(missing.items()):
        if v["exists"] is False:
            continue
        label = k.rstrip("/").split("/")[-1].split("\\")[-1] or k
        cell = k if v["kind"] == "url" else "[%s](%s)" % (label, k)
        print("| %s | %s |" % (label[:46], cell))
    return 0





def cmd_review(args):
    """Walk every schema section and state what it holds, what it should, and the question.

    Exit 1 when any section has an unanswered question, so it can gate a report.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % args.doc, file=sys.stderr)
        return 2
    lines = doc.read_text(encoding="utf-8").split("\n")
    entries, _sections = parse_entries(lines)
    have_ids = {e["id"] for e in entries}


    def body_of(num):
        sp = section_span(lines, num)
        if not sp:
            return None
        return [l for l in lines[sp[0] + 1:sp[1]]
                if l.strip() and not re.fullmatch(r"_.*_", l.strip())]

    print("orchdoc review - %s" % doc.name)
    print("  One section at a time. The script gathers; YOU answer. Nothing is auto-filled.")
    print()

    open_h = [e for e in entries if status_of(e["body"]) in PLATE_STATUS
              and not e.get("archived")]
    unanswered = 0

    for num, title, promise in schema_sections():
        body = body_of(num)
        if body is None:
            continue
        n = len(body)
        ids_here = [e["id"] for e in entries
                    if SECTION_RE.match(e["section"] if e["section"].startswith("#")
                                        else "## " + e["section"])
                    and SECTION_RE.match(e["section"] if e["section"].startswith("#")
                                         else "## " + e["section"]).group(1) == num]
        print("\u00a7%-5s %-26s %2d line(s), %d entr(ies)" % (num, title, n, len(ids_here)))
        print("       promises: %s" % promise)

        q = None
        if num == "1" and n == 0:
            q = "run `links --doc %s` - it harvests what this doc already cites" % args.doc
        elif num in ("2.1", "2.2", "2.3") and not ids_here:
            # "empty" and "full of text the parser cannot see" are OPPOSITE problems and
            # calling the second one empty is a false statement to the reader's face.
            if n:
                q = ("%d line(s), 0 parseable entries - so NONE of this reaches the generated"
                     " plate and no invariant runs on it. It is on the human's plate in prose"
                     " and invisible to every check. Give each item an `### <ID> - title`"
                     " heading." % n)
            else:
                q = ("EMPTY. Is that TRUE? An empty plate asserts nothing needs the human. "
                     "If anything does, it belongs here as an entry - not in prose.")
        elif num == "3" and not ids_here and n:
            q = ("has %d line(s) but NO entries - work described in prose or a table is "
                 "invisible to every check. Give each item an `### <ID> - title` heading."
                 % n)
        elif num == "4" and not ids_here:
            q = ("%d line(s) but 0 parseable entries."
                 % n) if n else "EMPTY. Did this workstream learn nothing worth keeping?"
            if n:
                q += (" Your findings are THERE and the tool cannot see any of them - so no"
                      " invariant runs on them. Give each an `### <ID> - title` heading.")
        elif num == "5" and n <= 1:
            q = "no guards. What will this orchestrator refuse to do?"
        elif num.startswith("99") and not ids_here and open_h:
            q = ("nothing archived while %d item(s) are open above. If any are finished, "
                 "`archive` moves them; if none are, say so." % len(open_h))
        if q:
            print("       \u26a0 %s" % q)
            unanswered += 1
        print()

    print("  open items the tool can SEE: %d" % len(open_h))
    print("  sections needing an answer : %d" % unanswered)
    if unanswered:
        print()
        print("  \u26a0 A section is not complete because it is quiet. Every invariant here")
        print("     is triggered BY AN ENTRY, so an EMPTY section generates NO findings -")
        print("     the emptier a doc gets, the quieter the tool gets.")
    return 1 if unanswered else 0


def refresh_subtitles(lines, name):
    """Rewrite each section's one-line subtitle from SCHEMA_SECTIONS.

    Only replaces a line that is ALREADY a subtitle (`_..._` immediately under the heading).
    It never invents one and never touches prose, so a doc that writes its own intro keeps it.
    """
    want = {num: desc.replace("{NAME}", name) for num, _t, desc in schema_sections()}
    out, i = list(lines), 0
    while i < len(out) - 2:
        m = SECTION_RE.match(out[i])
        if m and m.group(1) in want:
            for k in (i + 1, i + 2):
                if k < len(out) and re.fullmatch(r"_.*_", out[k].strip()):
                    out[k] = "_%s_" % want[m.group(1)]
                    break
        i += 1
    return out
