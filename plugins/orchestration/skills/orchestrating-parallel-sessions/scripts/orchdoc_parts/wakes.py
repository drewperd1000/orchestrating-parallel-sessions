# orchdoc part "wakes": lines moved unchanged from orchdoc.py, run there by _include("wakes"); not importable alone.

def citations_of(doc_path, ref=None, cwd=None):
    """[(other_doc_name, entry_id, [needles])] - every live entry in another OrchDoc on `ref`
    whose `path#needle` citation names `doc_path`, read the way E-STALEPROSE reads it.
    """
    ref = ref or CANONICAL_REF
    name = pathlib.Path(str(doc_path)).name
    rc, out, _ = git(["grep", "-l", "-F", name + "#", ref, "--", "ORCHESTRATOR-DECISIONS-*.md"],
                     cwd=cwd)
    if rc != 0 or not out.strip():
        return []                      # 1 is git grep's "no match"; anything else, nothing
    rows = []
    for hit in out.splitlines():
        other = hit.split(":", 1)[1] if hit.startswith(ref + ":") else hit.split(":", 1)[-1]
        if pathlib.Path(other).name == name:
            continue                   # a document is not its own dependency
        rc2, text, _ = git(["show", "%s:%s" % (ref, other)], cwd=cwd)
        if rc2 != 0:
            continue
        entries, _ = parse_entries(text.splitlines())
        for e in entries:
            if e.get("archived"):
                continue
            regs = cited_regions(e["body"])
            if not regs:
                continue
            # The same pairing the check makes: the path must be a live citation, not one that
            # appears only inside an attestation, and the needles come from the whole body.
            live = set(cited_paths(e["body"]))
            for pth, needles in regs.items():
                if pth in live and pathlib.Path(pth).name == name:
                    rows.append((pathlib.Path(other).name, e["id"], needles))
    return rows


def landing_wakes(doc_path, base=None, head="HEAD"):
    """[(other_doc_name, entry_id, needle, why)] for entries in other docs that moving
    `doc_path` from `base` to `head` would flag through a `path#needle` citation.

    Rules (a) and (b) exactly as the pull edge applies them to one commit - see
    `_whys_for` - on the diff from `base` to `head`. Bare citations are not listed: any
    landing flags those, so naming them tells the lander nothing.
    """
    base = base or CANONICAL_REF
    cites = citations_of(doc_path, base)
    if not cites:
        return []
    rc, oids, _ = git(["rev-parse", "%s:%s" % (base, doc_path), "%s:%s" % (head, doc_path)])
    ids = oids.split()
    if rc != 0 or len(ids) != 2:
        return []                      # not on the ref yet: nothing landed can depend on it
    if ids[0] == ids[1]:
        return []
    rc, diff, _ = git(["diff"] + _DIFF_OPTS + [base, head, "--", doc_path])
    rec = {"sha": "", "iso": "", "subject": "", "old": ids[0], "new": ids[1],
           "status": "M", "hunks": _parse_hunks(diff) if rc == 0 else None}
    needles = sorted({n for _, _, ns in cites for n in ns})
    whys = _whys_for(rec, str(doc_path), needles, {})
    out = []
    for other, eid, ns in cites:
        hit = next((n for n in ns if whys.get(n)), None)
        if hit:
            out.append((other, eid, hit, whys[hit]))
    return out


def print_landing_wakes(wakes, seconds):
    """The notice `commit` prints. `wakes` from `landing_wakes`."""
    if not wakes:
        print("  [ok] notice - no entry in another doc has a needle this landing touches"
              " (%.1fs)" % seconds)
        return
    print("  [note] this landing will flag %d entr%s in other docs (not a refusal; %.1fs):"
          % (len(wakes), "y" if len(wakes) == 1 else "ies", seconds))
    for other, eid, needle, why in wakes:
        slug = re.sub(r"^ORCHESTRATOR-DECISIONS-|\.md$", "", other)
        print("           %s %s (%s)" % (slug, eid, why))
    print("           Each owner will have to re-read and restamp. If a line only uses an id")
    print("           as an example, an id that does not exist (W9999) wakes nobody.")



WAKES_GUIDANCE = [
    "E-WAKESOTHERS: a line this landing adds names, in double quotes, an entry id that",
    "entries in other docs cite, so landing it flags those entries for their owners to",
    "re-read. Quoting is how an example looks, so that is what this refuses - a heuristic;",
    "a bare mention lands with a notice instead.",
    "  - if the id is only an example, use one that does not exist, such as W9999",
    "  - if the mention is real, land with",
    "      --override E-WAKESOTHERS --because \"<name the entries and why they should be"
    " re-checked>\"",
]


def _quoted_at(ln, i):
    """True when offset `i` of `ln` sits inside double quotes, straight or curly."""
    if ln.count('"', 0, i) % 2 == 1:
        return True
    return ln.rfind("“", 0, i) > ln.rfind("”", 0, i)


def _generated_indices(lines):
    """0-based indices of lines inside a generated region (plate, index, findings index)."""
    out, inside = set(), False
    for i, ln in enumerate(lines):
        if _GENERATED_BEGIN_RE.search(ln):
            inside = True
            out.add(i)
            continue
        if _GENERATED_END_RE.search(ln):
            inside = False
            out.add(i)
            continue
        if inside:
            out.add(i)
    return out


