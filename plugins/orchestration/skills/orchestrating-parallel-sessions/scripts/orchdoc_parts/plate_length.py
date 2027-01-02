# orchdoc part "plate_length": lines moved unchanged from orchdoc.py, run there by _include("plate_length"); not importable alone.
PASSAGE_CHARS = 600
PLATE_ENTRY_CHARS = 4000
ENTRY_GROWTH_CHARS = 200
_PL_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
_PL_FIELD_RE = re.compile(r"^\s*\*\*(?:Status|Depends|Reviewed|Priority|Provenance|Touches)\s*:\*\*", re.I)
_PL_LINK_RE = re.compile(r"\[([^\]\n]*)\]\([^)\s]*\)")
_PL_COMMENT_RE = re.compile(r"<!--.*?-->")


def shown_text(text):
    """`text` as the Reader shows it, for counting: links as labels, no comments, single spaces."""
    return " ".join(_PL_COMMENT_RE.sub(" ", _PL_LINK_RE.sub(r"\1", text)).split())


def entry_passages(lines, a, b, fz):
    """[(row, text)] for each paragraph and each list item in rows a..b (0-based, b excluded). An
    item's text leaves out its marker and tick box, so ticking a box does not change it."""
    out, cur, fold = [], None, 0
    for i in range(a, b):
        ln = lines[i]
        opens, closes = len(re.findall(r"<details\b", ln, re.I)), len(re.findall(r"</details>", ln, re.I))
        inside = fold > 0 or opens > 0
        fold = max(0, fold + opens - closes)
        s = ln.strip()
        if (not s or i in fz or inside or s[0] in "|>#" or s.startswith("<!--")
                or STAMP_LINE_RE.match(ln) or _PL_FIELD_RE.match(ln)):
            cur = None
            continue
        m = _PL_ITEM_RE.match(ln)
        if m or cur is None:
            cur = [i, []]
            out.append(cur)
        cur[1].append(ln[m.end():] if m else s)
    return [(row, shown_text(" ".join(parts))) for row, parts in out]


def _plate_entries(lines, doc=None):
    """[(entry, first row after its heading, end row)] for the live entries of section 2."""
    entries, _s = parse_entries(lines, doc=doc)
    starts = sorted(x["line"] - 1 for x in entries)
    out = []
    for e in entries:
        if (not e.get("id") or e.get("archived") or not is_plate_section(e.get("section"))
                or status_of(e["body"]) not in PLATE_STATUS):
            continue
        a, b = _own_span(e, starts, len(lines))
        out.append((e, a + 1, b))
    return out


def entry_chars(lines, a, b, fz):
    n, fold = 0, 0
    for i in range(a, b):
        ln = lines[i]
        inside = fold > 0 or bool(re.search(r"<details\b", ln, re.I))
        fold = max(0, fold + len(re.findall(r"<details\b", ln, re.I))
                   - len(re.findall(r"</details>", ln, re.I)))
        if not (inside or i in fz or STAMP_LINE_RE.match(ln) or _PL_FIELD_RE.match(ln)
                or NOTE_LINE_RE.match(ln)):
            n += len(shown_text(ln))
    return n


def plate_length_findings(lines, doc=None, fz=None):
    """E-LONGPASSAGE and E-LONGENTRY for one doc's lines (see the block comment above)."""
    fz = fenced_lines(lines) if fz is None else fz
    out = []
    for e, a, b in _plate_entries(lines, doc):
        for row, text in entry_passages(lines, a, b, fz):
            if len(text) > PASSAGE_CHARS:
                out.append(Finding(
                    "E-LONGPASSAGE", row + 1,
                    "%s: one paragraph or list item of %d characters (limit %d): %s"
                    % (e["id"], len(text), PASSAGE_CHARS, text[:70]),
                    "split it into short bullets, or put the detail in "
                    "<details><summary>Detail</summary> ... </details>"))
        n = entry_chars(lines, a, b, fz)
        if n > PLATE_ENTRY_CHARS:
            out.append(Finding(
                "E-LONGENTRY", e["line"],
                "%s has %d characters to read on %s's plate (limit %d; pasted copy, notes and "
                "folds not counted)" % (e["id"], n, human_name().title(), PLATE_ENTRY_CHARS),
                "keep the question, the recommendation and what a yes changes; move the rest to a "
                "section 4 entry and link it"))
    return out


