# orchdoc part "meta": lines moved unchanged from orchdoc.py, run there by _include("meta"); not importable alone.



# Heading text -> schema number. ORDER IS SIGNIFICANT: the specific patterns must be
# tested before the general ones, because "RESOLVED DECISIONS" matches both the decision
# rule and the done rule and only one of those answers is right.
#
# Derived from surveying live docs, not invented - which is why it is a
# rename table rather than a reorganisation plan.
ADOPT_RULES = [
    (["SPECIMEN"],                     [],                    "4"),
    (["GUARD"],                        [],                    "5"),
    (["FINDING"],                      [],                    "4"),
    (["ON CLAUDE'S PLATE", "IN FLIGHT"], [],                  "3"),
    (["DECISION"],  ["RESOLVED", "ARCHIV", "DONE", "ANSWERED", "SUPERSEDED"], "2.1"),
    (["DECISION"],                     [],                    "99.1"),
    (["QUESTION"],  ["ANSWERED", "RESOLVED", "DONE"],         "2.2"),
    (["QUESTION"],                     [],                    "99.2"),
    (["TO-DO"],     ["DONE", "SHIPPED", "COMPLETE"],          "2.3"),
    (["TODO"],      ["DONE", "SHIPPED", "COMPLETE"],          "2.3"),
    (["TO-DO"],                        [],                    "99.3"),
    (["TODO"],                         [],                    "99.3"),
    (["PLATE"],                        [],                    "2"),
    (["URL"],                          [],                    "1"),
    (["LINK"],                         [],                    "1"),
    (["LOGIN"],                        [],                    "1"),
    (["DELIVERABLE", "PATH"],          [],                    "1"),
    (["DELIVERABLE", "INDEX"],         [],                    "1"),
    (["DONE"],                         [],                    "99"),
    (["RESOLVED"],                     [],                    "99"),
    (["ARCHIV"],                       [],                    "99"),
    (["SUPERSEDED"],                   [],                    "99"),
    (["PARKED"],                       [],                    "99"),
]


def adopt_number(heading):
    """Schema number for an existing heading, or None if it is genuinely unclear.
    """
    t = heading.lstrip("#").strip().upper()

    if ID_RE.match(re.sub(r"^[\W\s]+", "", heading.lstrip("#").strip())):
        return None

    for musts, nots, num in ADOPT_RULES:
        if all(m in t for m in musts) and not any(n in t for n in nots):
            return num
    return None


# The identity line. `oN` is REQUIRED to match the filename; the trailing role is the
# orchestrator's own words and is preserved verbatim.
TITLE_RE = re.compile(
    r"^#\s+(?:\W+\s*)?Orchestrator\s+Decision\s+Doc\s*[-\u2013\u2014]\s*"
    r"\*{0,2}(o\d+)\*{0,2}\s*(?:<br\s*/?>)?\s*(.*)$", re.IGNORECASE | re.DOTALL)


def canonical_title(num, role=""):
    """
    Two failed on rendering; the third failed on RISK:

        1. H1 + paragraph subtitle - subtitle orphaned below the generated index
        2. one line with <br>      - the renderer escaped it into visible "<br>" text
        3. two H1 lines            - worked, but a second "# " can be read as a second
                                     DOCUMENT TITLE by any future title-extractor
        4. one line, no tag        - this

    The visual line break is simply unavailable: markdown cannot break inside a heading,
    inline HTML is escaped here, and a second heading is now barred by E-ONEH1. The title
    wraps on its own, which is what it was doing anyway.
    """
    role = (role or "").strip()
    if role and not role.startswith("("):
        role = "(%s)" % role.strip("()")
    return "# Orchestrator Decision Doc - %s%s" % (num, (" " + role) if role else "")


def title_span(lines):
    """(start, end) of the title block, inclusive. THE one definition of where it ends.

    Round one of this format placed the generated index after the title's FIRST line and
    orphaned the subtitle below it. Every top-of-document insertion now asks this function
    instead of re-deriving the answer, because three places deriving it independently is
    how the first version got it wrong in one of them.
    """
    hi = next((i for i, l in enumerate(lines[:40]) if l.startswith("# ")), None)
    if hi is None:
        return None, None
    end = hi
    if hi + 1 < len(lines) and lines[hi + 1].startswith("# "):
        end = hi + 1
    return hi, end