def wake_violations(old_lines, new_lines, hunks, cites, slug=None):
    """[(id, [(line_no, holder_id, text)], [(other_doc_name, citer_id)])] - ids cited from
    other docs that this change mentions in MORE lines outside their own entry than before,
    where at least one added mention is in double quotes. The lines listed are the quoted ones.
    """
    citers = {}
    for other, eid, needles in cites:
        for n in needles:
            if ID_NEEDLE_RE.match(n):
                citers.setdefault(n, []).append((other, eid))
    if not citers or not hunks:
        return []
    old_spans, new_spans = entry_spans(old_lines), entry_spans(new_lines)
    old_gen, new_gen = _generated_indices(old_lines), _generated_indices(new_lines)

    def holder(spans, pos):
        return next((eid for lo, hi, eid in spans if lo <= pos <= hi), None)

    def mentions(side_lines, positions, spans, gen, needle):
        own = needle.split(".", 1)[0]
        hits = _name_hits(needle, slug)
        found = []
        for pos, raw in zip(positions, side_lines):
            if pos - 1 in gen or NOTE_LINE_RE.match(raw.rstrip()):
                continue
            s = _needle_line(raw, True)
            where = hits(s) if s is not None else []
            if not where:
                continue
            h = holder(spans, pos)
            if h != own:
                found.append((pos, h, s, any(_quoted_at(s, i) for i in where)))
        return found

    out = []
    for needle in sorted(citers):
        added, removed = [], []
        for a, b, c, d, rem, add in hunks:
            removed += mentions(rem, range(a, a + b), old_spans, old_gen, needle)
            added += mentions(add, range(c, c + d), new_spans, new_gen, needle)
        quoted = [(p, h, s) for p, h, s, q in added if q]
        if len(added) > len(removed) and quoted:
            out.append((needle, quoted, sorted(set(citers[needle]))))
    return out


def _selftest_wakes():
    """The selftest fixture for E-WAKESOTHERS: True when a new line naming a cited id fires
    and a new line naming an id nobody cites does not. Ids are ones no real doc uses."""
    d = Path(tempfile.mkdtemp())
    try:
        git(["init", "-q", "-b", "main", "."], cwd=d)
        who = ["-c", "user.email=t@t", "-c", "user.name=t", "-c", "core.autocrlf=false"]
        dep = d / "ORCHESTRATOR-DECISIONS-o98.md"
        doc = d / "ORCHESTRATOR-DECISIONS-o99.md"
        dep.write_text("# Orchestrator Decision Doc - o98\n\n## FINDINGS\n\n"
                       "### F9999 - rests on o99's W9999\n**Status:** OPEN - **Owner:** o98\n"
                       "**Depends:** `ORCHESTRATOR-DECISIONS-o99.md#W9999`\n\nbody\n",
                       encoding="utf-8", newline="\n")
        base = ("# Orchestrator Decision Doc - o99\n\n## ON CLAUDE'S PLATE\n\n"
                "### W9998 - the entry being written\n**Status:** OPEN - **Owner:** o99\n\n"
                "body\n\n### W9999 - the entry o98 cites\n**Status:** OPEN - **Owner:** o99\n\n"
                "body\n")
        doc.write_text(base, encoding="utf-8", newline="\n")
        git(who + ["add", "."], cwd=d)
        git(who + ["commit", "-qm", "base"], cwd=d)
        doc.write_text(base.replace("body\n\n### W9999", 'as "W9997" shows\n\n### W9999'),
                       encoding="utf-8", newline="\n")
        quiet = not wake_findings(doc, "main")
        doc.write_text(base.replace("body\n\n### W9999", 'as "W9999" shows\n\n### W9999'),
                       encoding="utf-8", newline="\n")
        fired = [f for f in wake_findings(doc, "main") if f.code == "E-WAKESOTHERS"]
        return quiet and len(fired) == 1 and "F9999" in fired[0].msg
    except Exception:
        return False
    finally:
        _remove_tree(str(d))           # the repo's object files are read-only


def print_wakes_refusal(wakes):
    """The full E-WAKESOTHERS explanation: each line, its id, what it flags, and the two ways
    out. Printed once and untruncated - a finding's detail is cut at 100 characters."""
    if not wakes:
        return
    print()
    for f in wakes:
        print("          %s" % f.msg)
        print("            the line: %s" % (f.detail or ""))
    print()
    for ln in WAKES_GUIDANCE:
        print("          %s" % ln)



PRELABEL_MAP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pre_label_map.json")


def prelabel_advice(label):
    """What to write instead of `label`: the library id from pre_label_map.json when mapped."""
    try:
        with open(PRELABEL_MAP, encoding="utf-8") as fh:
            data = json.load(fh)
        lib_id = data.get(label) if isinstance(data, dict) else None
    except Exception:
        lib_id = None
    if lib_id:
        return "%s is %s; write %s with its Reader link" % (label, lib_id, lib_id)
    return ("name the document by its library id with its Reader link, or by its working title "
            "if it is not filed yet; keep pre-labels inside inline code for internal notes")