def split_old_length(findings, mine_txt, canon_txt, doc=None):
    """(kept, deferred) for LENGTH_CODES, by the rule in the block comment above. `mine_txt` is the
    text the findings were numbered from. When the two copies cannot be compared, nothing is
    refused for length: a limit on style must not stop a landing on a guess."""
    if not any(f.code in LENGTH_CODES for f in findings):
        return findings, []
    try:
        mine, canon = mine_txt.splitlines(), (canon_txt or "").splitlines()
        fz, cfz = fenced_lines(mine), fenced_lines(canon)
        # every passage of the canonical copy, whatever section or status it had, so an entry that
        # moves to the plate or reopens brings no "new" text; its size is tested below instead
        old = Counter(t for _r, t in entry_passages(canon, 0, len(canon), cfz))
        new_rows = set()
        for _e, a, b in _plate_entries(mine, doc):
            for row, text in entry_passages(mine, a, b, fz):
                if old[text] > 0:
                    old[text] -= 1
                else:
                    new_rows.add(row + 1)
        was = {e["id"]: entry_chars(canon, a, b, cfz) for e, a, b in _plate_entries(canon, doc)}
        grown = set()
        for e, a, b in _plate_entries(mine, doc):
            before = was.get(e["id"], 0)
            if (entry_chars(mine, a, b, fz) - before
                    > (ENTRY_GROWTH_CHARS if before > PLATE_ENTRY_CHARS else 0)):
                grown.add(e["line"])
    except Exception:
        new_rows, grown = set(), set()
    kept, deferred = [], []
    for f in findings:
        stays = f.code not in LENGTH_CODES or f.line in (
            new_rows if f.code == "E-LONGPASSAGE" else grown)
        (kept if stays else deferred).append(f)
    return kept, deferred


def length_gate(findings, mine_txt, canon_txt, doc=None, say=print):
    """Warn prints what block would refuse.
    """
    kept, deferred = split_old_length(findings, mine_txt, canon_txt, doc)
    mode = "block"
    try:
        import hook_mode
        mode = hook_mode.mode("plate_length", default="block")
    except Exception:
        pass
    hits = [f for f in kept if f.code in LENGTH_CODES]
    if mode == "block" or not hits:
        for f in {h.code: h for h in hits}.values():
            say("  [length] %s: %s" % (f.code, f.detail))
        return kept, deferred
    if mode == "warn":
        for f in hits[:10]:
            say("  [WARN]   %-18s L%d %s" % (f.code, f.line, f.msg[:160]))
    return [f for f in kept if f.code not in LENGTH_CODES], deferred


def _selftest_length():
    """Selftest fixture: a new long list item and a new long entry fire and are kept; the same text
    already on the canonical copy is deferred; short text and a folded detail do not fire."""
    who = human_name().title()
    head = ("## §2.2 QUESTIONS\n\n### Q9998 - x\n\n**Status:** OPEN - **Owner:** %s - "
            "**Opened:** 2026-12-05\n\n" % who)
    item = "- [ ] " + "word " * 130 + "\n"
    many = "\n\n".join("Paragraph %d. " % i + "word " * 60 for i in range(15)) + "\n"
    fold = "<details><summary>Detail</summary>\n\n" + "word " * 130 + "\n\n</details>\n"

    def codes(new, old=""):
        ls = (head + new).splitlines()
        kept, _d = split_old_length(plate_length_findings(ls), head + new, old and head + old)
        return sorted(f.code for f in kept)
    return (codes(item) == ["E-LONGPASSAGE"] and codes(item, item) == []
            and codes(item.replace("[ ]", "[x]"), item) == [] and codes(fold) == []
            and codes(many) == ["E-LONGENTRY"] and codes(many, many) == []
            and codes("Short.\n") == [])