def _git_date(doc, first=False):
    """Commission date (first commit adding the file) or last-touched date, from git.

    Returns None when git cannot answer - an unlanded doc has no commit history, and
    printing a fabricated date would be exactly the claim-versus-measurement error this
    block exists to avoid.
    """
    # Query origin/main, NOT HEAD. OrchDocs are landed to main by plumbing while the
    # working tree sits on a feature branch, so `git log -- <doc>` from HEAD finds no
    # history at all and the field would read "not yet landed" for a doc that landed
    # hours ago. The canonical ref is where the history is, which is the same reason
    # every other check in this file resolves against origin/main.
    if first:
        args = ["log", CANONICAL_REF, "--diff-filter=A", "--follow",
                "--format=%ad", "--date=format:%d-%b-%Y", "--", doc.name]
    else:
        args = ["log", CANONICAL_REF, "-1", "--format=%ad",
                "--date=format:%d-%b-%Y %H:%M", "--", doc.name]
    rc, out, _ = git(args)
    if rc != 0 or not out.strip():
        return None
    return out.strip().splitlines()[-1 if first else 0].strip()


def render_meta(doc, lines, landing_now=False):
    """The header metadata - every field a measurement, none of them a claim.
    """
    name = doc.name
    commissioned = _git_date(doc, first=True)
    updated = (_dt.datetime.now().strftime("%d-%b-%Y %H:%M") if landing_now
               else _git_date(doc))
    # Use the PLATE's own selection rule, never a private copy of it. A hand-rolled
    # second copy read a "status" key that parse_entries does not even return, so the
    # count was silently 0 while the plate itself listed an open item - a header
    # contradicting the section it points at, which is precisely the multi-copy defect
    # this tool exists to remove. One rule, one reader.
    entries, _sections = parse_entries(lines, doc=doc)

    _pb = build_plate_block(entries, lines)
    _m = re.search(r"_(\d+) open\. Generated by", "\n".join(_pb))
    open_plate = int(_m.group(1)) if _m else 0

    out = [META_BEGIN, ""]
    out.append("| | |")
    out.append("|---|---|")
    out.append("| **Commissioned** | %s |" % (commissioned or "_not yet landed_"))
    # The provenance in the label must match where the value ACTUALLY came from. Saying
    # "from the commit log" on a value stamped at landing time is the same defect this
    # whole field just failed at: a description asserting something the source does not say.
    out.append("| **Last updated** | %s _(%s, never hand-written)_ |"
               % (updated or "_not yet landed_",
                  "stamped by `orchdoc commit` as it landed" if landing_now
                  else "from the commit log"))
    _drv = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID") or ""
    if landing_now and _drv:
        out.append("| **Driven by** | `%s` _(stamped by `orchdoc commit`; the session that "
                   "last landed this doc)_ |" % sanitize_field(_drv, 90))
    else:
        # Not landing: carry the existing value forward rather than dropping it. A refresh
        # must never blank a field it has no fresh reading for.
        for _ln in (lines or []):
            _m = re.match(r"^\|\s*\*\*Driven by\*\*\s*\|\s*(.+?)\s*\|\s*$", _ln)
            if _m:
                out.append("| **Driven by** | %s |" % _m.group(1))
                break
    _plate_title = dict((n, t) for n, t, _d in schema_sections())["2"]
    _plate_label = _plate_title.replace("LIVE ON ", "").replace("'S PLATE", "")
    _plate_label = _plate_label.title() + "'s plate"     # THE HUMAN -> the human's plate
    _plate_anchor = "#\u00a72-" + re.sub(r"[^a-z0-9]+", "-",
                                        _plate_title.lower().replace("'", "")).strip("-")
    out.append("| **Open on %s** | **%%d** - see [\u00a72](%s) |"
               % (_plate_label, _plate_anchor)
               % open_plate)
    out.append("| **Canonical copy** | `origin/main : %s` - this is the ONLY one |" % name)
    out.append("| **Verify it is current** | `%s verify current --path %s` |"
               % (tool_command(), name))
    out.append("")
    out.append(META_END)
    return out




def _config_get(key):
    """One place a standing choice lives, so there is one place to change it.

    Kept dependency-free and failure-tolerant on purpose: a missing or malformed config must
    degrade to the previous behaviour, never crash a linter run. A config that can break the
    tool is a config people delete.
    """
    try:
        import json
        p = PROJECTS / ".orchdoc-config.json"
        if p.exists():
            return (json.loads(p.read_text(encoding="utf-8")) or {}).get(key) or None
    except Exception:
        pass
    return None


def human_name(default="THE HUMAN"):
    """What to call the user, from Claude Code's own account record.

    `~/.claude.json` -> oauthAccount.displayName. An exhaustive scan of that config found
    exactly one name field, and it is not exported to the environment, so this reads the
    file directly.

    Returns the default on ANY failure - missing file, missing key, unreadable JSON. A doc
    that cannot learn the name should say "THE HUMAN" (which is what the published skill
    says anyway); it should never fail to generate over a nicety.
    """
    cfg = _config_get("human_name")
    if cfg:
        return cfg.strip().upper()[:24]
    try:
        import json as _json
        cfg = Path(os.path.expanduser("~")) / ".claude.json"
        name = _json.loads(cfg.read_text(encoding="utf-8")).get(
            "oauthAccount", {}).get("displayName", "")
        name = (name or "").strip()
        if not name:
            return default
        for tok in name.split():
            clean = re.sub(r"[^A-Za-zÀ-ɏ'\-]", "", tok)[:24]
            if clean:
                return clean.upper()
        return default
    except Exception:
        return default