def prelabel_text_findings(old_lines, new_lines):
    """[(line_no, entry_id, label)] for each bare pre-label `new_lines` ADDS over `old_lines`."""
    import collections
    import orchdoc_ids
    added = collections.Counter(new_lines) - collections.Counter(old_lines)
    if not any(orchdoc_ids.PRE_LABEL_ANYWHERE.search(ln) for ln in added):
        return []
    new_text = "\n".join(new_lines)
    hits = orchdoc_ids.bare_pre_labels(new_text)
    if not hits:
        return []
    starts, pos = [], 0
    for ln in new_lines:
        starts.append(pos)
        pos += len(ln) + 1

    def line_of(off):
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= off:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    def holder_of(entries, ln):
        cur = None
        for e in entries:
            if e["line"] <= ln:
                cur = e["id"]
            else:
                break
        return cur or ""

    new_entries, _s = parse_entries(new_lines)
    old_entries, _s = parse_entries(old_lines)
    seen_old = collections.Counter(old_lines)
    old_count = collections.Counter()
    old_hits = orchdoc_ids.bare_pre_labels("\n".join(old_lines))
    if old_hits:
        import bisect
        ostarts, p = [], 0
        for ln in old_lines:
            ostarts.append(p)
            p += len(ln) + 1
        for lab, off in old_hits:
            old_count[(holder_of(old_entries, bisect.bisect_right(ostarts, off)), lab)] += 1
    new_count = collections.Counter()
    avail = collections.Counter(seen_old)
    is_new = {}
    for i, ln in enumerate(new_lines, start=1):
        if avail[ln] > 0:
            avail[ln] -= 1
            is_new[i] = False
        else:
            is_new[i] = True
    flagged = []
    for lab, off in hits:
        ln = line_of(off)
        who = holder_of(new_entries, ln)
        new_count[(who, lab)] += 1
        if is_new.get(ln):
            flagged.append((ln, who, lab))
    return [(ln, who, lab) for ln, who, lab in flagged
            if new_count[(who, lab)] > old_count[(who, lab)]]


def prelabel_findings(path, ref=None):
    """E-PRELABEL findings for the working copy of `path` against `ref` (the parent the landing
    verifies against). Says nothing when git cannot answer or the doc is not on the ref yet."""
    ref = ref or CANONICAL_REF
    p = _doc_path(path).resolve()
    rc, top, _ = git(["rev-parse", "--show-toplevel"], cwd=p.parent)
    if rc != 0 or not top.strip():
        return []
    top = pathlib.Path(top.strip())
    try:
        rel = p.relative_to(top.resolve()).as_posix()
    except ValueError:
        return []
    rc, old, _ = git(["show", "%s:%s" % (ref, rel)], cwd=top)
    if rc != 0:
        return []
    try:
        new_lines = p.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for ln, who, lab in prelabel_text_findings(old.split("\n"), new_lines):
        out.append(Finding(
            "E-PRELABEL", ln,
            "%s: a line this landing adds names the script by pre-label %s" % (who or "doc", lab),
            "%s: %s" % (lab, prelabel_advice(lab))))
    return out


def print_prelabel_refusal(found):
    """Per hit: the entry id, the label, the replacement advice. Prints nothing when empty."""
    if not found:
        return
    print()
    print("  E-PRELABEL: %d bare pre-label%s on lines this landing adds. A person reads OrchDocs in"
          % (len(found), "" if len(found) == 1 else "s"))
    print("  the Reader and cannot tell which document `X-1` or `Y-3` means. Name the document by")
    print("  its library id with its Reader link; a label inside inline code is fine. Old lines")
    print("  are never checked.")
    for f in found:
        label, _, advice = f.detail.partition(": ")
        who = f.msg.split(":", 1)[0]
        print("    %s L%d  %s -> %s" % (who, f.line, label, advice))


def _selftest_ref_lookup():
    """The same unresolved citation: E-REFLOOKUP while a repo cannot answer, else E-DEADREF."""
    global git_stdin, citable_repos
    saved = git_stdin, citable_repos, os.environ.pop("CLAUDE_CODE_REMOTE", None)
    base = Path(tempfile.mkdtemp())
    answers, stuck = base / "answers", base / "stuck"
    (answers / ".git").mkdir(parents=True)
    (stuck / ".git").mkdir(parents=True)
    doc = base / "ORCHESTRATOR-DECISIONS-o99.md"
    doc.write_text("## NOTES\n\nLanded in `deadbeef1234567` last week.\n", encoding="utf-8")

    def codes(fails):
        global git_stdin

        def fake(args, payload, cwd=PROJECTS):
            if fails and cwd == stuck:
                return 1, "", "timed out"
            return 0, "\n".join("%s missing" % t for t in payload.split()), ""
        git_stdin = fake
        return {f.code for f in check_doc(doc)}
    try:
        citable_repos = lambda: [answers, stuck]
        failed, clean = codes(True), codes(False)
    finally:
        git_stdin, citable_repos = saved[0], saved[1]
        if saved[2] is not None:
            os.environ["CLAUDE_CODE_REMOTE"] = saved[2]
        _remove_tree(str(base))
    return ("E-REFLOOKUP" in failed and "E-DEADREF" not in failed
            and "E-DEADREF" in clean and "E-REFLOOKUP" not in clean)


def _selftest_prelabel():
    """The selftest fixture for E-PRELABEL: an added bare label fires; the same label already in
    the parent, or in inline code, does not."""
    head = "# Doc\n\n## PLATE\n\n### W9998 - entry\n**Status:** OPEN - **Owner:** o99\n\n"
    base = (head + "old line Y-3 here\n").split("\n")
    fire = (head + "old line Y-3 here\nnew Y-1 line\n").split("\n")
    same = (head + "old line Y-3 here\n").split("\n")
    code = (head + "old line Y-3 here\nnew `Y-1` line\n").split("\n")
    import orchdoc_ids
    # A copy with no label series configured still tests the check, so both patterns are set here.
    saved = orchdoc_ids.PRE_LABEL, orchdoc_ids.PRE_LABEL_ANYWHERE
    orchdoc_ids.PRE_LABEL = re.compile(r"(?<![\w/\\.#@-])(?:Y|X)-[0-9]+(?![\w/\\@-])")
    orchdoc_ids.PRE_LABEL_ANYWHERE = re.compile(r"(?:Y|X)-[0-9]")
    try:
        return (len(prelabel_text_findings(base, fire)) == 1
                and not prelabel_text_findings(base, same)
                and not prelabel_text_findings(base, code))
    finally:
        orchdoc_ids.PRE_LABEL, orchdoc_ids.PRE_LABEL_ANYWHERE = saved



