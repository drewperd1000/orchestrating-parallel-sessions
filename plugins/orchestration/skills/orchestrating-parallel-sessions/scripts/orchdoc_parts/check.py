# orchdoc part "check": lines moved unchanged from orchdoc.py, run there by _include("check"); not importable alone.


def dead_needles(cited, regions, product, texts):
    """[(path, needle)] for each `path#needle` in `cited` whose needle matches no line of the file.

    The match is the one staleness uses (`_names`). A workspace or memory file is read on disk
    and, when the needle is not there, on CANONICAL_REF too, so a checkout that is behind does
    not report a needle the landed file holds. A product file is read on its deploy branch. A
    file that cannot be read is not reported: nothing is known about its lines. `texts` holds
    what was already read, for one `check`.
    """
    out = []
    for pth in cited:
        needles = regions.get(str(pth))
        if not needles:
            continue
        pc = product.get(pth)
        if pc and (pc.get("skip") or pc.get("gone")):
            continue

        def read(where):
            key = (pth, where)
            if key not in texts:
                txt = None
                if where == "disk":
                    f = resolve_cited_path(str(pth))
                    if f is not None and f.is_file():
                        txt = f.read_text(encoding="utf-8", errors="replace")
                else:
                    ref, rel, root = ((pc["ref"], pc["rel"], pc["root"]) if pc
                                      else (CANONICAL_REF, pth, None))
                    rc, blob, _ = git(["cat-file", "blob", "%s:%s" % (ref, rel)], cwd=root)
                    txt = blob if rc == 0 else None
                texts[key] = None if txt is None else txt.split("\n")
            return texts[key]

        for needle in dict.fromkeys(needles):
            names = _names(needle, _orchdoc_slug_or_none(str(pth)))
            found = readable = False
            for where in (("ref",) if pc else ("disk", "ref")):
                lines = read(where)
                if lines is None:
                    continue
                readable = True
                if any(names(ln) for ln in lines):
                    found = True
                    break
            if readable and not found:
                out.append((pth, needle))
    return out


MANY_ATTESTATIONS = 5


def many_attested(body, cited, regions):
    """[(path, count)] for each cited path more than MANY_ATTESTATIONS attestations name.

    An attestation is an `**Attested-by:**` (or own-line `**Reviewed:**`) field with its wrapped
    lines. It names a path when it holds the path or its bare file name as a whole word. A path
    already narrowed with a `#needle` is left out.
    """
    blocks, cur = [], None
    for ln in body.splitlines():
        s = ln.strip()
        if STAMP_LINE_RE.match(s):
            cur = [s]
            blocks.append(cur)
        elif not s or (s.startswith("**") and ":**" in s[:24]):
            cur = None
        elif cur is not None:
            cur.append(s)
    if len(blocks) <= MANY_ATTESTATIONS:
        return []
    texts = [" ".join(b) for b in blocks]
    out = []
    for p in cited:
        if regions.get(str(p)):
            continue
        rx = re.compile(r"(?<![A-Za-z0-9_\-./])(?:\./)?(?:%s|%s)(?![A-Za-z0-9_\-])(?!\.\w)"
                        % (re.escape(str(p)), re.escape(str(p).rsplit("/", 1)[-1])))
        n = sum(1 for t in texts if rx.search(t))
        if n > MANY_ATTESTATIONS:
            out.append((str(p), n))
    return out