def schema_sections():
    """SCHEMA_SECTIONS with the plate heading personalised.

    A function, not a constant, so the name is read when a doc is written rather than when
    the module is imported - which also means the checker and the generator cannot disagree
    about it, since both call this.
    """
    who = human_name()
    return [(n, t.replace("{NAME}", who), d.replace("{NAME}", who.title()))
            for n, t, d in SCHEMA_SECTIONS]


def render_index(lines):
    """The navigable spine, generated from the headings that actually exist.
    """
    present = {}
    for ln in lines:
        m = SECTION_RE.match(ln)
        if m:
            # Keep the TEXT: a custom section can only be listed by the name its author
            # gave it, and stripping the number leaves exactly that.
            present[m.group(1)] = re.sub(r"^#+\s*\W*\s*\u00a7?\s*[\d.]+\s*", "",
                                         ln).strip() or ("\u00a7" + m.group(1))

    out = [INDEX_BEGIN, ""]
    out.append("**Sections.** Numbered, so a reference survives the prose moving.")
    out.append("")
    known = dict((n, (t, d)) for n, t, d in schema_sections())
    allnums = sorted(set(known) | set(present),
                     key=lambda n: [int(p) for p in n.split(".")])
    for num in allnums:
        depth = num.count(".")
        if num in known:
            title, note = known[num]
            mark = "" if num in present else "  **<- MISSING**"
        else:
            title, note, mark = present[num], "this orchestrator's own", ""
            if num.startswith(ARCHIVE_SECTION + ".") and title == FINDINGS_TITLE:
                note = FINDINGS_NOTE.strip("_")
        out.append("%s- **\u00a7%s %s** - %s%s" % ("  " * depth, num, title, note, mark))
    out.append("")

    out.append(INDEX_END)
    return out



def reorder_sections(lines):
    """Return lines with numbered top-level sections in ascending order.

    Raises ValueError if any line would be lost - the caller must not write on that.
    """
    fz = fenced_lines(lines)

    # Split into: head (everything before the first numbered section) + blocks.
    first = None
    for i, ln in enumerate(lines):
        if i not in fz and ln.startswith("## ") and SECTION_RE.match(ln):
            first = i
            break
    if first is None:
        return lines

    head, rest = lines[:first], lines[first:]

    # A block runs from one TOP-LEVEL heading to the next. Un-numbered "## " sections
    # therefore travel with the numbered section above them, which keeps an
    # orchestrator's domain content next to whatever it was written beside.
    blocks, cur = [], None
    for j, ln in enumerate(rest, start=first):
        if j not in fz and ln.startswith("## "):
            if cur is not None:
                blocks.append(cur)
            cur = [ln]
        else:
            (cur if cur is not None else head).append(ln)
    if cur is not None:
        blocks.append(cur)

    def key(b):
        m = SECTION_RE.match(b[0])
        if not m:
            return (1, 0, 0)                      # un-numbered: keep after numbered
        parts = [int(x) for x in m.group(1).split(".")]
        return (0, parts[0], parts[1] if len(parts) > 1 else 0)

    ordered = head + [ln for b in sorted(blocks, key=key) for ln in b]

    if sorted(ordered) != sorted(lines):
        lost = len(lines) - len(ordered)
        raise ValueError("reorder would change content (%+d lines) - REFUSED" % -lost)
    return ordered



def render_findings_index(lines):
    """The findings index, for a reader who is ALREADY in the findings section.

    Generated, like everything else derived - a hand-written list of 53 findings is a
    second copy of the truth and would rot on the first entry anyone added.
    """
    fin = []
    _fz = fenced_lines(lines)
    for i, ln in enumerate(lines):
        if i in _fz:
            continue
        m = re.match(r"^###\s+(?:\W+\s*)?(F\d+)\b\s*[-\u2013]?\s*(.*)$", ln)
        if m:
            title = m.group(2).strip().rstrip(".")
            title = re.sub(r"^(?:DONE|OPEN|RESOLVED|RECORDED)\s*[-\u2013]\s*", "", title)
            fin.append((m.group(1), title[:100]))
    if not fin:
        return []
    out = [FINDEX_BEGIN, "", "**%d findings.**" % len(fin), ""]
    for fid, title in fin:
        out.append("- `%s` - %s" % (fid, title))
    out += ["", FINDEX_END]
    return out