BURIEDASK_KINDS_OK = ("Q", "D", "T")
_BA_VERBS = (r"rules?|reads?|confirms?|judges?|answers?|decides?|says?|chooses?|approves?|picks?|"
             r"re-?reviews?|reviews?|gives?|replies|names?|signs? off|marks?|tells?|sends?|"
             r"listens?|looks?|checks?|opens?|rejects?|accepts?|settles?|weighs?|selects?|"
             r"okays?|specif(?:y|ies)|states?|rates?|keeps?")
_BA_CACHE = {}


def _ba_patterns():
    """(actor, whether, named, asked) patterns for the human's name from human_name(), cached per name.

    Built when first used, not at import: `human_name()` is defined further down and reads files."""
    n = re.escape(human_name())
    pats = _BA_CACHE.get(n)
    if pats is None:
        pats = _BA_CACHE[n] = (
            re.compile(r"\b(?:%s|he)\s+(?:(?:then|also|still|next|first|now)\s+)?(?:%s)\b"
                       % (n, _BA_VERBS), re.I),
            re.compile(r"\b%s\s+(?:[\w'-]+\s+){0,3}whether\b" % n, re.I),
            re.compile(r"\b%s\b" % n, re.I),
            re.compile(r"\b(?:he|him)\b|\b%s\b(?![’']s)" % n, re.I))
    return pats
_BA_COND_RE = re.compile(r"\b(?:when|after|once|if|until|before|since|because|while|unless)\b", re.I)
_BA_POINTER_RE = re.compile(
    r"#o\d+/[QDT]\d+\b|"
    r"\b(?:entry|entries|see|answers?(?:\s+(?:to|in))?|waits?\s+on|tracked\s+(?:in|as)|"
    r"asked\s+in|recorded\s+(?:in|as))\W{0,4}(?:o\d+:)?[QDT]\d+\b", re.I)
_BA_QUOTE_RE = re.compile("`[^`]*`|\\*\"[^\"]*\"\\*|\"[^\"]*\"|\u201c[^\u201d]*\u201d")


def buried_ask_in(text):
    """True when the sub-item `text` (one unchecked box, continuation lines joined) asks the human
    to act and does not point at a Q, D or T entry."""
    if _BA_POINTER_RE.search(text):
        return False
    bare = _BA_QUOTE_RE.sub(" ", text)
    actor_re, whether_re, named_re, asked_re = _ba_patterns()
    if not named_re.search(bare):
        return False
    for m in actor_re.finditer(bare):
        clause = re.split(r"[.;:\n]", bare[:m.start()])[-1]
        if _BA_COND_RE.search(clause):
            continue
        if re.search(r"\b(?:sometimes|often|usually|always|rarely|never|already)\b",
                     bare[m.end():m.end() + 40], re.I):
            continue          # "the human reads lane sessions sometimes" is a habit, not a request
        return True
    if whether_re.search(bare):
        return True
    for sent in re.findall(r"[^.!;?]*\?", bare):          # each sentence that ends in "?"
        if asked_re.search(sent):
            return True
    return False


def _buried_subitems(lines, entries, any_entry=False):
    """[(line_no, entry_id, text)] for each unchecked top-level `- [ ]` sub-item (continuation
    lines joined). Only open entries that are not Q, D or T, unless `any_entry`."""
    struct = scan_structure(lines)
    out, seen = [], set()
    for e in entries:
        m = re.match(r"^(?:o\d+:)?([A-Z]+)\d", e["id"] or "")
        if not any_entry:
            if not m or m.group(1) in BURIEDASK_KINDS_OK or e.get("archived"):
                continue
            if (status_of(e.get("body") or "") or "") in TERMINAL_STATUS:
                continue
        end = e["line"] + (e.get("body") or "").count("\n")
        i = e["line"] + 1
        while i <= min(end, len(lines)):
            raw = lines[i - 1]
            mm = re.match(r"^(\s{0,1})- \[ \] (.*)$", raw)
            if not mm or struct[i - 1][0] or struct[i - 1][1] > 0 or i in seen:
                i += 1
                continue
            parts, j = [mm.group(2).strip()], i + 1
            while j <= min(end, len(lines)):
                nxt = lines[j - 1]
                if not nxt.strip() or not nxt.startswith(" ") or re.match(r"^\s*(?:[-*] |\d+\. )", nxt):
                    break
                parts.append(nxt.strip())
                j += 1
            seen.add(i)
            out.append((i, e["id"], " ".join(parts)))
            i = j
    return out


def buried_ask_text_findings(old_lines, new_lines):
    """[(line_no, entry_id, text)] for each buried ask `new_lines` ADDS or REWORDS over `old_lines`."""
    import collections
    new_entries, _s = parse_entries(new_lines)
    old_entries, _s = parse_entries(old_lines)
    seen_old = collections.Counter(t for _l, _e, t in _buried_subitems(old_lines, old_entries, True))
    out = []
    for ln, who, text in _buried_subitems(new_lines, new_entries):
        if seen_old[text] > 0:
            seen_old[text] -= 1
            continue
        if buried_ask_in(text):
            out.append((ln, who, text))
    return out


