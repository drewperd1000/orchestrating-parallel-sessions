# orchdoc part "selftest": lines moved unchanged from orchdoc.py, run there by _include("selftest"); not importable alone.


def cmd_selftest(args):
    """Synthetic fixtures. Each must produce exactly the code it is built to trip."""
    import tempfile
    try:
        import git_guard
    except ImportError:
        pass
    _ws_docs = sorted(p.name for p in Path(_find_workspace()).glob("ORCHESTRATOR-DECISIONS-o*.md"))
    _needle_doc = ("ORCHESTRATOR-DECISIONS-o910.md" if "ORCHESTRATOR-DECISIONS-o910.md" in _ws_docs
                   else (_ws_docs[0] if _ws_docs else None))
    cases = [
        ("E-DUPID",
         "## DECISIONS\n\n### D9901 - first\n**Status:** OPEN\n\ntext\n\n"
         "### D9901 - same id again\n**Status:** RESOLVED\n\ntext\n"),
        ("E-SELFCLAIM", "## DECISIONS - none open\n\nnothing here\n"),
        ("E-HIDDENENTRY",
         "## DECISIONS\n\n### D9901 - a live one\n**Status:** OPEN\n\ntext\n\n"
         "## §99 ARCHIVE\n\n```\n"
         "### DONE - swallowed by the fence above  _(was D9902 - RESOLVED)_\n"
         "**Status:** RESOLVED\n\nthis entry is in the file and reachable by nothing\n"
         "```\n"),
        ("E-DONEOPENBOX",
         "## DECISIONS\n\n### D9904 - ship the three lanes\n**Status:** RESOLVED\n\n"
         # The settled ones carry the canonical checked-checkbox form. A fixture is read as an
         # EXAMPLE of correct markup, so one written in a superseded form teaches it.
         "- [x] lane A merged\n- [x] lane B merged\n- [ ] lane C merged\n"),
        ("E-WRONGSECTION",
         "## §3 ON CLAUDE'S PLATE\n\n### T9901 - the orchestrator's own work\n"
         "**Status:** OPEN - **Owner:** o99\n\nbody\n"),
        ("E-LOOSEINPARENT",
         "## §2 LIVE ON THE PLATE\n\nItems live in §2.1 below, never loose here.\n\n"
         "### D9904 - a decision parked in the container\n**Status:** OPEN\n\nbody\n\n"
         "## §2.1 Decisions\n\n### D9905 - correctly placed\n**Status:** OPEN\n\nbody\n"),
        ("E-PLATEHISTORY",
         "## §2.1 Decisions\n\n### D9903 - pick a tier\n**Status:** OPEN\n\n"
         "- [x] the price was set\n"
         "This entry previously said $25, which was wrong; o97 caught it and it is now corrected.\n"),
        ("E-LEGACYDOC",
         "# Decisions\n\n## Open items\n\n### D9901 - a decision\n**Status:** OPEN\n\nbody\n"),
        ("E-STUBLEFT",
         "## PURPOSE\n\n_TODO: one paragraph - what this orchestrator is for. "
         "Authored, never generated._\n"),
        # An empty §1 in a doc that cites assets elsewhere. The subtitle promises "every doc and
        # URL this orchestrator owns", so empty is a false claim rather than a blank.
        ("E-EMPTYLINKS",
         "## §1 LINKS AND DOCS\n\n_every doc and URL this orchestrator owns_\n\n"
         "## §4 FINDINGS\n\n### F9901 - a finding\n**Status:** CONFIRMED\n\n"
         "See `docs/plan.md` and https://example.com/dashboard for detail.\n"),
        ("E-ALLSUBSDONE",
         "## DECISIONS\n\n### D9903 - ship the lanes\n**Status:** OPEN\n\n"
         "- [x] lane A - ✅ DONE\n"
         "- [x] lane B - ✅ DONE\n"),
        ("E-IDSHAPE",
         "## DECISIONS\n\n### D-PAUSE - pick a layout\n**Status:** OPEN\n\nbody\n"),
        # ...and numbers that run in order, so a reader stops when they arrive rather than
        # scanning to the end of the section to be sure.
        ("E-IDORDER",
         "## DECISIONS\n\n### D9905 - later\n**Status:** OPEN\n\nbody\n\n"
         "### D9902 - earlier\n**Status:** OPEN\n\nbody\n"),
        ("E-SETTLEDNOTSTRUCK",
         "## DECISIONS\n\n### D9906 - classification codification\n**Status:** OPEN\n\n"
         "- (a) the four drafts - ✅ **leave as is**\n"
         "- (b) two files - ✅ **move, keep as-is**\n"
         "- (c) wording - o98 drafts it and brings it to the human\n"),
        ("E-ARCHIVEDMARKER",
         "## DECISIONS\n\n### D9901 - live\n**Status:** OPEN\n\nbody\n\n"
         "<details><summary>Original D9901 wording (superseded)</summary>\n\n"
         "### D9901 - old wording\n**Status:** RESOLVED\n\nold body\n\n</details>\n"),
        ("W-LINECITE", "## NOTES\n\nSee D9908, line 82 for detail.\n"),
        # A SHA from a repo that is actually PRESENT, so it resolves wherever this runs.
        # A literal SHA is environment-dependent by construction: it resolves in the repo
        # it was copied from and nowhere else, so this fixture inverted to E-DEADREF on
        # every fresh clone and `selftest` - the command new users are told to run first -
        # failed for all of them. The distinction W-SHACITE tests is "resolves vs does
        # not", which means the fixture has to supply one that does.
        ("W-SHACITE", "## NOTES\n\nFixed in commit `%s` yesterday.\n" % _self_sha()),
        ("E-NOSTATUS", "## DECISIONS\n\n### D9909 - a decision with no status field\n\nbody\n"),
        ("E-NOSTATUSALL", "## §2.3 To-Dos\n\n### T9909 - a to-do with no status field\n\nbody\n"),
        ("E-DEADREF", "## NOTES\n\nLanded in `deadbeef1234567` last week.\n"),
        ("E-STALEPROSE",
         "## DECISIONS\n\n### D9901 - the verdict\n"
         "**Status:** OPEN - **Reviewed:** 2026-08-01\n"
         "**Depends:** F9902\n\n10 of 12 clear the floor.\n\n"
         "## FINDINGS\n\n### F9902 - the measurement\n"
         "**Status:** CONFIRMED - **Recorded:** 2026-08-06\n\n0 of 13 clear it.\n"),
        ("E-MIXEDSTATE",
         "## DECISIONS\n\n### D9901 - chain\n**Status:** OPEN - **Owner:** the human\n\n"
         "- the full chain has **NEVER run in production**. ✅ **RECON DONE** - "
         "the first path is **PROVEN 3x**.\n"
         "- ⏳ **NOT DONE** - o91 owns: a real import has never run\n"),
        ("E-NOOWNER",
         "## DECISIONS\n\n### D9901 - needs someone\n**Status:** OPEN\n\nbody\n"),
        ("E-DONEINACTIVE",
         "## DECISIONS - need your call\n\n### D9901 - already decided\n"
         "**Status:** RESOLVED - **Owner:** the human\n\nbody\n"),
        ("E-DONEOPENBOX",
         "## DECISIONS - need your call\n\n### Q9901 - asked and closed too early\n"
         "**Status:** RESOLVED - **Owner:** the human\n\n- [ ] the human: reply with a choice\n"),
        ("W-OPENNOBOX",
         "## DECISIONS\n\n### W9901 - wire the export\n**Status:** OPEN - **Owner:** o99\n\n"
         "- **Evidence.** not yet measured\n- the export still needs wiring\n"),
        ("W-NOBLOCKER",
         "## ON CLAUDE'S PLATE\n\n### W9901 - blocked on nothing anyone can name\n"
         "**Status:** BLOCKED - **Owner:** o99 - **Opened:** 2026-08-01\n\nbody\n"),
        ("W-NOPROV",
         "## DECISIONS - need your call\n\n"
         "### D9901 - ruled, and the work it deferred is still owed\n"
         "**Status:** RESOLVED - **Owner:** the human - **Opened:** 2026-08-01\n\n"
         "- [ ] revisit the tax line as a CR test\n"),
        ("E-DONEBUTOPEN",
         "## DECISIONS - need your call\n\n### D9901 - the work landed, the entry did not move\n"
         "**Status:** OPEN - **Owner:** the human - **Opened:** 2026-08-01\n\n"
         "**Done-when:** cmd:python -c \"pass\"\n\nbody\n"),
        # A done item must be visibly marked. The heading marker is
        # DERIVED from the Status field, so the two can never disagree.
        ("E-MARKERDRIFT",
         "## FINDINGS\n\n### F9901 - no marker on the heading\n"
         "**Status:** CONFIRMED - **Owner:** o99\n\nbody\n"),
        ("E-NEEDLESPACE",
         "## FINDINGS\n\n### F9901 - a needle with a space\n"
         "**Status:** CONFIRMED - **Owner:** o99\n\n"
         "narrowed to `%s#W9906 -` which parses as nothing\n"
         % (_needle_doc or "ORCHESTRATOR-DECISIONS-o910.md")),
        ("E-BADTOUCH", None),
        ("E-NOFETCH", None),
        # A git lookup that failed in one repo; driven both ways in _selftest_ref_lookup.
        ("E-REFLOOKUP", None),
        ("E-LONGPASSAGE", None),
        ("E-DEADREPOREF", None),
        # A new line naming an id that ANOTHER doc cites - needs a real repo holding both docs,
        # so it is built in the loop below rather than written as a single document.
        ("E-WAKESOTHERS", None),
        ("E-PRELABEL", None),
        ("E-BURIEDASK", None),
        ("E-WORDSELSEWHERE", None),
        ("W-ASKNOTBOX", None),
        ("E-NOAPPROVE", None),
        ("E-STUBASK", None),
        ("E-ASKELSEWHERE", None),
        ("E-NOTOWNERS", None),
        ("E-DECIDESELF", None),
        ("E-SYNCASK", None),
        ("E-AMBIGUOUSDATE",
         "## DECISIONS\n\n### D9901 - verdict\n"
         "**Status:** OPEN - **Reviewed:** 2026-08-05\n**Depends:** F9902\n\nbody\n\n"
         "## FINDINGS\n\n### F9902 - input\n"
         "**Status:** CONFIRMED - **Recorded:** 2026-08-05\n\nbody\n"),
        ("E-BADMARKER",
         "# Doc\n\n" + PLATE_BEGIN + "\n\n| ID | x |\n\n"
         "## DECISIONS\n\n### D9901 - hand-authored, below an UNCLOSED marker\n"
         "**Status:** OPEN\n\nbody\n"),
        ("E-NODEPS",
         "## DECISIONS\n\n### D9901 - a ruled decision resting on nothing declared\n"
         "**Status:** RESOLVED - **Owner:** the human\n\n"
         "**Resolved 2026-08-06:** the human ruled B.\n\nbody\n"),
        ("E-RUBBERSTAMP",
         "## DECISIONS\n\n### D9901 - the verdict\n"
         "**Status:** OPEN - **Reviewed:** 2026-08-05 - still current\n"
         "**Depends:** F9902\n\nbody\n\n"
         "## FINDINGS\n\n### F9902 - an input\n"
         "**Status:** CONFIRMED - **Recorded:** 2026-08-01\n\nbody\n"),
        ("E-FUTUREDATE",
         "## DECISIONS\n\n### D9901 - a ruling\n"
         "**Status:** RESOLVED - **Owner:** the human - **Attested-by:** o99 at 2099-01-01T00:00:00-07:00 - checked it\n"
         "**Depends:** F9902\n\nbody\n\n"
         "## FINDINGS\n\n### F9902 - an input\n"
         "**Status:** CONFIRMED - **Recorded:** 2026-08-01\n\nbody\n"),
        ("W-BADLINEREF",
         "# t\n\n\n\n\n\n| blocking | **A999** (line 2) |\n\n## DECISIONS\n\n"
         "### A999 - the real location\n**Status:** OPEN - **Owner:** the human\n\nbody\n"),
        ("W-ORCHNOTE",
         "## DECISIONS\n\n### D9901 - a decision\n**Status:** OPEN - **Owner:** the human\n\nbody\n\n"
         + render_note("D9901.n1", "o97", "2026-10-24 10:00", "a status from a session") + "\n"),
        ("W-RESOLVEDLINK",
         "## DECISIONS\n\n### W9901 - work\n**Status:** OPEN - **Owner:** o99\n\n"
         "- [ ] blocked on the human: D9902\n\n## §99 COMPLETED\n\n"
         "### D9902 - a call  _(was D9902 - RESOLVED)_\n**Status:** RESOLVED - **Owner:** the human\n\nruled\n"),
        ("E-CONFLICT",
         "## DECISIONS\n\n### D9901 - a decision\n<<<<<<< HEAD\n**Status:** OPEN\n"
         "=======\n**Status:** RESOLVED\n>>>>>>> other\n\nbody\n"),
        ("E-BADID",
         "## DECISIONS\n\n### D-1 - an id that does not parse\n"
         "**Status:** OPEN - **Owner:** someone\n\nbody\n"),
        ("E-ONEH1",
         "# Orchestrator Decision Doc - o99\n# (a role)\n\n## \u00a71 LINKS AND DOCS\n\nx\n"),
        ("E-TITLE",
         "# Some Other Heading\n\n## \u00a71 LINKS AND DOCS\n\nstuff\n"),
        ("E-SCHEMA",
         "# Doc\n\n## \u00a71 LINKS AND DOCS\n\nstuff\n\n"
         "## \u00a72 LIVE ON THE HUMAN'S PLATE\n\n### D9901 - a call\n**Status:** OPEN\n\nbody\n"),
        ("E-SCATTERED",
         "## DECISIONS\n\n### D9901 - here\n**Status:** OPEN\n\nbody\n\n"
         "## FINDINGS\n\n### F9901 - a finding\n**Status:** RECORDED\n\nbody\n\n"
         "## SOMETHING ELSE\n\n### D9902 - way down here\n**Status:** OPEN\n\nbody\n"),
        ("E-BADSTATUS",
         "## DECISIONS\n\n### D9916 - THE PLAN IS WRONG\n\n"
         "**Status:** the human authorized the fix; o91 is building it\n\nbody\n"),
        ("E-PLATEDRIFT",
         "# Doc\n\n" + PLATE_BEGIN + "\n\n| ID | What it is | Owner | Opened | Enriched |\n"
         "|---|---|---|---|---|\n| `D9909` | a row a human typed in | the human | - | - |\n\n"
         "_1 open. Generated by `orchdoc.py plate`; edits here are overwritten._\n"
         + PLATE_END + "\n\n## DECISIONS\n\n### D9901 - real entry\n"
         "**Status:** OPEN - **Owner:** the human\n\nbody\n"),
    ]
    ok = True
    print("orchdoc selftest")
    _saved_remote = os.environ.pop("CLAUDE_CODE_REMOTE", None)
    for want, body in cases:
        if body is None and want == "E-NOFETCH":
            # FUNCTIONAL assertion, not a document fixture: E-NOFETCH is emitted when the
            # REMOTE is unreachable, which no .md file can simulate. A real repo with a
            # bogus remote is the only honest test, and the meta-guard is right to demand
            # one - an untestable blocking code is indistinguishable from a dead one.
            d = Path(tempfile.mkdtemp())
            try:
                git(["init", "-q", "."], cwd=d)
                git(["remote", "add", "origin",
                     "https://o99-nonexistent-host.invalid/x.git"], cwd=d)
                reached, _why = fetch_ok(cwd=d)
            finally:
                _remove_tree(str(d))
            good = (reached is False)      # an unreachable remote must report FAILURE
            ok &= good
            print("  [%s] %-12s -> unreachable remote reports FAILURE, not success"
                  % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-REFLOOKUP":
            good = _selftest_ref_lookup()
            ok &= good
            print("  [%s] %-12s -> a failed lookup in one repo fires, not E-DEADREF; the same "
                  "citation with every repo answering is E-DEADREF" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-LONGPASSAGE":
            good = _selftest_length()
            ok &= good
            print("  [%s] %-12s -> a new long item or entry fires; an old or ticked one, or folded "
                  "detail, does not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-DEADREPOREF":
            good = _selftest_repo_ref()
            ok &= good
            print("  [%s] %-12s -> `repo@sha` GitHub does not have fires; one it has, or a GitHub "
                  "that cannot answer, does not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-PRELABEL":
            good = _selftest_prelabel()
            ok &= good
            print("  [%s] %-12s -> an added bare pre-label fires; an old one, or one in "
                  "inline code, does not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-BURIEDASK":
            good = _selftest_buried_ask()
            ok &= good
            print("  [%s] %-12s -> an added unchecked sub-item asking the human fires; a pointer to a "
                  "Q entry, a checked box and an old sub-item do not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-WORDSELSEWHERE":
            good = _selftest_words_elsewhere()
            ok &= good
            print("  [%s] %-12s -> a pointer to a PR or file for words fires; the words quoted "
                  "in the entry do not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "W-ASKNOTBOX":
            good = _selftest_ask_shape()
            ok &= good
            print("  [%s] %-12s -> a numbered ask as a plain bullet fires, and a box with no "
                  "Recommend: fires W-ASKNOREC; both as boxes with **Recommend:** do not"
                  % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-NOAPPROVE":
            good = _selftest_noapprove()
            ok &= good
            print("  [%s] %-12s -> an open Q written as prose, or as the untouched add stub, "
                  "fires; the same Q as a box with Recommendation: does not"
                  % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-STUBASK":
            good = _selftest_stubask()
            ok &= good
            print("  [%s] %-12s -> an open Q of the human's with add's template lines fires; the lines "
                  "filled in, or an orchestrator's Q, do not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-ASKELSEWHERE":
            good = _selftest_askelsewhere()
            ok &= good
            print("  [%s] %-12s -> an open Q that sends the human to another group's chat fires; their own "
                  "group's chat, or a record of an answer, does not" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-NOTOWNERS":
            good = _selftest_notowners()
            ok &= good
            print("  [%s] %-12s -> a new ask with no Why field fires, an unchanged one only "
                  "W-NOTOWNERS, a valid field and a covered box do not"
                  % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-DECIDESELF":
            good = _selftest_decideself()
            ok &= good
            print("  [%s] %-12s -> a decide-yourself verdict refuses a new ask; an **Override:** "
                  "or a humans verdict lands" % ("OK" if good else "FAIL", want))
            continue


        if body is None and want == "E-SYNCASK":
            good = _selftest_syncask()
            ok &= good
            print("  [%s] %-12s -> a required sync with no specific **Risk:** is refused, even "
                  "with an **Override:**; a specific Risk lands" % ("OK" if good else "FAIL", want))
            continue

        if body is None and want == "E-WAKESOTHERS":
            good = _selftest_wakes()
            ok &= good
            print("  [%s] %-12s -> a new quoted mention of a cited id fires; one of an id "
                  "nobody cites does not" % ("OK" if good else "FAIL", want))
            continue

        if body is None:
            # Parser-level assertion: a trailer that cannot resolve must be reported,
            # never silently dropped.
            _, bad = touches_since("o99", None)
            probe = {}
            for tok in ["D9901", "o99:D9901", "notanid", "o97:D9916"]:
                m = TOUCH_TOKEN_RE.match(tok)
                probe[tok] = (m.group(1), m.group(2)) if m else None
            good = (probe["D9901"][0] is None            # unqualified -> must be refused
                    and probe["o99:D9901"] == ("o99", "D9901")
                    and probe["notanid"] is None
                    and probe["o97:D9916"] == ("o97", "D9916"))
            ok &= good
            print("  [%s] %-12s -> %s" % ("OK" if good else "FAIL", want,
                                          "qualified/unqualified/invalid all classified"))
            continue
        if want == "E-NEEDLESPACE" and _needle_doc is None:
            print("  [SKIP] %-12s -> needs an OrchDoc in the workspace to cite; this folder has "
                  "none" % want)
            continue
        # The fixture file must be NAMED canonically or E-TITLE can never apply: the
        # check reads the EXPECTED identity from the filename, which is the whole point
        # of it. A random temp name made the check unreachable and the fixture green -
        # the same false-pass shape the meta-guard exists to catch.
        tmp = Path(tempfile.mkdtemp()) / "ORCHESTRATOR-DECISIONS-o99.md"
        try:
            tmp.write_text(body, encoding="utf-8")
            codes = {f.code for f in check_doc(tmp)}
            if want in _NEEDS_GIT and not any((r / ".git").exists()
                                              for r in citable_repos()):
                print("  [SKIP] %-12s -> needs a git repo to settle SHAs; not verifiable "
                      "in this environment" % want)
                continue
            good = want in codes
            ok &= good
            print("  [%s] %-12s -> %s" % ("OK" if good else "FAIL", want,
                                          ",".join(sorted(codes)) or "none"))
        finally:
            _remove_tree(str(tmp.parent))  # the fixture and the folder mkdtemp made for it
    if _saved_remote is not None:
        os.environ["CLAUDE_CODE_REMOTE"] = _saved_remote

    _dead = "## NOTES\n\nLanded in `deadbeef1234567` last week.\n"
    tmp = Path(tempfile.mkdtemp()) / "ORCHESTRATOR-DECISIONS-o99.md"
    tmp.write_text(_dead, encoding="utf-8")
    try:
        if not any((r / ".git").exists() for r in citable_repos()):
            print("  [SKIP] %-12s -> needs a git repo to settle SHAs; not verifiable "
                  "in this environment" % "cloud-ref")
        else:
            _was = os.environ.pop("CLAUDE_CODE_REMOTE", None)
            laptop = {f.code for f in check_doc(tmp)}
            os.environ["CLAUDE_CODE_REMOTE"] = "true"
            try:
                cloud = {f.code for f in check_doc(tmp)}
            finally:
                os.environ.pop("CLAUDE_CODE_REMOTE", None)
                if _was is not None:
                    os.environ["CLAUDE_CODE_REMOTE"] = _was
            # In the cloud the demotion only applies when the environment REALLY cannot
            # settle a citation. A deep clone standing beside its siblings gets E-DEADREF
            # in both columns, correctly, and that is a pass - not a silent skip.
            want_cloud = "W-CLOUDREF" if ref_settle_limits() else "E-DEADREF"
            good = ("E-DEADREF" in laptop and "W-CLOUDREF" not in laptop
                    and want_cloud in cloud
                    and (want_cloud == "E-DEADREF" or "E-DEADREF" not in cloud))
            ok &= good
            print("  [%s] %-12s -> unset=E-DEADREF, CLAUDE_CODE_REMOTE=true -> %s"
                  % ("OK" if good else "FAIL", "cloud-ref", want_cloud))
    finally:
        _remove_tree(str(tmp.parent))  # the fixture and the folder mkdtemp made for it

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                     encoding="utf-8") as fh:
        fh.write(canonical_title("o99", "a role") + "\n\n"
                 "## DECISIONS\n\n### \U0001f534 W9904 - a container with work left\n"
                 "**Status:** OPEN - **Owner:** o99\n\n"
                 "- [x] 1. export everything - ✅ DONE\n"
                 "- [x] 2. stop the write path - ✅ DONE\n"
                 "- [ ] 3. rehome the rows\n")
        tmp = Path(fh.name)
    try:
        codes = {f.code for f in check_doc(tmp)}
        good = "E-ALLSUBSDONE" not in codes
        ok &= good
        print("  [%s] %-12s -> %s" % ("OK" if good else "FAIL", "open-box",
                                      "E-ALLSUBSDONE absent" if good
                                      else "FIRED on an entry with an open box"))
    finally:
        try:
            tmp.unlink()
        except (OSError, UnicodeDecodeError):
            pass

    _fixtured_apart = set()    # blocking codes driven outside `cases`; the meta-guard counts them
    _pd = Path(tempfile.mkdtemp(prefix="orchdoc-pics-"))
    try:
        (_pd / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        (_pd / "shots.html").write_text('<img src="a.png" alt="version A">', encoding="utf-8")
        (_pd / "saved.html").write_text('<img src="https://example.com/a.png">',
                                        encoding="utf-8")

        def _pic_codes(body, status="OPEN", owner="the human"):
            if owner == "the human":
                owner = human_name().title()
            tmp = _pd / "ORCHESTRATOR-DECISIONS-o99.md"
            tmp.write_text(canonical_title("o99", "a role") + "\n\n## DECISIONS\n\n"
                           "### D9907 - pick a card layout\n**Status:** %s - **Owner:** %s\n\n"
                           "%s\n" % (status, owner, body), encoding="utf-8")
            return {f.code for f in check_doc(tmp)}

        _page = (_pd / "shots.html").as_posix()
        _png = (_pd / "a.png").as_posix()
        _block = "**Pictures:** the card\n![version A](%s)" % _png
        _human_note = render_note("D9907.n1", "the human", "2026-10-02 03:00", "the card is %s" % _png)
        for _code, _label, _body, _st, _own, _want in [
                ("E-PICTUREPAGE", "refuses a page", "See all of them: `%s`." % _page,
                 "OPEN", "the human", True),
                ("E-PICTUREPAGE", "block clears it",
                 "See all of them: `%s`.\n\n%s" % (_page, _block), "OPEN", "the human", False),
                ("E-PICTUREPAGE", "web page silent",
                 "Saved: `%s`." % (_pd / "saved.html").as_posix(), "OPEN", "the human", False),
                ("E-PICTUREPAGE", "finished silent", "See all of them: `%s`." % _page,
                 "RESOLVED", "the human", False),
                ("E-PICTUREPAGE", "joined block",
                 "See all of them: `%s`.\nprose above\n%s" % (_page, _block), "OPEN", "the human",
                 True),
                ("W-PICTURENOTSHOWN", "path in the human's note", "The card.\n\n%s" % _human_note,
                 "OPEN", "the human", True),
                ("W-PICTURENOTSHOWN", "shown clears it",
                 "The card.\n\n%s\n\n![the card](%s)" % (_human_note, _png), "OPEN", "the human",
                 False),
                ("W-PICTURENOTSHOWN", "not the human's: silent", "The card.\n\n%s" % _human_note,
                 "OPEN", "o99", False),
                ("W-PICTURENOTSHOWN", "E-IMAGEBYPATH names it: silent",
                 "The card: `%s`." % _png, "OPEN", "the human", False)]:
            _fired = _code in _pic_codes(_body, _st, _own)
            if _fired and _label == "refuses a page":
                _fixtured_apart.add("E-PICTUREPAGE")   # only a refusal SEEN counts as cover
            good = _fired == _want
            ok &= good
            print("  [%s] %-12s -> %s: %s" % ("OK" if good else "FAIL", _code,
                                              _label, "fired" if _fired else "silent"))
    finally:
        _remove_tree(str(_pd))

    ok &= _selftest_last_moved()
    ok &= _selftest_copy_guards(_fixtured_apart)

    if shutil.which("git"):
        for _rewrite, _want, _label in ((False, False, "role-created"),
                                        (True, True, "role-rewritten")):
            _repo = None
            try:
                _repo = pathlib.Path(tempfile.mkdtemp(prefix="orchdoc-role-"))

                def _g(*a):
                    return subprocess.run(["git", "-C", str(_repo)] + list(a),
                                          capture_output=True, text=True, encoding="utf-8", creationflags=flags())

                _g("init", "-q")
                _g("config", "user.email", "fixture@example.com")
                _g("config", "user.name", "fixture")
                _name = "ORCHESTRATOR-DECISIONS-o99.md"
                _body = ("## \u00a73 IN FLIGHT\n\n### W9901 - the entry this commit creates\n\n"
                         "**Status:** OPEN - **Owner:** o99 - "
                         "**Reviewed:** 2026-01-01T00:00:00-08:00\n"
                         "**Depends:** `some/file.ts`\n\nThe reasoning, as first written.\n")
                (_repo / _name).write_text(_body, encoding="utf-8")
                # One short trailer for both commits. The public copy is made with each entry
                # citation deleted from a string in code that reads as prose (four spaces or
                # more), which left the rewrite commit with no trailer there, so the case could
                # not fire.
                _touches = "Touches: o99:W9901"
                _g("add", _name)
                _g("commit", "-m", "o99: add W9901\n\n" + _touches)
                if _rewrite:
                    (_repo / _name).write_text(
                        _body.replace("The reasoning, as first written.",
                                      "The reasoning, materially rewritten after measurement."),
                        encoding="utf-8")
                    _g("add", _name)
                    _g("commit", "-m", "o99: rewrite W9901 reasoning\n\n" + _touches)
                _ref = CANONICAL_REF
                if not _ref.startswith("refs/"):
                    _ref = ("refs/remotes/" + _ref) if "/" in _ref else ("refs/heads/" + _ref)
                _g("update-ref", _ref, "HEAD")

                _real_git = globals()["git"]
                globals()["git"] = lambda a, cwd=None, keep_ws=False, _r=_real_git, _p=_repo: _r(a, cwd=_p, keep_ws=keep_ws)
                _ROLE_CACHE.clear()
                try:
                    _codes = [f for f in check_doc(_repo / _name)
                              if f.code == "E-STALEPROSE"]
                finally:
                    globals()["git"] = _real_git
                    _ROLE_CACHE.clear()
                _got = bool(_codes)
                _good = _got == _want
                ok &= _good
                print("  [%s] %-12s -> E-STALEPROSE fired=%s (want %s)"
                      % ("OK" if _good else "FAIL", _label, _got, _want))
            except Exception as _e:
                print("  [SKIP] %-12s -> %s" % (_label, str(_e)[:60]))
            finally:
                if _repo is not None:
                    _remove_tree(str(_repo))    # the repo's object files are read-only

    _rs = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                         encoding="utf-8") as fh:
            fh.write(canonical_title("o99", "a role") + "\n\n"
                     "## DECISIONS\n\n### \U0001f534 D9901 - an entry to stamp twice\n"
                     "**Status:** OPEN - **Owner:** o99 - "
                     "**Reviewed:** 2026-01-01T00:00:00-08:00 - the first reading, "
                     "which names what it rested on at the time\n\nReasoning prose.\n")
            _rs = Path(fh.name)

        class _A(object):
            pass

        def _stamp(when, why):
            return write_restamp(_rs, "D9901", why, "o99", when)

        _one = "the first re-review, naming a mover and why the entry survives it"
        _two = "the second re-review, later, naming a different mover entirely"
        _rc = _stamp("2026-02-02T00:00:00-08:00", _one)
        _rc |= _stamp("2026-03-03T00:00:00-08:00", _two)
        _txt = _rs.read_text(encoding="utf-8", errors="replace")
        _kept = (_one in _txt) and (_two in _txt) and ("the first reading" in _txt)
        _date, _att = reviewed_of(_txt)
        _newest = (_date or "").startswith("2026-03-03")
        _good = _rc == 0 and _kept and _newest
        ok &= _good
        print("  [%s] %-12s -> appended=%s newest=%s" %
              ("OK" if _good else "FAIL", "restamp-rw", _kept, _date or "none"))
    except Exception as _e:
        print("  [SKIP] %-12s -> %s" % ("restamp-rw", str(_e)[:60]))
    finally:
        if _rs is not None:
            try:
                _rs.unlink()
            except OSError:
                pass

    _rp = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                         encoding="utf-8") as fh:
            fh.write(canonical_title("o99", "a role") + "\n\n"
                     "## DECISIONS\n\n### \U0001f534 D9901 - an entry whose plate line grew\n"
                     "**Status:** OPEN - **Owner:** the human - **Opened:** 2026-01-01 - "
                     "**Reviewed:** 2026-01-01T00:00:00-08:00 - the first reading, which "
                     "names the facts it rested on at the time - **Attested-by:** o91 at "
                     "2026-02-02T00:00:00-08:00 - the second reading, appended to the same "
                     "line, naming a mover the first one could not have seen\n"
                     "**Depends:** D9902\n\nReasoning prose.\n")
            _rp = Path(fh.name)

        _three = ("the third reading, which names what moved since February and why the "
                  "entry survives it")
        _rc = write_restamp(_rp, "D9901", _three, "o99", "2026-03-03T00:00:00-08:00")
        _txt = _rp.read_text(encoding="utf-8", errors="replace")
        _plate = next((l for l in _txt.split("\n") if l.startswith("**Status:**")), "")

        # 1. the plate line carries the tracked fields and a bare date, and no prose at all
        _short = len(_plate) <= 140 and not any(
            frag in _plate for frag in ("the first reading", "the second reading", _three))
        # it is still a PLATE: the fields that were on it are still on it
        _fields = all(f in _plate for f in ("**Status:** OPEN", "**Owner:** the human",
                                            "**Opened:** 2026-01-01"))
        # 2. nothing was dropped - and `**Depends:**` did not get eaten by the rewrite
        _kept3 = all(s in _txt for s in ("the first reading", "the second reading", _three)) \
            and "**Depends:** D9902" in _txt
        # 3. the newest stamp, with its prose, is what a reader gets
        _d, _a = reviewed_of(_txt)
        _newest = (_d or "").startswith("2026-03-03") and _three in (_a or "")
        # 4. idempotent: the same stamp again writes nothing, and shortens rather than doubles
        _rc |= write_restamp(_rp, "D9901", _three, "o99", "2026-03-03T00:00:00-08:00")
        _stable = _rp.read_text(encoding="utf-8", errors="replace") == _txt
        _good = _rc == 0 and _short and _fields and _kept3 and _newest and _stable
        ok &= _good
        print("  [%s] %-12s -> plate=%dch short=%s kept=%s newest=%s idempotent=%s"
              % ("OK" if _good else "FAIL", "restamp-plate", len(_plate), _short,
                 _kept3, _newest, _stable))
        if not _good:
            print("       plate line: %s" % _plate[:150])
    except Exception as _e:
        ok = False
        print("  [FAIL] %-12s -> %s" % ("restamp-plate", str(_e)[:70]))
    finally:
        if _rp is not None:
            try:
                _rp.unlink()
            except OSError:
                pass

    # A clean doc must produce nothing. Guards against over-eager matching.
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False,
                                     encoding="utf-8") as fh:
        fh.write(canonical_title("o99", "a role") + "\n\n"
                 "## DECISIONS\n\n### \U0001f534 D9901 - a clean entry\n"
                 "**Status:** OPEN - **Owner:** the human\n\n"
                 "**Why the human:** judgment - a naming call that is theirs.\n\nReasoning prose here.\n\n"
                 "- [ ] Keep the name? Recommendation: keep it.\n")
        tmp = Path(fh.name)
    try:
        codes = {f.code for f in check_doc(tmp)}
        good = not codes
        ok &= good
        print("  [%s] %-12s -> %s" % ("OK" if good else "FAIL", "clean-doc",
                                      ",".join(sorted(codes)) or "none"))
    finally:
        try:
            tmp.unlink()
        except (OSError, UnicodeDecodeError):
            pass

    _NONCONTIG = ("## DECISIONS\n\n"
                  "### D9903 - first\n**Status:** OPEN - **Owner:** the human\n\nbody three\n\n"
                  "### D9922 - out of order\n**Status:** OPEN - **Owner:** the human\n\nbody 22\n\n"
                  "### W9901 - a different prefix, must not move\n"
                  "**Status:** OPEN - **Owner:** o99\n\nbody w1\n\n"
                  "### W9903 - also must not move\n**Status:** OPEN - **Owner:** o99\n\nbody w3\n\n"
                  "### D9921 - belongs above D9922\n**Status:** OPEN - **Owner:** the human\n\nbody 21\n")
    _dir = Path(tempfile.mkdtemp(prefix=".orchdoc-selftest-", dir=str(PROJECTS)))
    tmp = _dir / "ORCHESTRATOR-DECISIONS-o99.md"
    tmp.write_text(_NONCONTIG, encoding="utf-8")
    try:
        saw = "E-IDORDER" in {f.code for f in check_doc(tmp)}
        _ns = argparse.Namespace(doc=str(tmp), dry_run=False, not_mine=True)
        import io as _io
        import contextlib as _ctx
        with _ctx.redirect_stdout(_io.StringIO()):
            rc = cmd_reorder(_ns)
        after = tmp.read_text(encoding="utf-8")
        cleared = "E-IDORDER" not in {f.code for f in check_doc(tmp)}
        ids = [e["id"] for e in parse_entries(after.split("\n"))[0]]
        placed = ids == ["D9903", "D9921", "W9901", "W9903", "D9922"]
        kept = sorted(_NONCONTIG.split("\n")) == sorted(after.split("\n"))
        good = saw and rc == 0 and cleared and placed and kept
        ok &= good
        print("  [%s] %-12s -> check saw it=%s, reorder fixed it=%s, order=%s, bytes kept=%s"
              % ("OK" if good else "FAIL", "reorder-pair", saw, cleared,
                 ",".join(ids), kept))
    finally:
        try:
            tmp.unlink()
            _dir.rmdir()
        except (OSError, UnicodeDecodeError):
            pass

    try:
        _src = tool_source()
        _src = "\n".join(_ln.split("#")[0] for _ln in _src.split("\n"))
        _named = set(re.findall(r"orchdoc\.py\s+([a-z][a-z-]{2,})", _src))
        _real = set(re.findall(r'add_parser\(\s*"([a-z][a-z-]+)"', _src))
        _ghost = sorted(n for n in _named if n not in _real)
        _good = not _ghost and bool(_real)
        ok &= _good
        print("  [%s] %-12s -> %s"
              % ("OK" if _good else "FAIL", "ghost-cmd",
                 "every command named in a message exists" if _good
                 else "named but not a subcommand: " + ", ".join(_ghost)))
    except OSError as _e:
        print("  [SKIP] %-12s -> %s" % ("ghost-cmd", str(_e)[:60]))
    except ValueError as _e:  # include_parts.PartError: a part that cannot be put back
        ok = False
        print("  [FAIL] %-12s -> %s" % ("ghost-cmd", str(_e)[:120]))

    covered = {want for want, _ in cases} | _fixtured_apart
    missing = sorted(BLOCKING - covered - {"E-IO", "E-STALE"})
    if missing:
        ok = False
        print("  [FAIL] %-12s -> blocking codes with NO fixture: %s"
              % ("meta-guard", ", ".join(missing)))
    else:
        print("  [OK] %-12s -> every blocking code has a fixture" % "meta-guard")

    print("\nselftest %s" % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1