@_one_blob_reader
def check_doc(path, text_out=None):
    """Run every invariant against one doc. Returns a list of Finding."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return [Finding("E-IO", 0, "cannot read: %s" % e)]
    if text_out is not None:
        text_out.append(text)

    lines = text.splitlines()
    # For CONTENT scans only. Same length as `lines`, so indices and reported line numbers stay
    # true - the attestation is blanked, not removed. Structural checks keep using `lines`;
    # anything matching on what the text SAYS should use this, because an attestation quotes bad
    # text on purpose. See without_attestations().
    lines_live = without_attestations(text).splitlines()
    findings = []
    entries, sections = parse_entries(lines, doc=path)
    _prose_bodies(entries, lines)
    _copy_guard_doc = path

    for _n in unreachable_archived(lines, entries):
        _m = ARCHIVED_ID_RE.search(lines[_n - 1])
        findings.append(Finding(
            "E-HIDDENENTRY", _n,
            "an archived heading for %s is in the file, and no parser can reach it"
            % _m.group(1),
            "almost certainly inside a ``` fence. Move the ENTRY out; leave every fence "
            "where it is and assert the count is unchanged before writing - deleting one "
            "took this doc's reachable archived headings from 161 to 126"))

    # --- E-DUPID: one ID, one entry. The single highest-value invariant. ---
    by_id = defaultdict(list)
    _stopsign_ok = follows_stopsign_convention(entries)
    for e in entries:

        if status_of(e["body"]) in TERMINAL_STATUS and "\u26d4" in e["body"]:
            findings.append(Finding(
                "W-STOPSIGN", e["line"],
                "%s is closed but uses \u26d4, which is reserved for NOT YET DONE" % e["id"],
                "\u203c\ufe0f for plain emphasis, \u26a0\ufe0f for caution - reserving \u26d4 "
                "keeps it readable as not-done at a glance"))


        if (e["id"][:1] in ("D", "T", "W", "A")
                and status_of(e["body"]) in LIVE_STATUS):
            done_unstruck, open_subs = [], 0
            for off, raw in enumerate(e["body"].splitlines()[1:]):
                if not re.match(r"^\s*[-*+]\s", raw):
                    continue
                txt = re.sub(r"`[^`]*`", "", raw)
                if UNCHECKED_BOX_RE.match(raw):
                    open_subs += 1
                    continue
                if NOTDONE_MARK_RE.search(txt):
                    open_subs += 1
                    continue
                if looks_open(txt):
                    # Neither settled nor plainly open - so it is NOT evidence the container is
                    # finished, and NOT something to demand a tick on. Same predicate the fixer
                    # uses, deliberately: when they diverged, the gate demanded back exactly the
                    # false ticks a colleague had just reverted.
                    open_subs += 1
                    continue
                if not DONE_MARK_RE.search(NOTDONE_MARK_RE.sub(" ", txt)):
                    continue
                # A checked checkbox IS the whole form - green tick, grey, strike-through, all
                # native. A literal <span style=…> is not a second way of achieving it; it is
                # visible junk in the sentence, so it counts as a defect rather than a mark.
                if not CHECKED_BOX_RE.search(raw):
                    done_unstruck.append((e["line"] + 1 + off, ["checkbox"]))
                elif GREY_SPAN_RE.search(raw):
                    done_unstruck.append((e["line"] + 1 + off, ["literal-span"]))
            if done_unstruck:
                short = ", ".join("L%d(%s)" % (n, "+".join(m)) for n, m in done_unstruck[:5])
                findings.append(Finding(
                    "E-SETTLEDNOTSTRUCK", e["line"],
                    "%s is %s but %d settled sub-item(s) are not fully marked done, so the human "
                    "must read the whole entry to find what is still owed"
                    % (e["id"], status_of(e["body"]), len(done_unstruck)),
                    "the form is a CHECKED CHECKBOX and nothing else - `- [x] the thing`. It "
                    "renders green-ticked, GREY and STRUCK THROUGH natively, which is everything a finished "
                    "item needs, from four characters. A literal <span style=...> is "
                    "NOT rendered here and shows as visible junk mid-sentence. "
                    "Fix: orchdoc.py strike --doc <doc> --commit. At: %s" % short))

            if open_subs == 0 and any(
                    DONE_MARK_RE.search(NOTDONE_MARK_RE.sub(" ", re.sub(r"`[^`]*`", "", r)))
                    for r in e["body"].splitlines()[1:]
                    if re.match(r"^\s*[-*+]\s|^\s*\d+\.\s", r)):
                findings.append(Finding(
                    "E-ALLSUBSDONE", e["line"],
                    "every sub-item under %s is done but the container is still %s, so finished "
                    "work is sitting on a live plate" % (e["id"], status_of(e["body"])),
                    "close it and move it whole: set a terminal status, then "
                    "orchdoc.py archive --doc <doc> --commit"))
        by_id[e["id"]].append(e)
    for eid, group in sorted(by_id.items()):
        if len(group) > 1:
            statuses = []
            for g in group:
                statuses.append(status_of(g["body"]) or "unstated")
            where = ", ".join("line %d (%s)" % (g["line"], s)
                              for g, s in zip(group, statuses))
            conflict = len(set(statuses)) > 1
            findings.append(Finding(
                "E-DUPID", group[0]["line"],
                "ID '%s' appears in %d entries%s" % (
                    eid, len(group), " with CONFLICTING status" if conflict else ""),
                where))

    # --- E-STALEPROSE / E-RUBBERSTAMP: reasoning whose inputs moved under it ---
    by_id_single = {e["id"]: e for e in entries if len(by_id.get(e["id"], [])) == 1}
    # One git read for the whole doc rather than one per entry.
    # No doc slug means no entry namespace, so trailers cannot be attributed to it.
    # Scanning anyway let real repo history bleed into synthetic fixtures - the check
    # must be a function of the document, not of whatever else is in the repo.
    _slug_m = re.search(r"ORCHESTRATOR-DECISIONS-(o\d+)", path.name)
    if _slug_m:
        pushed, bad_touches = touches_since(_slug_m.group(1), None)
    else:
        pushed, bad_touches = {}, {}
    known_ids = {e["id"] for e in entries}
    _ = bad_touches
    for eid in sorted(pushed):
        if eid not in known_ids:
            findings.append(Finding(
                "E-BADTOUCH", 0,
                "commit trailer names %s, which is not an entry in this doc" % eid,
                "a typo here is an invisible non-update"))
    for e in (entries if _wants("E-DONEBUTOPEN") else ()):
        if e.get("archived") or status_of(e["body"]) not in ("OPEN", "BLOCKED"):
            continue
        cond = done_when(e["body"])
        if not cond:
            continue
        sat, evidence = done_when_satisfied(cond, opened_of(e["body"]), PROJECTS)
        if sat:
            findings.append(Finding(
                "E-DONEBUTOPEN", e["line"],
                "%s is still OPEN but its own Done-when is satisfied: %s" % (e["id"], evidence),
                "resolve it (orchdoc.py resolve --doc <d> %s --ruling \"...\") or, if it is "
                "genuinely not finished, correct the Done-when - a condition that fires early "
                "is worse than none" % e["id"]))

    _product = (resolve_product_citations(
        [p for e in entries if not e.get("archived") for p in cited_paths(e["body"])],
        path.name)
        if (PRODUCT_STALE_BLOCKS
            or _wants("W-PRODUCTSTALE", "W-PRODUCTGONE", "W-PRODUCTNONEEDLE",
                      "W-DEADNEEDLE", "W-NOHISTORY")) else {})

    # A narrowed path is read too: W-NOHISTORY needs to know that no commit ever listed it.
    if _wants("E-STALEPROSE", "W-NOHISTORY"):
        prefetch_newest_commits(
            p for e in entries if not e.get("archived")
            and (CHECK_IDS is None or e["id"] in CHECK_IDS)
            for p in cited_paths(e["body"]))

    _needle_texts = {}
    for e in (entries if _wants("E-AMBIGUOUSDATE", "E-NODEPS", "E-RUBBERSTAMP", "E-STALEPROSE",
                                "W-DEADCITE", "W-NOBLOCKER", "W-NOPROV", "W-STALLED",
                                "W-PRODUCTSTALE", "W-PRODUCTGONE", "W-PRODUCTNONEEDLE",
                                "W-DEADNEEDLE", "W-NOHISTORY", "W-MANYATTEST")
              else ()):
        if e.get("archived") or (CHECK_IDS is not None and e["id"] not in CHECK_IDS):
            continue
        deps = depends_of(e["body"])
        cited = cited_paths(e["body"])
        for _dm in DEPENDS_LINE_RE.finditer(e["body"]):
            if not BARE_FILEISH_RE.search(_dm.group(1)):
                continue                   # names only entry ids - a different kind of edge
            if cited_paths(_dm.group(0)):
                continue                   # at least one citation parsed; not this defect
            findings.append(Finding(
                "W-DEADCITE", e["line"],
                "%s declares a **Depends:** on a file but it parses as NO citation, so the "
                "entry can never restale: %s" % (e["id"], _dm.group(1).strip()[:60]),
                "put backticks round the PATH - **Depends:** `path/to/doc.md#<id>` - not "
                "round the whole line"))
        cited = [c for c in cited if pathlib.Path(str(c)).name != path.name]
        st_now = status_of(e["body"])
        if st_now in ("BLOCKED", "SEQUENCED") and not e.get("archived"):
            names_it = (DEPENDS_RE.search(e["body"])
                        or DONE_WHEN_RE.search(e["body"])
                        or re.search(r"\*\*(?:Blocked-by|Waiting-on|Sequenced-behind):\*\*",
                                     e["body"], re.I))
            if not names_it:
                findings.append(Finding(
                    "W-NOBLOCKER", e["line"],
                    "%s is %s but names nothing it waits on, so nobody can tell when it "
                    "stops being %s" % (e["id"], st_now, st_now),
                    "add **Depends:**, **Done-when:** or **Blocked-by:** naming the thing"))

        if (st_now in ("OPEN", "IN PROGRESS") and not e.get("archived")
                and e["id"][:1] in ("W", "T")):
            _age = _days_since_opened(e["body"])
            _waits = (DEPENDS_RE.search(e["body"])
                      or re.search(r"\*\*(?:Blocked-by|Waiting-on|Sequenced-behind):\*\*",
                                   e["body"], re.I)
                      or re.search(r"(?i)\b(?:blocked on|waiting on|not mine)\b", e["body"]))
            if _age is not None and _age >= STALLED_DAYS and not _waits:
                findings.append(Finding(
                    "W-STALLED", e["line"],
                    "%s has been open %d days and names nothing it waits on" % (e["id"], _age),
                    "pick one: act on it, or give it **Blocked-by:** naming what it waits on. "
                    "A review is not an outcome - re-reading it again changes nothing"))

        if (st_now or "").upper() in CLOSED_STATES and not e.get("archived"):
            _subs = [s for s in OPEN_SUB_RE.findall(e["body"])
                     if not FOREIGN_SUB_RE.search(s)]
            _defer = [s for s in _subs if SCHEDULES_RE.search(s)]
            _by_button = ((st_now or "").upper() == "DEFERRED" and re.search(
                r"(?m)^\*\*Deferred:\*\* by .+ in the OrchDoc Reader on \d{4}-\d\d-\d\d ",
                e["body"]))
            if _defer and not _by_button and not PROVENANCE_RE.search(e["body"]):
                findings.append(Finding(
                    "W-NOPROV", e["line"],
                    "%s is %s but schedules future work with no provenance: %s"
                    % (e["id"], st_now, _defer[0].strip()[:60]),
                    "add **Provenance:** saying WHY the task outlives the ruling - a cleanup "
                    "sweep cannot tell a deferred task from a stale one without it"))

        if not deps and not cited and e["id"] not in pushed:
            if (status_of(e["body"]) in {"RESOLVED", "ANSWERED", "DONE"}
                    and re.search(RESOLVED_LINE_RE, e["body"])):
                findings.append(Finding(
                    "E-NODEPS", e["line"],
                    "ruled decision '%s' declares no **Depends:** edge, so nothing can "
                    "ever mark it stale" % e["id"],
                    "name what the ruling rests on, or it looks permanently current"))
            continue
        if _wants("W-DEADNEEDLE"):
            for pth, needle in dead_needles(cited, cited_regions(e["body"]), _product,
                                            _needle_texts):
                findings.append(Finding(
                    "W-DEADNEEDLE", e["line"],
                    "entry '%s' cites %s with a #needle that matches no line of it, so it can "
                    "never go stale: %s" % (e["id"], pth, needle),
                    "use text the file holds; quote it when it has spaces or punctuation"))

        if _wants("W-NOHISTORY"):
            _never = [str(p) for p in cited
                      if (CANONICAL_REF, str(p)) in _NEVER_LISTED and p not in _product]
            if _never:
                findings.append(Finding(
                    "W-NOHISTORY", e["line"],
                    "entry '%s' cites %d path(s) no commit on %s ever touched, so they can "
                    "never make it stale: %s"
                    % (e["id"], len(_never), CANONICAL_REF, ", ".join(_never)),
                    "write the path from the repository root, or drop the citation"))

        if _wants("W-MANYATTEST"):
            for pth, n in many_attested(e["body"], cited, cited_regions(e["body"])):
                findings.append(Finding(
                    "W-MANYATTEST", e["line"],
                    "entry '%s' has %d attestations naming %s; narrow that citation to what "
                    "it rests on" % (e["id"], n, pth),
                    "cite `%s#<text it rests on>`" % pth))

        rdate, attestation = reviewed_of(e["body"])

        moved = []
        ambiguous = []
        bare_citations = set()

        _born, _unread = None, False
        if rdate is None:
            try:
                _born = entry_created(path.name, e["id"]) or _now_iso()
            except LookupError:
                _unread, _born = True, opened_of(e["body"])
                UNREAD_CREATION.setdefault(path.name, ["git did not answer", set()])[1].add(e["id"])
        _written = ("git could not read when it was written, never reviewed" if _unread
                    else "written %s, never reviewed" % _born[:16] if _born else "never reviewed")

        # DERIVED edges: the section cited these, so it already declared them.
        rstamp = _as_stamp(rdate or _born) if rdate or _born else None
        regions = cited_regions(e["body"])
        # A citation that narrowed itself to `path#needle` comes back only when some commit
        # since the review touched a needle - every such commit is read, not just the newest -
        # and it names that commit. See WHAT A COMMIT DID TO A NEEDLE.
        for pth, _pv in paths_changed_since(cited, rstamp, regions).items():
            when, subject = _pv[0], _pv[1]
            psha = _pv[2] if len(_pv) > 2 else ""
            why = _pv[3] if len(_pv) > 3 else ""
            needles = regions.get(str(pth)) or []
            # A narrowed path was already filtered commit by commit, and a fail-closed answer
            # may carry no usable time - re-filtering here would drop exactly that answer.
            if not needles and not (rstamp is None or _after(when, rstamp)):
                continue
            note = " [%s]" % why if why else ""
            if "ORCHESTRATOR-DECISIONS-" in str(pth):
                touched = entries_touched(psha, pathlib.Path(str(pth)).name)
                if touched:
                    note += " [touched: %s]" % ", ".join(touched[:8])
                elif touched == [] and not needles:
                    continue
            if not needles:
                bare_citations.add(pathlib.Path(str(pth)).name)
            moved.append("%s changed %s%s (%s)"
                         % (pth, when[:16].replace("T", " "), note, subject[:44]))

        _baseline = rdate or _written
        for pth in cited:
            pc = _product.get(pth)
            if not pc or pc.get("skip"):
                continue
            needles = regions.get(str(pth)) or []
            gone = pc.get("gone")
            gone_to = _renamed_to(pc["root"], gone[0], pc["rel"]) if gone else ""
            hit = None
            if needles:
                try:
                    hit = product_needle_mover(pc["root"], pc["ref"], pc["rel"], rstamp,
                                               needles)
                except Exception as exc:     # advice, never a crash of `check`
                    PRODUCT_NOTES[(path.name, pc["label"], "the needle test failed (%s)"
                                   % type(exc).__name__)] += 1
                    continue
            if hit:
                why = hit[3]
                if gone and hit[2] == gone[0]:
                    why = "renamed to %s" % gone_to if gone_to else "the file was deleted"
                # The commit first: the detail is cut at 100 characters, and the sha is what
                # the reader needs to look at the change.
                what = "%s on %s %s%s (%s)" % (
                    (hit[2] or "?")[:8], pc["ref"], hit[0][:16].replace("T", " "),
                    " [%s]" % why if why else "", hit[1][:44])
                if PRODUCT_STALE_BLOCKS:
                    moved.append("%s changed: %s" % (pth, what))
                else:
                    findings.append(Finding(
                        "W-PRODUCTSTALE", e["line"],
                        "entry '%s' rests on %s (%s), which moved after it was last reviewed"
                        " (%s)" % (e["id"], pth, pc["label"], _baseline),
                        what + " - walk it and re-review"))
            elif gone:
                findings.append(Finding(
                    "W-PRODUCTGONE", e["line"],
                    "entry '%s' cites %s (%s), which is not on %s: %s by %s %s (%s)"
                    % (e["id"], pth, pc["label"], pc["ref"],
                       "renamed to %s" % gone_to if gone_to else "deleted",
                       gone[0][:8], gone[1][:10], gone[2][:44]),
                    "point the citation at %s" % gone_to if gone_to
                    else "cite what replaced it, or drop the citation"))
        _nn = product_nonneedle_paths(e["body"], _product)
        if _nn:
            findings.append(Finding(
                "W-PRODUCTNONEEDLE", e["line"],
                "entry '%s' cites %d product file(s) with no #needle, so no commit there can "
                "make it stale: %s" % (e["id"], len(_nn), ", ".join(_nn)),
                "add #<a word from the line it rests on> inside each citation's backticks"))

        # PUSH edge: it is timestamped by git, so it resolves same-day ordering
        # that the date-only PULL edge cannot see.
        for eid, _v in pushed.items():
            when, subject = _v[0], _v[1]
            sha = _v[2] if len(_v) > 2 else ""
            # `rstamp` is the review stamp, or the entry's own creation instant when it has
            # never been reviewed. It was `rdate is None or ...`, which made every landing
            # count against an entry that had no stamp yet - including its own.
            if eid != e["id"] or not (rstamp is None or _after(when, rstamp)):
                continue
            if sha:
                _created, _plate = _commit_role(sha, path.name, eid)
                # Creating an entry is not the world moving under it, and re-stamping its plate
                # line changed no reasoning. Either way there is nothing to re-read.
                if _created or _plate:
                    continue
            moved.append("work touching %s landed %s (%s)"
                         % (eid, when[:16].replace("T", " "), subject[:48]))

        for d in deps:
            dep = by_id_single.get(d)
            if dep is None:
                if re.match(r"^[A-Z]{1,3}\d{1,4}[a-z]?\.n\d{1,4}$", d):
                    _entry = d.split(".")[0]
                    findings.append(Finding(
                        "E-STALEPROSE", e["line"],
                        "Depends names a note (%s). A Depends must name an entry: use %s."
                        % (d, _entry),
                        "in %s's **Depends:**, replace %s with %s" % (e["id"], d, _entry)))
                elif re.match(r"^[A-Z]{1,3}(\d|-)", d):
                    findings.append(Finding(
                        "E-STALEPROSE", e["line"],
                        "entry '%s' depends on '%s', which does not resolve to an entry"
                        % (e["id"], d),
                        "a dependency that names nothing cannot flag anything"))
                continue
            dmoved = last_moved(dep)
            if not dmoved:
                continue
            # Same correction as the two edges above: with no review stamp, measure from
            # when the entry was written rather than from nothing.
            rday = (rdate or _born or "")[:10]
            # `_unread`: the baseline is a day the entry gives, not a review, so a tie is not a
            # review whose hour is missing. Which came first is not known: read it again.
            if dmoved > rday or (_unread and dmoved == rday):
                moved.append("%s moved %s" % (d, dmoved))
            elif dmoved == rday and len(rdate or _born or "") <= 10:
                ambiguous.append("%s also moved %s" % (d, dmoved))

        if ambiguous and not moved:
            findings.append(Finding(
                "E-AMBIGUOUSDATE", e["line"],
                "entry '%s' was reviewed the SAME DAY as contending work, and a bare "
                "date cannot say which came first" % e["id"],
                "; ".join(ambiguous) + " - re-attest with a precise timestamp"))
            continue

        if moved:
            findings.append(Finding(
                "E-STALEPROSE", e["line"],
                # Name the baseline the verdict actually used. "never reviewed" alone left
                # the author unable to tell WHICH instant the mover was compared against, and
                # that is the whole question when the entry is a day old.
                "entry '%s' rests on facts that moved after it was last reviewed (%s)"
                % (e["id"], rdate or _written),
                "; ".join(moved) + " - walk it and re-attest, naming what changed"))
        elif rdate and attestation:
            # An attestation exists. Is it a rubber stamp?
            if (RUBBER_STAMP_RE.match(attestation)
                    or len(attestation) < MIN_ATTESTATION_CHARS):
                findings.append(Finding(
                    "E-RUBBERSTAMP", e["line"],
                    "entry '%s' attestation says nothing: %r" % (e["id"], attestation[:50]),
                    "name WHAT changed and WHY the conclusion survives it, "
                    "or the check becomes compliance without thought"))

    for e in entries:
        if e.get("archived"):
            continue
        body_lines = e["body"].splitlines()[1:]
        _cold = bool(e.get("cold"))
        for off, raw in enumerate(body_lines):
            if not re.match(r"^\s*[-*+]\s|^\s*\d+\.\s", raw):
                continue
            txt = re.sub(r"`[^`]*`", "", raw)
            notdone = NOTDONE_MARK_RE.search(txt)
            done = DONE_MARK_RE.search(NOTDONE_MARK_RE.sub(" ", txt))

            if done and not notdone and not CHECKED_BOX_RE.search(raw):
                findings.append(Finding(
                    "W-STRIKEDONE", e["line"] + (0 if _cold else 1 + off),
                    "a done sub-item is not a checked checkbox, so it is not greyed out",
                    "`- [x] the thing` - green tick, GREY and strike-through, all native. "
                    "Not `~~ ~~`, which strikes without greying, and not a <span>, which "
                    "renders as visible literal text here"))

            if done and notdone:
                findings.append(Finding(
                    "E-MIXEDSTATE", e["line"] + (0 if _cold else 1 + off),
                    "one bullet asserts both '%s' and '%s', so its leading marker "
                    "cannot be true of everything under it"
                    % (done.group(0)[:18], notdone.group(0)[:18]),
                    "split it: one status and one owner per actionable item"))

    for e in entries:
        if e.get("archived"):
            continue
        if status_of(e["body"]) in PLATE_STATUS:
            if not re.search(r"\*\*Owner:\*\*", e["body"], re.I):
                findings.append(Finding(
                    "E-NOOWNER", e["line"],
                    "entry '%s' is not done and names no owner, so the human cannot tell "
                    "whether it is a request to them" % e["id"],
                    "add **Owner:** - the human's entries are the only class that costs them anything"))

    # --- THE HUMAN'S CLARITY CHECKS ---
    _gov_of = _governing_outside_fences(lines)      # once: _governing_section rescans per entry
    for e in entries:
        if e.get("archived"):
            continue
        st = status_of(e["body"])
        if not st:
            continue

        governing = _gov_of[e["line"] - 1]
        in_live = is_active_section(e["section"])
        if not in_live and governing and governing.split(".")[0] in ("2", "3"):
            in_live = True
        _boxes = (open_boxes(e["body"]) if st in TERMINAL_STATUS
                  and not (governing or "").startswith("99") else [])
        if _boxes:
            findings.append(Finding(
                "E-DONEOPENBOX", e["line"] + _boxes[0][0],
                "'%s' is %s while %d box%s still open: %s"
                % (e["id"], st, len(_boxes), " is" if len(_boxes) == 1 else "es are",
                   _boxes[0][1].strip()[:120]),
                "tick each box that is done (`- [x]`), or reopen the entry with orchdoc.py "
                "resolve --doc <doc> <id> --status OPEN"))
        if (st in LIVE_STATUS and not (governing or "").startswith("99")
                and not open_boxes(e["body"])):
            findings.append(Finding(
                "W-OPENNOBOX", e["line"],
                "entry '%s' is %s but has no unticked `- [ ]` box for the work it still owes"
                % (e["id"], st),
                "add a box for each piece of remaining work (`- [ ] <who owes it>: <what>`), or "
                "resolve the entry with orchdoc.py resolve --doc <doc> <id>"))
        if st in TERMINAL_STATUS and in_live:
            _held = archive_holds(e["body"], _stopsign_ok, e["id"]) is not None
            findings.append(Finding(
                "E-DONEINACTIVE", e["line"],
                "'%s' is %s but sits under '%s', which promises live items"
                % (e["id"], st, (e["section"] or "")[:40]),
                ("archive will hold it back: tick or strike its open sub-items, or reopen it "
                 "with orchdoc.py resolve --doc <doc> <id> --status OPEN")
                if _held else
                "move it to a resolved section: orchdoc.py archive --doc <doc>"))

        # The heading marker is DERIVED from the field, so it cannot contradict it.
        want = STATUS_MARKER.get(st)
        head = e["title"]
        if want and want not in head:
            wrong = [m for m in STATUS_MARKER.values() if m != want and m in head]
            findings.append(Finding(
                "E-MARKERDRIFT", e["line"],
                "'%s' is %s but its heading %s"
                % (e["id"], st,
                   "carries a different marker" if wrong else "carries no marker"),
                "orchdoc.py normalize --doc <doc> regenerates markers from the field"))

        needle_fence = False
        for off, raw in enumerate((e.get("body") or "").splitlines(), start=0):
            if raw.lstrip().startswith("```"):
                needle_fence = not needle_fence
                continue
            if needle_fence or raw.startswith("    ") or raw.startswith("\t"):
                continue
            for m in NEEDLE_WITH_SPACE_RE.finditer(raw):
                cited_file, needle, tail = (m.group(1), m.group(2), m.group(3)) if m.group(1) \
                    else (m.group(4), m.group(5), m.group(6))
                # Resolved against every root a citation may live under, not only the
                # workspace: a `memory/...` citation lives in the memory clone, and the
                # workspace-only test exempted every one of them. See resolve_cited_path.
                if resolve_cited_path(cited_file) is None:
                    continue                 # an ellipsis or an example, not a live citation
                findings.append(Finding(
                    "E-NEEDLESPACE", e["line"] + off,
                    "citation `%s#%s%s` - the needle contains a space, so the WHOLE citation is "
                    "dropped and this entry is not narrowed at all"
                    % (cited_file[:40], needle, tail[:12]),
                    "use a space-free needle. Prefer a CONTENT word over an id: `#tripled` beats "
                    "`#X6 -` - it excludes the X60-X69 siblings AND catches edits to the text. Text with spaces or "
                    "punctuation can be quoted: `path.md#\"two words\"`"))

    # --- WALLS OF TEXT (advisory) ---
    para, pstart = [], 0
    in_fence2 = False

    def _flush(para, pstart):
        if not para:
            return
        joined = " ".join(para)
        if joined.lstrip().startswith(("|", ">", "#", "-", "*")):
            return
        if len(joined) > WALL_CHARS:
            findings.append(Finding(
                "W-WALLOFTEXT", pstart,
                "paragraph is %d characters with no breaks" % len(joined),
                "split it: blank lines and real list items, not inline separators"))
        if len(INLINE_ENUM_RE.findall(joined)) >= INLINE_ENUM_MIN:
            findings.append(Finding(
                "W-INLINEENUM", pstart,
                "an enumeration is buried mid-paragraph",
                "put each item on its own line as a real list"))

    for i, raw in enumerate(lines, start=1):
        if raw.lstrip().startswith("```"):
            in_fence2 = not in_fence2
            continue
        if in_fence2:
            continue
        if len(FAKE_BULLET_RE.findall(raw)) >= FAKE_BULLET_MIN and len(raw) > 160:
            findings.append(Finding(
                "W-FAKEBULLETS", i,
                "a middle-dot separator is used as a pseudo-bullet %d times"
                % len(FAKE_BULLET_RE.findall(raw)),
                "it does not render as a list - use '- ' after a line break"))
        if raw.strip():
            if not para:
                pstart = i
            para.append(raw.strip())
        else:
            _flush(para, pstart)
            para = []
    _flush(para, pstart)

    # --- RECORDED OVERRIDES: outstanding, and their reasons held to the same bar ---
    for code, who, when, reason in overrides_in(text):
        if not reason or RUBBER_STAMP_RE.match(reason) or len(reason) < MIN_ATTESTATION_CHARS:
            findings.append(Finding(
                "E-RUBBERSTAMP", 0,
                "override of %s by %s gives no real reason: %r" % (code, who, reason[:40]),
                "an override reason held to a lower bar than an attestation becomes "
                "'needed to ship' within a week"))
        else:
            findings.append(Finding(
                "W-OVERRIDE", 0,
                "%s is overridden by %s since %s" % (code, who, when[:16]),
                reason[:96]))

    # --- W-UNFALSIFIABLE: an attestation that SOUNDS verified but names no falsifier ---
    for e in entries:
        if e.get("archived"):
            continue
        _rd, att = reviewed_of(e["body"])
        if not att or not VERIFY_LANGUAGE_RE.search(att):
            continue
        if HUMAN_RULING_RE.search(att):
            continue        # a ruling, not a measurement: nothing could falsify it
        if not FALSIFIER_RE.search(att):
            findings.append(Finding(
                "W-UNFALSIFIABLE", e["line"],
                "'%s' claims verification but names nothing that would have shown "
                "otherwise" % e["id"],
                "an oracle for the wrong question is still a proxy - say what would "
                "have come back the other way"))

    if _wants("W-PRIOPROPOSAL"):
        import priority as _prio_chk
        for e in entries:
            if e.get("archived"):
                continue
            _pp = _prio_chk.proposal_of(e["body"])
            if _pp and _pp[0] in _prio_chk.PROPOSE_LEVELS \
                    and not _prio_chk.proposed_level(e["body"]):
                findings.append(Finding(
                    "W-PRIOPROPOSAL", e["line"],
                    "'%s' proposes %s with no valid category and what it blocks, so it does "
                    "not rank" % (e["id"], _pp[0]),
                    "orchdoc.py priority %s --doc <oN> --level %s --category <%s> --why "
                    "\"<what it blocks>\" --commit"
                    % (e["id"], _pp[0].lower(), "|".join(_prio_chk.CATEGORIES))))

    want_num = None
    m = re.search(r"ORCHESTRATOR-DECISIONS-(o\d+)", str(path))
    if m:
        want_num = m.group(1)
    h1 = next((l for l in lines[:40] if l.startswith("# ")), None)
    if want_num:
        if h1 is None:
            findings.append(Finding(
                "E-TITLE", 1, "no H1 identity line",
                "orchdoc.py scaffold --doc %s writes it" % want_num))
        else:
            tm = TITLE_RE.match(h1)
            if not tm:
                findings.append(Finding(
                    "E-TITLE", lines.index(h1) + 1,
                    "H1 is not the canonical identity line",
                    "expected: %s" % canonical_title(want_num, "(role)")))
            elif tm.group(1).lower() != want_num.lower():
                findings.append(Finding(
                    "E-TITLE", lines.index(h1) + 1,
                    "H1 says %s but the file is %s" % (tm.group(1), want_num),
                    "a doc naming the wrong orchestrator routes readers to the wrong session"))

    _today = _dt.date.today().isoformat()
    for e in entries:
        for m in re.finditer(
                r"\*\*(Attested-by|Reviewed|Recorded|Resolved|Opened)"
                r":\*\*[^\n]*?(\d{4}-\d{2}-\d{2})", e["body"]):
            if m.group(2) > _today:
                findings.append(Finding(
                    "E-FUTUREDATE", e["line"],
                    "entry '%s' is attested %s, which is AFTER today (%s)"
                    % (e["id"], m.group(2), _today),
                    "a date that has not happened cannot attest to work that has"))
                break

    for i, ln in enumerate(lines):
        m = re.match(r"^###\s+(?:\W+\s*)?([A-Za-z][\w.-]{0,6})\s*[-–:]", ln)
        if not m:
            continue
        tok = m.group(1)
        if ID_RE.match(tok) or not re.match(r"^[A-Z]{1,3}[-\d]", tok):
            continue
        if ARCHIVED_ID_RE.search(ln):
            continue
        findings.append(Finding(
            "E-BADID", i + 1,
            "heading looks like an entry but '%s' is not a valid id, so it is INVISIBLE "
            "to check and to the generated index" % tok,
            "ids are LETTERS then DIGITS - not '%s'" % tok))

    for e in entries:
        if e.get("archived") or not re.match(r"^T\d+$", e["id"]):
            continue
        sec = (e.get("section") or "").lstrip("# ")
        here = re.match(r"^§\s*([\d.]+)", sec)
        if not here or here.group(1).split(".")[0] in ("2", "99"):
            continue
        findings.append(Finding(
            "E-WRONGSECTION", e["line"],
            "%s uses the T namespace but sits in §%s - T<n> is THE HUMAN'S to-do list, so a T id "
            "outside §2.3 means 'T9903' points at two different things depending on who says it"
            % (e["id"], here.group(1)),
            "an orchestrator's own work is W<n> in §3. Rename this entry to W<n>, or move it "
            "to §2.3 if it is genuinely an ask for the human"))

    _parent_heads = [(i, m.group(1)) for i, l in enumerate(lines)
                     if (m := SECTION_RE.match(l)) and "." not in m.group(1)]
    _all_heads = [(i, m.group(1)) for i, l in enumerate(lines) if (m := SECTION_RE.match(l))]
    for ln, num in _parent_heads:
        sub = next((h for h in _all_heads
                    if h[0] > ln and h[1].startswith(num + ".")), None)
        if not sub:
            continue                     # no subsections: the body is legitimately its own
        stray = [i + 1 for i in range(ln + 1, sub[0])
                 if re.match(r"^#{3,4}\s", lines[i])]
        asks = [i + 1 for i in range(ln + 1, sub[0])
                if re.match(r"^[-*+]\s", lines[i])]
        if stray or asks:
            what = []
            if stray:
                what.append("%d entr(ies)" % len(stray))
            if asks:
                what.append("%d loose bullet(s)" % len(asks))
            findings.append(Finding(
                "E-LOOSEINPARENT", ln + 1,
                "§%s holds %s in its own body, above §%s - a loose bullet belongs to NO entry, "
                "so every check here (which is triggered by an entry) is blind to it and it is "
                "never swept, statused or archived" % (num, " and ".join(what), sub[1]),
                "a section WITH subsections is a container: heading, and a description or index "
                "at most. Move each item into the subsection that owns it - a decision to §%s.1, "
                "a question to .2, a to-do to .3. Lines %s"
                % (num, ", ".join(str(n) for n in sorted(stray + asks)[:6]))))

    for e in entries:
        sec = (e.get("section") or "").lstrip("# ")
        if e.get("archived") or not sec.startswith("§2"):
            continue
        hits = []
        in_settled = False
        in_strike = False          # a ~~span~~ left open by the previous line
        for off, raw in enumerate(e["body"].splitlines()[1:], start=1):
            if STAMP_LINE_RE.match(raw):
                continue
            if NOTE_LINE_RE.match(raw.rstrip()):
                continue
            was_in_strike = in_strike
            if raw.count("~~") % 2:
                in_strike = not in_strike
            if was_in_strike:
                continue
            is_bullet = bool(re.match(r"^\s*(?:[-*+]|\d+\.)\s", raw))
            if is_bullet:
                in_settled = bool(CHECKED_BOX_RE.search(raw)
                                  or DONE_MARK_RE.search(NOTDONE_MARK_RE.sub(" ", raw))
                                  or re.match(r"^\s*[-*+]\s*~~", raw))
                if in_settled:
                    continue
            elif in_settled and raw.startswith((" ", "\t")) and raw.strip():
                continue
            elif not raw.strip():
                in_settled = False
            _clean = re.sub(r"`[^`]*`", "", raw)
            m = PLATE_HISTORY_RE.search(_clean)
            if m and _clean[m.start():].split(".")[0].rstrip().endswith("?"):
                m = None
            if m:
                hits.append((e["line"] + off, m.group(0)[:22]))
        if hits:
            findings.append(Finding(
                "E-PLATEHISTORY", e["line"],
                "%s is on the human's plate but carries %d line(s) of reasoning HISTORY, so the "
                "decision the human has to make is buried in how it got here" % (e["id"], len(hits)),
                "a §2 entry answers two questions and stops - what do you need to decide, and "
                "the minimum needed to decide it, plus a recommendation. Move the history to a "
                "finding and leave a pointer. At: %s"
                % ", ".join("L%d(%s)" % (n, w) for n, w in hits[:4])))

    _live = without_attestations(text)
    if "TODO: one paragraph" in _live:
        _ln = next((i + 1 for i, l in enumerate(_live.split("\n"))
                    if "TODO: one paragraph" in l), 1)
        findings.append(Finding(
            "E-STUBLEFT", _ln,
            "the scaffold's Purpose placeholder is still here, so the doc opens by telling "
            "its reader it was never finished",
            "one paragraph, authored - what this orchestrator is FOR. It is the only part of "
            "the spine that cannot be generated, which is why it is the part that gets left"))

    _span1 = section_span(lines, "1") if _wants("E-EMPTYLINKS") else None
    if _span1:
        _body1 = [l for l in lines[_span1[0] + 1:_span1[1]]
                  if l.strip() and not re.fullmatch(r"_.*_", l.strip())]
        _assets = {}
        if not _body1:      # the finding below needs an empty §1, so the harvest is skipped otherwise
            try:
                # A note (a quoted line) and the title of a Reader file-note entry cite a file the
                # person pointed at; they are not the doc's own list of what it owns.
                _assets = harvest_assets(
                    [l for l in lines if not l.lstrip().startswith(">")
                     and "Notes on the file " not in l], path)
            except Exception:
                _assets = {}
        _real = {k: v for k, v in _assets.items() if v.get("exists") is not False}
        if not _body1 and _real:
            findings.append(Finding(
                "E-EMPTYLINKS", _span1[0] + 1,
                "§1 is empty while this doc cites %d resolvable asset(s) in its own prose, so "
                "it claims to list every doc and URL this orchestrator owns and lists none"
                % len(_real),
                "orchdoc.py links --doc <doc> harvests them and proposes the table - §1 is a "
                "COLLECTION task, not an authoring one"))

    _SHAPE_OK = re.compile(r"^[A-Z]{1,3}\d+$")
    for e in entries:
        eid = e["id"]
        if not _SHAPE_OK.match(eid):
            findings.append(Finding(
                "E-IDSHAPE", e["line"],
                "'%s' is not the canonical id form, so the workspace has several ways to name "
                "the same kind of thing" % eid,
                "ids are PREFIX + NUMBER then a summary in the title: "
                "`D9907 - pick a layout`, not `D-PAUSE`. There is no automated rename, on purpose: "
                "the references live in other orchestrators' docs, so renaming is a "
                "cross-doc change one doc cannot safely finish. Propose the new id to the "
                "docs that cite it, then edit both sides together."))
            continue
    findings.extend(id_order_findings(entries, path))

    # --- E-CONFLICT: unresolved merge-conflict markers ---
    #
    # A doc containing "<<<<<<<" / "=======" / ">>>>>>>" has TWO versions of some entry in
    # it and no one has chosen. Every status the tool then reports is drawn from whichever
    # side happened to come first - a confident answer computed from an unresolved file.
    for i, ln in enumerate(lines):
        if re.match(r"^(<{7}|>{7})\s", ln) or re.match(r"^={7}$", ln):
            findings.append(Finding(
                "E-CONFLICT", i + 1,
                "unresolved merge-conflict marker - this doc holds two versions and "
                "every status read from it is arbitrary",
                "resolve the conflict before trusting anything in this file"))
            break

    for num, title, note in (SCHEMA_SECTIONS if _wants("W-EMPTYPROMISE") else ()):
        if num != "1":
            continue
        sp = section_span(lines, num)
        if not sp:
            continue
        body = [l for l in lines[sp[0] + 1:sp[1]]
                if l.strip() and not re.fullmatch(r"_.*_", l.strip())]
        if body:
            continue
        cited = harvest_assets(lines, path)
        if len(cited) >= 3:
            findings.append(Finding(
                "W-EMPTYPROMISE", sp[0] + 1,
                "§1 promises 'every doc and URL this orchestrator owns' and is EMPTY, "
                "while this doc cites %d asset(s) elsewhere" % len(cited),
                "run `orchdoc.py links --doc <doc>` - it harvests them and prints a "
                "paste-ready table; §1 is a COLLECTION task, not an authoring one"))

    own_ids = {e["id"] for e in entries}
    in_fence = False
    for i, ln in enumerate(lines_live):
        if ln.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or ln.lstrip().startswith("<!--"):
            continue                      # generated audit records are not claims
        probe = re.sub(r"`[^`]*`", "", ln)
        probe = re.sub(r"[\"“‘'][^\"”’']{0,90}[\"”’']", "", probe)
        for m in re.finditer(
                r"\*{0,2}(?<![A-Z][A-Z]-)([A-Z]{1,3}[-]?\d{1,3})\*{0,2}[^|\n]{0,18}?\(?\bline\s+(\d{1,4})\b",
                probe):
            eid, target = m.group(1), int(m.group(2))
            if eid not in own_ids:
                continue                  # a table row label is not an anchor
            span = probe[m.start():m.end()]
            if ARTIFACT_RE.search(span):
                continue                  # a reference into ANOTHER artifact
            if not (1 <= target <= len(lines)):
                findings.append(Finding(
                    "W-BADLINEREF", i + 1,
                    "points at line %d, past the end of the doc (%d lines)"
                    % (target, len(lines)),
                    "cite the heading; a line number rots on any edit above it"))
                continue
            window = "\n".join(lines[max(0, target - 2):target + 2])
            if not re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(eid), window):
                actual = [j + 1 for j, l2 in enumerate(lines)
                          if l2.startswith("#") and re.search(
                              r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(eid), l2)]
                findings.append(Finding(
                    "W-BADLINEREF", i + 1,
                    "says '%s ... line %d', but line %d does not contain %s%s"
                    % (eid, target, target, eid,
                       " (it is at line %d)" % actual[0] if actual else ""),
                    "name the heading instead - a line number rots on any edit above it"))

    h1s, _fence = [], False
    for i, l in enumerate(lines):
        if l.lstrip().startswith("```"):
            _fence = not _fence
            continue
        if not _fence and l.startswith("# "):
            h1s.append(i)
    if len(h1s) > 1:
        findings.append(Finding(
            "E-ONEH1", h1s[1] + 1,
            "%d H1 headings; a second reads as a second DOCUMENT title" % len(h1s),
            "put the role in the same heading: %s" % canonical_title("oN", "(role)")))

    nums = []
    for ln in lines:
        m = SECTION_RE.match(ln)
        if m:
            nums.append(m.group(1))
    if not nums and re.search(r"ORCHESTRATOR-DECISIONS-", os.path.basename(str(path))):
        findings.append(Finding(
            "E-LEGACYDOC", 1,
            "this doc has NO §-numbered sections, so the schema invariants cannot run on it - "
            "it is not passing them, it is exempt from them",
            "orchdoc.py migrate --doc <doc> brings it onto the spine without losing content; "
            "until then most of what `check` reports about other docs is silent about this one"))

    if nums:                      # only judge docs that have opted into the schema
        want = [n for n, _t, _d in SCHEMA_SECTIONS]
        missing = [n for n in want if n not in nums and n not in OPTIONAL_SECTIONS]
        if missing:
            findings.append(Finding(
                "E-SCHEMA", 0,
                "missing schema section(s): %s" % ", ".join(missing),
                "orchdoc.py scaffold --doc <doc> writes the canonical spine"))
        # ORDER is checked across EVERY numbered section, including custom ones - that is
        # what makes "COMPLETED is at the bottom" true rather than merely intended, since
        # 99 sorts below anything an orchestrator adds in 6 to 98.
        ordered = list(nums)
        if ordered != sorted(ordered, key=lambda x: [int(p) for p in x.split(".")]):
            findings.append(Finding(
                "E-SCHEMA", 0,
                "schema sections are out of canonical order",
                "a numbered spine is only an anchor if the numbers ascend"))

    kinds = defaultdict(set)
    for e in entries:
        if e.get("archived"):
            continue
        m = re.match(r"^([A-Z]+)", e["id"])
        if not m:
            continue
        sec = e["section"]
        sm = SECTION_RE.match(sec if sec.lstrip().startswith("#") else "## " + sec)
        if sm and sm.group(1).split(".")[0] == ARCHIVE_SECTION:
            continue                      # archived-by-schema: not part of the live group
        kinds[m.group(1)[0]].add(sec)
    for prefix, label in KIND_ORDER:
        secs = kinds.get(prefix, set())
        if len(secs) > 1:
            findings.append(Finding(
                "E-SCATTERED", 0,
                "'%s' entries are spread across %d sections, so a human cannot find "
                "them by scrolling to one place" % (prefix, len(secs)),
                "put them all under one section (%s): %s"
                % (label, "; ".join(sorted(s[:38] for s in secs)))))

    _span, _why = plate_span(lines)
    if _why:
        findings.append(Finding("E-BADMARKER", 0, _why,
                                "readers cannot agree where derived content begins"))
    elif _span:
        try:
            start, stop = _span
            rendered = lines[start:stop + 1]
            expected = build_plate_block([dict(e, body=e.get("raw_body", e["body"]))
                                          for e in entries], lines)
            if rendered != expected:
                findings.append(Finding(
                    "E-PLATEDRIFT", start + 1,
                    "the generated index does not match what regeneration produces",
                    "hand-edited or stale; run `orchdoc.py plate --doc <doc>`"))
        except ValueError:
            pass

    for e in entries:
        if e.get("archived") and not e.get("id_demoted"):
            findings.append(Finding(
                "E-ARCHIVEDMARKER", e["line"],
                "archived entry still carries the live-looking id '%s' at the FRONT of its "
                "heading" % e["id"],
                "move the id into the archive suffix - `_(was %s - RESOLVED)_` - rather than "
                "deleting it; the id must stay readable or every commit trailer naming this "
                "entry becomes a dangling pointer" % e["id"]))

    for i, raw in enumerate(lines, start=1):
        m = re.match(r"^#{1,6}\s+(.*)$", raw)
        if not m:
            continue
        _suf = ARCHIVED_ID_RE.search(m.group(1))
        _lead = ID_RE.match(strip_decoration(m.group(1)))
        if _suf and _lead and _lead.group(1) != _suf.group(1):
            findings.append(Finding(
                "E-ARCHIVEDMARKER", i,
                "this heading names TWO entries - '%s' at the front and '%s' in its archive "
                "suffix - so the parser reads it as a live '%s' and '%s' resolves to nothing"
                % (_lead.group(1), _suf.group(1), _lead.group(1), _suf.group(1)),
                "the archived id is the real one. Lead the title with its status word - "
                "`### %s - %s` - so the front of the heading cannot parse as an id"
                % (status_of("\n".join(lines[i - 1:i + 6])) or "DONE", m.group(1)[:40])))

    # --- E-SELFCLAIM: a heading must not make a claim about its own contents ---
    for s in sections:
        hit = False
        for pat, why in SELF_CLAIM_PATTERNS:
            if pat.search(s["title"]):
                findings.append(Finding(
                    "E-SELFCLAIM", s["line"],
                    "section heading %s" % why,
                    s["title"][:100]))
                hit = True
                break
        if hit:
            continue
        parts = HEADING_SPLIT_RE.split(strip_decoration(s["title"]), maxsplit=1)
        if len(parts) > 1:
            tail = parts[1]
            lead = " ".join(tail.split()[:2])
            m = (HEADING_STATE_RE.search(lead) or HEADING_COUNT_RE.search(tail)
                 or HEADING_DATED_CLAIM_RE.search(s["title"]))
            if m:
                findings.append(Finding(
                    "E-SELFCLAIM", s["line"],
                    "section heading asserts a state or count ('%s'), which drifts silently"
                    % m.group(0),
                    s["title"][:100]))

    # --- Per-line scans, skipping fenced code ---
    sha_candidates, repo_cites = [], []
    in_fence = False
    for i, raw in enumerate(lines_live, start=1):
        if raw.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue


        m = LINE_CITE_RE.search(raw)
        if m and "line" in m.group(0).lower():
            findings.append(Finding(
                "W-LINECITE", i, "citation by line number rots on any edit above it",
                raw.strip()[:90]))

        # A hex string the surrounding words identify as a content hash is not a commit
        # citation at all, so it is neither a rot risk nor a dead pointer. Classify by
        # context, never by shape alone.
        if NOT_A_COMMIT_RE.search(raw):
            continue
        repo_cites.extend((i,) + c for c in repo_shas(raw))
        for sm in SHA_CITE_RE.finditer(raw):
            tok = sm.group(1)
            if is_deployment_id(raw, sm.start(), tok):
                break
            if len(tok) >= 7 and SHA_HAS_LETTER.search(tok):
                sha_candidates.append((i, tok))
                break  # one candidate per line is enough

    if sha_candidates and _wants("E-DEADREF", "W-CLOUDREF", "W-SHACITE", "E-REFLOOKUP"):
        toks = [t for _, t in sha_candidates]
        resolved = [False] * len(toks)
        settled = False
        lookup_failed = []
        # Retries are shared by the whole batch, not given per store. git_stdin waits 60 seconds
        # and the machine can be at 100% CPU, so this cap holds them to 2 minutes added in all.
        retries = 2
        for group in object_store_groups([r for r in citable_repos() if (r / ".git").exists()]):
            pending = [i for i, ok in enumerate(resolved) if not ok]
            if not pending:
                break
            probe = "\n".join("%s^{commit}" % toks[i] for i in pending) + "\n"
            failure = None
            for repo in group[:3]:
                while True:
                    rc, out, err = git_stdin(["cat-file", "--batch-check"], probe, cwd=repo)
                    rows = out.splitlines()
                    no_repo = "not a git repository" in err or "invalid gitfile" in err
                    if len(rows) == len(pending) or no_repo or retries <= 0:
                        break
                    retries -= 1
                if len(rows) != len(pending):
                    # A lone folder git says is no repo (say a worktree whose admin dir was removed)
                    # holds nothing and never recovers, so it must not turn a dead ref into "try
                    # again". A checkout of a store others share says nothing about that store.
                    if not no_repo or len(group) > 1:
                        failure = "%s: %s" % (repo.name, (err or "rc=%s, %d of %d rows"
                                                          % (rc, len(rows), len(pending)))[:80])
                    continue
                settled = True
                for i, ln in zip(pending, rows):
                    if "missing" not in ln:
                        resolved[i] = True
                break
            else:
                if failure:
                    lookup_failed.append(failure)
        if not settled:
            resolved = [True] * len(toks)  # cannot settle it: do not accuse
        _limits = ref_settle_limits() if (cloud_mode() and not all(resolved)) else ""
        for (lineno, tok), ok in zip(sha_candidates, resolved):
            if ok:
                findings.append(Finding(
                    "W-SHACITE", lineno,
                    "citation by commit SHA rots on rebase; cite the commit SUBJECT",
                    tok))
            elif _limits:
                findings.append(Finding(
                    "W-CLOUDREF", lineno,
                    "cited commit resolves in no repo reachable from here - NOT reported "
                    "as dead, because this environment cannot settle it",
                    "%s - %s" % (tok, _limits)))
            elif lookup_failed:
                findings.append(Finding(
                    "E-REFLOOKUP", lineno,
                    "could not check this cited commit: git failed in a repo that may hold "
                    "it - NOT reported as dead; run the check again",
                    "%s - %s" % (tok, "; ".join(lookup_failed)[:300])))
            else:
                findings.append(Finding(
                    "E-DEADREF", lineno,
                    "cited commit does not resolve - the pointer is already dead",
                    "%s - if it is only on GitHub (a merged PR's head), write `repo@sha`" % tok))

    if repo_cites and _wants("E-DEADREPOREF", "W-REPOREF"):
        findings.extend(repo_ref_findings(repo_cites))

    for e in entries:
        st_any = status_of(e["body"])
        if st_any is not None and st_any not in VALID_STATUS:
            if not (DECISION_SECTION_RE.search(e["section"])
                    or DECISION_SECTION_RE.search(e["title"])):
                findings.append(Finding(
                    "E-BADSTATUS", e["line"],
                    "entry '%s' has Status '%s', which is not a status - it parses, so "
                    "every generated view silently DROPS this entry" % (e["id"], st_any),
                    "use one of: %s" % ", ".join(sorted(VALID_STATUS))))

    _cold = None
    for e in entries:
        if DECISION_SECTION_RE.search(e["section"]) or DECISION_SECTION_RE.search(e["title"]):
            st = status_of(e["body"])
            if st is None and "\n" not in e["body"].strip():
                if _cold is None:
                    _craw, _cb, _co, _cbad = read_cold_file(path)
                    _cold = {} if _cbad else _cb
                _blk = _cold.get(e["id"])
                if _blk and _blk[0] == lines[e["line"] - 1]:
                    st = status_of("\n".join(_blk))
            if st is not None and st not in VALID_STATUS:
                findings.append(Finding(
                    "E-BADSTATUS", e["line"],
                    "entry '%s' has a Status field whose value '%s' is not a status - "
                    "it parses, so the gate passed it and the entry vanished from the "
                    "generated index" % (e["id"], st),
                    "use one of: %s" % ", ".join(sorted(VALID_STATUS))))
            elif st is None:
                findings.append(Finding(
                    "E-NOSTATUS", e["line"],
                    "decision entry '%s' has no machine-readable Status field" % e["id"],
                    "add a line reading:  %s" % STATUS_CANONICAL))
        elif (e.get("id") and not e.get("archived") and is_plate_section(e["section"])
              and status_of(e["body"]) is None):
            findings.append(Finding(
                "E-NOSTATUSALL", e["line"],
                "entry '%s' under %s has no machine-readable Status field, so the generated "
                "plate leaves it off" % (e["id"], e["section"]),
                "add a line reading:  %s" % STATUS_CANONICAL))

    _pic_reported = {}
    _guard_found = (copy_guard_findings(_copy_guard_doc, entries, lines, reported=_pic_reported)
                    if _wants("E-COPYBYLINK", "E-IMAGEBYPATH", "W-PASTEDRIFT",
                              "W-PICTURENOTSHOWN") else [])
    for e in (entries if _wants("E-PICTUREPAGE", "W-PICTURENOTSHOWN") else ()):
        if e.get("archived") or status_of(e["body"]) in TERMINAL_STATUS:
            continue
        try:
            _live = without_attestations(e["body"])
            _pages = [] if pictures_blocks(_live) else picture_pages(_live)
            _bare = pictures_not_shown(_live) if owner_is_human(e["body"]) else []
            _named = _pic_reported.get(e["line"], set())
            _bare = [(w, p) for w, p in _bare if os.path.normcase(str(p)) not in _named]
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-PICTUREPAGE could not run on %s %s: %s\n"
                             % (path.name, e["id"], str(_e)[:160]))
            continue
        for _raw, _page, _pics in _pages[:1]:
            findings.append(Finding(
                "E-PICTUREPAGE", e["line"],
                "%s sends the human to a separate page of %d picture%s instead of showing them in "
                "the entry: %s" % (e["id"], len(_pics), "" if len(_pics) == 1 else "s", _raw),
                "put them in a **Pictures:** block; `orchdoc.py pictures <page>` prints it"))
        if _bare:
            findings.append(Finding(
                "W-PICTURENOTSHOWN", e["line"],
                "%s names %d picture%s for the human by path without showing %s: %s"
                % (e["id"], len(_bare), "" if len(_bare) == 1 else "s",
                   "it" if len(_bare) == 1 else "them", _bare[0][0]),
                "show it: ![what it shows](path), or several in a **Pictures:** block"))

    for e in (entries if _wants("E-WORDSELSEWHERE") else ()):
        try:
            if not _words_elsewhere_applies(e):
                continue
            _hits = words_sent_elsewhere(without_attestations(e["body"]))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-WORDSELSEWHERE could not run on %s %s: %s\n"
                             % (path.name, e["id"], str(_e)[:160]))
            continue
        if _hits:
            findings.append(Finding(
                "E-WORDSELSEWHERE", e["line"],
                "%s sends the human to a PR, branch or file to read words instead of quoting them: %s"
                % (e["id"], _hits[0][:200]),
                "quote the words in the entry, numbered, each labelled with where it shows; "
                "the PR or file may follow as the source. A document with its own Reader page is the exception: "
                "link that page instead"))

    if _wants("W-ASKNOTBOX", "W-ASKNOREC"):
        try:
            findings.extend(ask_shape_findings(entries, lines_live, fz=fenced_lines(lines)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] W-ASKNOTBOX could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants("E-NOAPPROVE"):
        try:
            findings.extend(noapprove_findings(entries, lines_live, fz=fenced_lines(lines)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-NOAPPROVE could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants("E-STUBASK"):
        try:
            findings.extend(stubask_findings(entries, lines_live, fz=fenced_lines(lines)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-STUBASK could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants("E-ASKELSEWHERE"):
        try:
            _own = re.search(r"-(o\d+)\.md$", path.name)
            if _own:
                findings.extend(askelsewhere_findings(entries, lines_live, _own.group(1),
                                                      fz=fenced_lines(lines)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-ASKELSEWHERE could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants("E-LONGPASSAGE", "E-LONGENTRY"):
        try:
            findings.extend(plate_length_findings(lines_live, doc=path, fz=fenced_lines(lines)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-LONGPASSAGE could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants("E-NOTOWNERS", "W-NOTOWNERS", "W-DECIDESELF"):
        try:
            findings.extend(owner_ask_findings(path))
        except Exception as _e:
            sys.stderr.write("[orchdoc] E-NOTOWNERS could not run on %s: %s\n"
                             % (path.name, str(_e)[:160]))


    if _wants("W-UNLISTED"):
        try:
            findings.extend(unlisted_resource_findings(lines, path))
        except Exception as _e:
            sys.stderr.write("orchdoc check: W-UNLISTED not computed for %s: %s\n"
                             % (path.name, str(_e)[:160]))

    if _wants(*LANDING_WARN):
        try:
            findings.extend(landing_warnings_for(path))
        except Exception as _e:
            sys.stderr.write("[orchdoc] %s could not run on %s: %s\n"
                             % (", ".join(sorted(LANDING_WARN)), path.name, str(_e)[:160]))

    if _wants("W-PICUNTRACKED"):
        try:
            _by_line = sorted(entries, key=lambda x: x["line"])
            for _i, _u, _rel in _untracked_embeds(PROJECTS, lines):
                _own = [x for x in _by_line if x["line"] - 1 <= _i]
                _eid = _own[-1]["id"] if _own else "<entry id>"
                _p = (Path(PROJECTS).resolve() / _rel)
                findings.append(Finding(
                    "W-PICUNTRACKED", _i + 1,
                    "%s embeds %s, a picture git neither tracks nor ignores, so it will not "
                    "land on main with this doc (no ref on the remote holds it)"
                    % (_eid, _rel),
                    "%s; or keep the file where it is and commit it: git add %s"
                    % (_command_or_why(_doc_slug(_copy_guard_doc.name), _eid, _p), _rel)))
        except Exception as _e:
            sys.stderr.write("[orchdoc] W-PICUNTRACKED could not run on %s: %s\n"
                             % (_copy_guard_doc.name, str(_e)[:160]))

    if _wants("W-ORCHNOTE"):
        try:
            for _n in parse_notes("\n".join(lines)):
                if _ORCH_CALLER_RE.match(_n["who"]):
                    findings.append(Finding(
                        "W-ORCHNOTE", _n["line"],
                        "note %s is labelled from %s; notes are the human's, not a session's"
                        % (_n["nid"], _n["who"]),
                        "move any status into the entry body (ticked box or dated line), any "
                        "question into its own Q entry (`add --kind question`), then: "
                        "orchdoc.py note --doc %s --note %s --delete"
                        % (_copy_guard_doc.name, _n["nid"])))
        except Exception as _e:
            sys.stderr.write("[orchdoc] W-ORCHNOTE could not run on %s: %s\n"
                             % (_copy_guard_doc.name, str(_e)[:160]))

    if _wants("W-RESOLVEDLINK"):
        try:
            findings.extend(resolved_link_findings(entries, lines, path))
        except Exception as _e:
            sys.stderr.write("[orchdoc] W-RESOLVEDLINK could not run on %s: %s\n"
                             % (_copy_guard_doc.name, str(_e)[:160]))

    findings.extend(_guard_found)

    try:
        findings.extend(wake_findings(path) if _wants("E-WAKESOTHERS") else ())
    except Exception as _e:
        sys.stderr.write("[orchdoc] E-WAKESOTHERS could not run on %s: %s\n"
                         % (path.name, str(_e)[:160]))

    try:
        findings.extend(prelabel_findings(path) if _wants("E-PRELABEL") else ())
    except Exception as _e:
        sys.stderr.write("[orchdoc] E-PRELABEL could not run on %s: %s\n"
                         % (path.name, str(_e)[:160]))

    try:
        findings.extend(buried_ask_findings(path) if _wants("E-BURIEDASK") else ())
    except Exception as _e:
        sys.stderr.write("[orchdoc] E-BURIEDASK could not run on %s: %s\n"
                         % (path.name, str(_e)[:160]))

    if _upkeep is not None and (CHECK_ONLY is None
                                or any(c.startswith("W-") for c in CHECK_ONLY)):  # the W- upkeep checks (orchdoc_upkeep.CODES) - all advisory, never blocking
        findings.extend(_upkeep.check(path, lines, entries, sys.modules[__name__]))
    findings.sort(key=lambda f: (f.line, f.code))
    return findings