def buried_ask_findings(path, ref=None):
    """E-BURIEDASK findings for the working copy of `path` against `ref`. Says nothing when git
    cannot answer or the doc is not on the ref yet."""
    ref = ref or CANONICAL_REF
    p = _doc_path(path).resolve()
    rc, top, _ = git(["rev-parse", "--show-toplevel"], cwd=p.parent)
    if rc != 0 or not top.strip():
        return []
    top = pathlib.Path(top.strip())
    try:
        rel = p.relative_to(top.resolve()).as_posix()
    except ValueError:
        return []
    rc, old, _ = git(["show", "%s:%s" % (ref, rel)], cwd=top)
    if rc != 0:
        return []
    try:
        new_lines = p.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return []
    return [Finding("E-BURIEDASK", ln,
                    "%s: an unchecked sub-item asks the human something inside a work entry" % who,
                    text[:160])
            for ln, who, text in buried_ask_text_findings(old.split("\n"), new_lines)]


def buried_ask_sweep(path):
    """Every buried ask in `path` as it stands, with no parent: [(entry_id, text)]. Read-only."""
    lines = _doc_path(path).read_text(encoding="utf-8").split("\n")
    entries, _s = parse_entries(lines)
    return [(who, t) for _l, who, t in _buried_subitems(lines, entries) if buried_ask_in(t)]


def print_buried_ask_refusal(found):
    """Per hit: the entry, the sub-item, the remedy. Prints nothing when empty."""
    if not found:
        return
    print()
    print("  E-BURIEDASK: %d question%s for the human written as an unchecked sub-item of a work or"
          % (len(found), "" if len(found) == 1 else "s"))
    print("  finding entry. The plate lists entries, not sub-items, so the human never sees it. Move each")
    print("  question into its own entry, state it in full there, and make the sub-item point to it:")
    print("    orchdoc.py add --doc <doc> --kind question \"<the question in full>\"")
    print("  (or --kind decision, or --kind todo). Old sub-items are never checked.")
    for f in found:
        who = f.msg.split(":", 1)[0]
        print("    %s L%d  - [ ] %s" % (who, f.line, f.detail[:110]))


def _selftest_buried_ask():
    """The selftest fixture for E-BURIEDASK: an added ask fires; a pointer, a checked box and an
    old sub-item do not."""
    head = "# Doc\n\n## PLATE\n\n### W9998 - entry\n**Status:** OPEN - **Owner:** o99\n\n"
    who = human_name().title()
    base = (head + "- [ ] %s rules on whether the title stays.\n" % who).split("\n")
    fire = (head + "- [ ] %s rules on whether the title stays.\n" % who
            + "- [ ] %s reads the draft and gives notes.\n" % who).split("\n")
    # The pointer's id goes in through a placeholder. The public copy is made with each
    # parenthetical that holds an entry id deleted from the strings in code, and one that holds a
    # placeholder kept; written inline, the public copy lost its pointer and this fixture fired.
    point = (head + "- [ ] %s reads the draft (now its own entry, %s).\n" % (who, "Q9904")).split("\n")
    checked = (head + "- [x] %s reads the draft and gives notes.\n" % who).split("\n")
    return (len(buried_ask_text_findings(base, fire)) == 1
            and not buried_ask_text_findings(base, base)
            and not buried_ask_text_findings(base, point)
            and not buried_ask_text_findings(base, checked))


def wake_findings(path, ref=None):
    """E-WAKESOTHERS findings for the working copy of `path` against `ref`.

    Works in the repository that holds `path` (so a fixture in a scratch repo checks itself),
    and says nothing when git cannot answer: a doc that is not on the ref yet has no citers.
    """
    ref = ref or CANONICAL_REF
    p = _doc_path(path).resolve()
    rc, top, _ = git(["rev-parse", "--show-toplevel"], cwd=p.parent)
    if rc != 0 or not top.strip():
        return []
    top = pathlib.Path(top.strip())
    try:
        rel = p.relative_to(top.resolve()).as_posix()
    except ValueError:
        return []
    cites = citations_of(rel, ref, cwd=top)
    if not any(ID_NEEDLE_RE.match(n) for _, _, ns in cites for n in ns):
        return []
    rc, old, _ = git(["show", "%s:%s" % (ref, rel)], cwd=top)
    if rc != 0:
        return []
    rc, diff, _ = git(["-c", "diff.autoRefreshIndex=false", "diff"] + _DIFF_OPTS + [ref, "--", rel],
                      cwd=top)
    hunks = _parse_hunks(diff) if rc == 0 else None
    if not hunks:
        return []
    try:
        new_lines = p.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        return []
    out = []
    for needle, added, flagged in wake_violations(old.split("\n"), new_lines, hunks, cites,
                                                  _orchdoc_slug_or_none(rel)):
        who = ", ".join("%s:%s" % (re.sub(r"^ORCHESTRATOR-DECISIONS-|\.md$", "", o), e)
                        for o, e in flagged)
        pos, holder, text = added[0]
        out.append(Finding(
            "E-WAKESOTHERS", pos,
            "a new line names %s, which is cited by %s - landing it flags %s"
            % (needle, who, "that entry" if len(flagged) == 1 else "those entries"),
            'L%d in %s: "%s"%s' % (pos, holder or "no entry", text.strip()[:110],
                                   "" if len(added) == 1 else " (+%d more)" % (len(added) - 1))))
    return out