def cmd_handoff(args):
    """Verify every OPEN item in a doc has a home in a LIVING doc before it is frozen.
    """
    src = resolve_doc_arg(args.doc)
    if not src or not src.exists():
        print("no such doc: %s" % args.doc, file=sys.stderr)
        return 2

    lines = src.read_text(encoding="utf-8").split("\n")
    entries, _ = parse_entries(lines, doc=src)
    live = [e for e in entries
            if not e.get("archived") and status_of(e["body"]) in PLATE_STATUS]

    raw_ids = set()
    prose_titles = {}
    cur = ""
    _fz_h = fenced_lines(lines)
    for i, ln in enumerate(lines):
        if i in _fz_h:
            continue
        if ln.startswith("## "):
            cur = ln
        if not is_active_section(cur):
            continue
        # NOTE: NO \b. A word-boundary escape sent through a shell heredoc arrives
        # as a literal 0x08 BACKSPACE, which matches nothing and ships the check
        # DEAD while looking correct in a diff. The lookahead cannot be corrupted.
        for m in re.finditer(r"\*\*([A-Z]{1,3}\d{1,3})(?![A-Za-z0-9])", ln):
            raw_ids.add(m.group(1))
            # keep the surrounding text: the TITLE is what actually identifies an item
            # across documents, because the id alone is namespaced per doc.
            tail = ln[m.end():].lstrip(" *—-:").strip()
            if tail and len(tail) > len(prose_titles.get(m.group(1), "")):
                prose_titles[m.group(1)] = tail
    known = {e["id"] for e in entries}
    extra = sorted(raw_ids - known)

    # Every OTHER OrchDoc is a candidate receiver. Read them from the CANONICAL ref, not
    # the working tree: a receiver that only has the item on someone's local branch has
    # not received it in any sense that survives.
    others = {}
    for p in sorted(PROJECTS.glob("ORCHESTRATOR-DECISIONS-*.md")):
        if p.name == src.name:
            continue
        rc, txt, _ = git(["show", "%s:%s" % (CANONICAL_REF, p.name)])
        others[p.name] = txt if rc == 0 else p.read_text(encoding="utf-8", errors="replace")

    print("orchdoc handoff - %s" % src.name)
    print("  %d parsed open item(s), %d id(s) found only as prose" % (len(live), len(extra)))
    if not live and not extra:
        print("  [REFUSE] nothing to account for AND nothing parsed - this doc's items are")
        print("           not in a form this check can read, so it cannot certify that")
        print("           freezing it is safe. That is NOT the same as 'all clear'.")
        print("           Entries need `### <ID> - title` headings; until then, verify by")
        print("           hand and say so explicitly.")
        return 1
    orphans = []
    for e in live:
        title_key = strip_decoration(e["title"])[:40].lower()
        found = []
        for name, txt in others.items():
            if re.search(r"\b%s\b" % re.escape(e["id"]), txt) or \
                    (len(title_key) > 12 and title_key in txt.lower()):
                found.append(name)
        if found:
            print("  [ok]      %-8s -> %s" % (e["id"], ", ".join(found)))
        else:
            orphans.append(e)
            print("  [ORPHAN]  %-8s %s" % (e["id"], strip_decoration(e["title"])[:52]))

    # prose-only ids get the same treatment as parsed entries
    for eid in extra:
        title = strip_decoration(prose_titles.get(eid, "")).strip()
        src_tag = src.name.replace("ORCHESTRATOR-DECISIONS-", "").replace(".md", "")
        found = []
        for n, txt in others.items():
            qualified = re.search(
                r"(?<![A-Za-z0-9])%s\s*[:\-]?\s*%s(?![A-Za-z0-9])"
                % (re.escape(src_tag), re.escape(eid)), txt, re.I)
            adopted = (re.search(r"(?:adopted|from|inherited)[^\n]{0,40}%s"
                                 % re.escape(src_tag), txt, re.I)
                       and re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])"
                                     % re.escape(eid), txt))
            by_title = len(title) > 18 and title[:34].lower() in txt.lower()
            if qualified or adopted or by_title:
                found.append(n)
        if found:
            print("  [ok]      %-8s -> %s  (prose-only id)" % (eid, ", ".join(found)))
        else:
            orphans.append({"id": eid, "title": eid + " (found only as prose)"})
            print("  [ORPHAN]  %-8s found only as prose, and in no other doc" % eid)

    if not orphans:
        print("  every open item appears in a living doc.")
        return 0

    print()
    print("  [REFUSE] %d open item(s) exist ONLY in this doc." % len(orphans))
    print("           Freezing it strands them - nobody is watching the gap between")
    print("           two owners, which is how an item can sit orphaned for days.")
    print("           Move each into the receiving doc FIRST, then re-run.")
    print("           A sender's handoff note is an assertion; the item appearing in the")
    print("           receiving doc is the fact.")
    return 1