def entries_touched(sha, path):
    """Which entry ids did commit `sha` change lines inside, in `path`?

    So the cost of clearing comes down instead of the net coming in.
    """
    if not sha:
        return None
    rc, diff, _ = git(["show", "--format="] + _DIFF_OPTS + [sha, "--", path], keep_ws=True)
    if rc != 0 or not diff:
        return None

    parsed = _parse_hunks(diff)
    if parsed is not None:
        real = [h for h in parsed if h[4] != h[5]]
        if parsed and not real:
            # Every hunk was a no-op. A demonstrated negative, so [] and not None - but only
            # when the file can be read, the same condition `_entry_ids_in` holds the rest to.
            rc2, blob, _ = git(["show", "%s:%s" % (sha, path)])
            return [] if rc2 == 0 and blob else None
        hunks = [(h[2], h[2] + h[3] - 1) for h in real if h[3]]
        return _entry_ids_in(sha, path, hunks)
    hunks = []
    for ln in diff.split("\n"):
        m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)
        if m:
            start = int(m.group(1))
            count = int(m.group(2) or "1")
            if count:
                hunks.append((start, start + count - 1))
    return _entry_ids_in(sha, path, hunks)


def _entry_ids_in(sha, path, ranges):
    """Entry ids whose regions in `path` at `sha` overlap any of `ranges` (1-based, inclusive,
    new-file lines). None when there are no ranges or the file cannot be read - the caller
    must not read that as "touched nothing"."""
    if not ranges:
        return None
    rc2, blob, _ = git(["show", "%s:%s" % (sha, path)])
    if rc2 != 0 or not blob:
        return None
    spans = entry_spans(blob.split("\n"))

    ids = []
    for a, b in ranges:
        for lo, hi, eid in spans:
            if a <= hi and b >= lo and eid not in ids:
                ids.append(eid)
    return ids



def fetch_ok(cwd=PROJECTS, remote="origin"):
    """Fetch, and REPORT whether it worked. Never silently proceed on failure.
    """
    rc, _out, err = git(["fetch", "--quiet", "--prune", remote], cwd=cwd)
    return rc == 0, (err or "").strip().splitlines()[-1] if err else ""


_TOUCH_LOGS = threading.local()     # .held: {git arguments: the log text}, while one is held


@contextlib.contextmanager
def _one_touches_read():
    """One `check` asked for the whole log twice per doc: for the trailers naming the doc, and for
    the malformed ones. Held for one command only: `check_doc` on its own, as `commit` calls
    it, reads the ref each time, because the ref moves between its calls."""
    outer = getattr(_TOUCH_LOGS, "held", None)
    _TOUCH_LOGS.held = {} if outer is None else outer
    try:
        yield
    finally:
        _TOUCH_LOGS.held = outer


def touches_since(doc_slug, since_iso, rev=None):
    """
    {entry_id: (iso, subject)} for `Touches:` trailers naming THIS doc, landed after
    `since_iso`. Timestamps come from git, never from a claim in the text.
    """
    out, bad = {}, {}
    # %H last: the SHA is what lets a caller ask what ROLE the commit played - whether it
    # CREATED the entry it names, or only re-stamped its plate line. Without it the push edge
    # can only see that something touched the entry.
    args = ["log", "--format=%cI%x1f%s%x1f%b%x1f%H%x1e"]
    if since_iso:
        args += ["--since=%s" % since_iso]
    # `rev` lets a caller ask about UNLANDED commits (`origin/main..HEAD`). That distinction is
    # what makes the unqualified-trailer rule enforceable: a commit already on the canonical ref
    # cannot be amended without rewriting shared history, so refusing over it names something
    # nobody can act on.
    args += [rev or CANONICAL_REF]
    held = getattr(_TOUCH_LOGS, "held", None)
    if held is not None and tuple(args) in held:
        rc, blob = 0, held[tuple(args)]
    else:
        rc, blob, _ = git(args)
        if held is not None and rc == 0:
            held[tuple(args)] = blob
    if rc != 0 or not blob:
        return out, bad
    for rec in blob.split("\x1e"):
        parts = rec.strip().split("\x1f")
        if len(parts) < 3:
            continue
        when, subject, body = parts[0].strip(), parts[1], parts[2]
        sha = parts[3].strip() if len(parts) > 3 else ""
        m = TOUCHES_RE.search(body)
        if not m:
            continue
        for tok in re.split(r"[,;\s]+", m.group(1)):
            tok = tok.strip().rstrip(".,")
            if not tok:
                continue
            mm = TOUCH_TOKEN_RE.match(tok)
            if not mm:
                bad[tok] = (when, subject, "not an entry id")
                continue
            doc_q, eid = mm.group(1), mm.group(2)
            if doc_q is None:
                bad[tok] = (when, subject, "unqualified - say o<N>:%s" % eid)
                continue
            if doc_slug and doc_q != doc_slug:
                continue                      # names a different doc: not ours
            prev = out.get(eid)
            if prev is None or when > prev[0]:
                out[eid] = (when, subject, sha)
    return out, bad

_ROLE_CACHE = {}

# A line that carries no reasoning: the entry heading, the plate line, a review stamp, a
# provenance tag. A commit that changed only these moved status, not substance.
PLATE_ONLY_RE = re.compile(
    r"^(?:#{1,6}\s|\*\*Status:\*\*|\*\*Owner:\*\*|\*\*Depends:\*\*|\*\*Touches:\*\*|"
    r"\*\*Attested-by:\*\*|\*\*Reviewed:\*\*|\*\*Enriched:\*\*|\*\*Opened:\*\*|"
    r"\*\*Priority:\*\*|"
    r"\*\*Class:\*\*|"
    r"\|\s*\*\*(?:Last updated|Commissioned|Driven by|Canonical copy|Verify it is current"
    r"|Open on)\b|"
    r"\|\s*\*\*\[|\|\s*\|\s*\|\s*$|\|-{3,}\|"
    r"|"
    r"<!--\s*(?:ORCHDOC:[A-Z_]+|from|verdict|route-tags|GENERATED)\b|\s*$)")


def _generated_lines(sha, doc_name):
    """Every line sitting inside a generated block in `doc_name` at `sha`, as a set.
    """
    rc, blob, _ = git(["show", "%s:%s" % (sha, doc_name)])
    if rc != 0 or not blob:
        return set()
    out, inside = set(), False
    for ln in blob.split("\n"):
        if _GENERATED_BEGIN_RE.search(ln):
            inside = True
            continue
        if _GENERATED_END_RE.search(ln):
            inside = False
            continue
        if inside and ln.strip():
            out.add(ln.strip())
    return out


_CREATED_CACHE = {}

# An entry's heading, as a line a commit added.
_ADDED_HEAD_RE = re.compile(r"^\+#{1,6}\s+.*?(?<![A-Za-z0-9])"
                            r"([A-Z]{1,3}(?:\d+[a-z]?|-[A-Z][A-Z0-9]*\d*))\s+-\s")
# Raise this when _ADDED_HEAD_RE or the diff options below change: a store written under another
# number is not read.
_CREATED_STORE_VERSION = 1
# How many commits one `git log` reads. Each call has git()'s 60 s to itself, and what it read is
# kept, so a first read on a busy machine moves forward even when a later call runs out of time.
_CREATED_CHUNK = 300


def _created_store_path(doc_name):
    """Where the entry ids each commit added to `doc_name` are kept, or None for "keep nothing".

    None in a shallow clone. Its oldest commit has no parent to be compared with, so its diff
    shows every entry as added there, and a store would keep that after the history was fetched.
    """
    rc, out, _ = git(["rev-parse", "--is-shallow-repository", "--path-format=absolute",
                      "--git-common-dir"])
    rows = out.split("\n")
    if rc != 0 or len(rows) != 2 or rows[0].strip() != "false" or not rows[1].strip():
        return None
    return (Path(rows[1].strip()) / "orchdoc-created"
            / (re.sub(r"[^A-Za-z0-9._-]", "_", doc_name) + ".json"))


def _created_store_sum(doc_name, added):
    text = json.dumps([_CREATED_STORE_VERSION, doc_name, added], sort_keys=True)
    return _hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read_created_store(path, doc_name):
    """{commit id: [entry ids it added]} from the store, or {} when it is missing, cut short,
    altered, or written by another version. The sum covers all of it, so a store is used whole
    or not at all."""
    if path is None:
        return {}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        added = d["added"]
        if (d["version"] == _CREATED_STORE_VERSION and isinstance(added, dict)
                and d["sum"] == _created_store_sum(doc_name, added)):
            return added
    except (OSError, ValueError, KeyError, TypeError, RecursionError):  # git still has the answer
        pass
    return {}


def _save_created_store(path, doc_name, added):
    """Add `added` to the store. Several sessions check at once, so what another one saved since
    is kept, and the file is replaced whole. A save that fails costs a later read, nothing else."""
    if path is None:
        return
    tmp = None
    try:
        path.parent.mkdir(exist_ok=True)
        both = dict(_read_created_store(path, doc_name), **added)
        fd, tmp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".tmp", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"version": _CREATED_STORE_VERSION,
                       "sum": _created_store_sum(doc_name, both), "added": both}, f)
        _replace_retry(tmp, str(path))
        tmp = None
    except OSError:
        pass
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _ids_added_by(shas, doc_name):
    """({commit id: [entry ids whose heading it added to `doc_name`]}, "") for `shas`, read from
    git, or (None, why) when git did not answer for every one of them."""
    # `histogram`: a commit that reorders entries must not report every moved heading as newly
    # added - see WHAT A COMMIT DID TO A NEEDLE. It also shrinks this read on a reorder.
    rc, blob, err = git(["log", "--no-walk=unsorted", "--format=%x1e%H", "--unified=0",
                       "--diff-algorithm=histogram", "-p"] + shas + ["--", doc_name],
                      keep_ws=True)
    if rc != 0:
        return None, err or "git log ended with %s" % rc
    out, ids = {}, None
    want = set(shas)
    for ln in blob.split("\n"):
        # A diff line starts with "+", "-", "@" or a header word, so this is a new commit.
        if ln.startswith("\x1e"):
            ids = out.setdefault(ln[1:].strip(), [])
            continue
        m = _ADDED_HEAD_RE.match(ln)
        if m and ids is not None and m.group(1) not in ids:
            ids.append(m.group(1))
    return (out, "") if set(out) == want else (None, "git log left out some commits")


#: {doc name: [why, {ids of never-reviewed entries judged without a time}]} for a doc whose
#: creation times could not be read. `say_unread_creation_times` prints it and empties it.
UNREAD_CREATION = {}


def say_unread_creation_times(say=print):
    """Say which docs were checked without knowing when their entries were written, once each.
    Every command that prints E-STALEPROSE results calls this, whatever codes it was asked for."""
    for doc_name, (why, ids) in sorted(UNREAD_CREATION.items()):
        if not ids:
            continue
        say("")
        say("  [WARN]  %s: git could not say when its entries were written (%s)."
            % (doc_name, why))
        say("          %d entr%s never reviewed: %s." % (
            len(ids), "y was" if len(ids) == 1 else "ies were", ", ".join(sorted(ids)[:12])
            + (" and %d more" % (len(ids) - 12) if len(ids) > 12 else "")))
        say("          Each was measured from its Opened date, or from the start of history when")
        say("          it has none, so E-STALEPROSE may name entries that are current. Run the command again.")
    UNREAD_CREATION.clear()


def _nothing_landed(ref, err):
    """True when a history read failed because there is no history to read: this is no repo, or
    it has no such ref. Then no entry has landed, which is an answer and not a failed read."""
    if "not a git repository" in err:
        return True
    rc, out, err = git(["rev-parse", "--verify", "--quiet", ref + "^{commit}"])
    return rc == 1 and not out and not err


def _creation_times(doc_name, ref=None):
    """{entry_id: iso} - when each entry's heading FIRST appeared on `ref` - or None when git
    could not be read, with the reason in UNREAD_CREATION.
    """
    key = (doc_name, ref or CANONICAL_REF)
    if key in _CREATED_CACHE:
        return _CREATED_CACHE[key]
    out = {}
    rc, blob, err = git(["log", "--format=%H %cI", ref or CANONICAL_REF, "--", doc_name])
    why = "" if rc == 0 or _nothing_landed(key[1], err) else err or "git log ended with %s" % rc
    commits = [ln.split(" ", 1) for ln in blob.split("\n") if ln.strip()] if rc == 0 else []
    if commits:
        store = _created_store_path(doc_name)
        added = _read_created_store(store, doc_name)
        missing = [sha for sha, _when in commits if sha not in added]
        for i in range(0, len(missing), _CREATED_CHUNK):
            got, why = _ids_added_by(missing[i:i + _CREATED_CHUNK], doc_name)
            if got is None:
                commits = []
                break
            added.update(got)
            _save_created_store(store, doc_name, got)
        for sha, when in commits:
            for eid in added[sha]:
                out[eid] = when.strip()     # newest first, so the last write is the first
    if why:
        # The end of the message: a timeout quotes the whole command first.
        UNREAD_CREATION[doc_name] = [(why.strip().split("\n")[-1])[-90:].strip(), set()]
        out = None
    _CREATED_CACHE[key] = out       # a failed read too: the next entry must not wait for it again
    return out


def entry_created(doc_name, eid, ref=None):
    """When `eid` first landed on `ref`, or None if it never has.

    None means UNLANDED, which is a different fact from "old": nothing on the ref can have
    moved under an entry the ref has never carried. Callers turn None into now.

    Raises LookupError when git could not be read. That is a third fact, and a caller that took
    it for None would call the entry new.
    """
    times = _creation_times(doc_name, ref)
    if times is None:
        raise LookupError("git could not say when the entries of %s were written" % doc_name)
    return times.get(eid)


def _commit_role(sha, doc_name, eid):
    """(created_it, plate_only) for what commit `sha` did to entry `eid` in `doc_name`.
    """
    key = (sha, doc_name, eid)
    if key in _ROLE_CACHE:
        return _ROLE_CACHE[key]
    created = plate_only = False
    # `histogram`, or a reorder reports the entry's heading as added and `created` goes True.
    rc, diff, _ = git(["show", "--format=", "--unified=0", "--diff-algorithm=histogram",
                       sha, "--", doc_name], keep_ws=True)
    if rc == 0 and diff:
        hunks = _parse_hunks(diff)
        kept = [h for h in hunks if not _ack_only_hunk(h[4], h[5])] if hunks is not None else None
        acked = hunks is not None and len(kept) < len(hunks)
        if kept is not None:
            real = [h for h in kept if h[4] != h[5]]
            if len(real) < len(kept):
                acked = True
                kept = real
        if kept is not None:
            adds = [x for h in kept for x in h[5]]
            dels = [x for h in kept for x in h[4]]
        else:
            adds = [ln[1:] for ln in diff.split("\n")
                    if ln.startswith("+") and not ln.startswith("+++")]
            dels = [ln[1:] for ln in diff.split("\n")
                    if ln.startswith("-") and not ln.startswith("---")]
        head = re.compile(r"^#{1,6}\s.*\b%s\b" % re.escape(eid))
        created = any(head.match(a.strip()) for a in adds) and \
            not any(head.match(d.strip()) for d in dels)
        touched = [x for x in adds + dels if x.strip()]
        generated = _generated_lines(sha, doc_name)
        # `acked`: a commit that did nothing but acknowledge has no lines left to judge, and
        # that is a bookkeeping commit, not an empty one.
        plate_only = (bool(touched) or acked) and all(
            PLATE_ONLY_RE.match(x.strip()) or x.strip() in generated for x in touched)

        if not plate_only:
            # Only the hunks that were kept: an ack sitting inside this entry must not be what
            # places the commit there.
            ids = (_entry_ids_in(sha, doc_name, [(h[2], h[2] + h[3] - 1) for h in kept if h[3]])
                   if kept is not None else entries_touched(sha, doc_name))
            dels_ok = all(PLATE_ONLY_RE.match(d.strip()) for d in dels if d.strip())
            if dels_ok and ids is not None and eid not in ids:
                plate_only = True
    _ROLE_CACHE[key] = (created, plate_only)
    return created, plate_only
