# orchdoc part "archive": lines moved unchanged from orchdoc.py, run there by _include("archive"); not importable alone.


def _stray_entry_looks_live(block, stopsign_means_open):
    """The first line in a stranded entry that says it may still be live work, as
    (reason, line), or None.
    """
    st = status_of(block)
    if st is not None and st not in TERMINAL_STATUS:
        m = STATUS_RE.search(block)
        return "Status is %s" % st, (m.group(0) if m else "")
    del stopsign_means_open
    infence = False
    for raw in block.splitlines():
        s = raw.lstrip()
        if is_fence_line(s):
            infence = not infence
            continue
        if infence:
            continue
        # a struck-through item is done by the rule, so only text left after the
        # strike keeps the box open
        txt = re.sub(r"~~.*?~~", "", re.sub(r"`[^`]*`", "", raw))
        if re.match(r"\s*(?:[-*+]|\d+[.)])\s+\[ \]\s+\S", txt):
            return "unticked box", raw
    return None


def _section_span(lines, num=None, name=None):
    """(heading_index, end_index) of the `## §num` section, or of the first UN-numbered `##`
    heading containing `name`. `end_index` is the next `##` heading outside a fence, or the
    end of the file. None when there is no such section."""
    infence, start = False, None
    for i, l in enumerate(lines):
        s = l.lstrip()
        if is_fence_line(s):
            infence = not infence
            continue
        if infence or not re.match(r"^##\s", l):
            continue
        if start is not None:
            return start, i
        m = SECTION_RE.match(l)
        if num is not None and m and m.group(1) == num:
            start = i
        elif name is not None and not m and name.upper() in l.upper():
            start = i
    return (start, len(lines)) if start is not None else None


def _heading_id(line):
    """The entry id a heading line carries, live or archived, else None."""
    m = ARCHIVED_ID_RE.search(line) if line.startswith("#") else None
    if not m:
        m = ENTRY_HEAD_RE.match(line)
    return m.group(1) if m else None


def _insert_in_section(lines, span, eid, block):
    """Insert `block` into the section `span`, before the first entry of the same prefix with
    a higher number - so E-IDORDER, which reads order per section and prefix, stays quiet -
    else at the end of the section. One blank line on each side. Returns the insert index.
    """
    head, end = span
    pos = end
    _lv = re.match(r"^(#+)", block[0] if block else "")
    level = len(_lv.group(1)) if _lv else 3
    m = re.match(r"^([A-Z]{1,3})(\d+)", eid or "")
    if m:
        pre, n = m.group(1), int(m.group(2))
        infence = False
        for i in range(head + 1, end):
            s = lines[i].lstrip()
            if is_fence_line(s):
                infence = not infence
                continue
            if infence:
                continue
            _hl = re.match(r"^(#+)\s", lines[i])
            if not _hl or len(_hl.group(1)) > level:
                continue
            other = _heading_id(lines[i])
            om = re.match(r"^([A-Z]{1,3})(\d+)$", other or "")
            if om and om.group(1) == pre and int(om.group(2)) > n:
                pos = i
                break
    piece = list(block)
    if pos > 0 and lines[pos - 1].strip():
        piece.insert(0, "")
    # Nothing follows at the end of the file, so no blank line goes after the block there:
    # it would leave the file ending on a blank line it did not have before.
    if pos < len(lines) and lines[pos].strip():
        piece.append("")
    lines[pos:pos] = piece
    return pos


FINDINGS_KINDS = ("F", "S")
FINDINGS_TITLE = "Findings"
FINDINGS_NOTE = "_closed_"
FINDINGS4_LABEL = "§4 FINDINGS"      # how `archive` names §4 when it reports what it left
# Why `relocate_closed_findings` left an entry in §4 when moving it would damage the document.
FOLD_REASON = "inside or across a <details> fold"
FENCE_REASON = "holds an unclosed ``` fence"
NOPLACE_REASON = "no §99 Findings subsection could be placed"
REPARSE_REASON = "the move would change how another entry parses"
NESTED_LIVE_REASON = "a live entry is nested inside it"


def _h2_outside_fences(lines):
    """Indices of every `## ` heading outside a fenced block, in file order.
    """
    return [i for i, (l, st) in enumerate(zip(lines, scan_structure(lines)))
            if not st[0] and re.match(r"^##\s", l)]


def _governing_outside_fences(lines):
    """The governing § number of every line: the last `# `-`### ` §-numbered heading above it that
    sits OUTSIDE a fence. `archive` decides what leaves §4 by this, so a move is decided
    once."""
    gov, cur = [], None
    for l, st in zip(lines, scan_structure(lines)):
        if not st[0]:
            m = _CANON_HEAD_RE.match(l)
            if m:
                cur = m.group(1)
        gov.append(cur)
    return gov


def _findings_span(lines, title=FINDINGS_TITLE):
    heads = _h2_outside_fences(lines)
    for k, i in enumerate(heads):
        m = SECTION_RE.match(lines[i])
        if (m and m.group(1).startswith(ARCHIVE_SECTION + ".")
                and lines[i][m.end():].strip() == title):
            return i, (heads[k + 1] if k + 1 < len(heads) else len(lines))
    return None


def _has_archive_section(lines):
    """True when the doc has a `## §99` or `## §99.x` heading outside a fence."""
    for i in _h2_outside_fences(lines):
        m = SECTION_RE.match(lines[i])
        if m and m.group(1).split(".")[0] == ARCHIVE_SECTION:
            return True
    return False


def _add_findings_section(lines, title=FINDINGS_TITLE, note=FINDINGS_NOTE):
    """Create `## §99.<next free number> Findings` after the last §99.x section and return
    its span. None when the doc has no §99 to put it in, or when the heading could not be
    placed where the parser reads it as a section - then `lines` is left as it was.
    """
    heads = _h2_outside_fences(lines)
    last, minor = None, len([n for n, _t, _d in SCHEMA_SECTIONS
                             if n.startswith(ARCHIVE_SECTION + ".")])
    for k, i in enumerate(heads):
        m = SECTION_RE.match(lines[i])
        if not m or m.group(1).split(".")[0] != ARCHIVE_SECTION:
            continue
        last = k
        if "." in m.group(1):
            minor = max(minor, int(m.group(1).split(".")[1]))
    if last is None:
        return None
    pos = heads[last + 1] if last + 1 < len(heads) else len(lines)
    # after the last section's own text, not after the blank lines that precede the next heading
    while pos > heads[last] + 1 and not lines[pos - 1].strip():
        pos -= 1
    piece = ["", "## §%s.%d %s" % (ARCHIVE_SECTION, minor + 1, title), "", note]
    lines[pos:pos] = piece
    span = _findings_span(lines, title)
    if span is None:
        # the heading landed inside an unclosed fence, where nothing reads it as a section
        del lines[pos:pos + len(piece)]
    return span


def _destination(lines, eid, stray_name, create=False):
    """(label, span) for where entry `eid` belongs: its kind's section from KIND_SECTION_NUM,
    else the un-numbered `stray_name` section, else (None, None).

    A finding or specimen goes to the §99 Findings subsection instead. When the doc does not
    have one yet the answer is (label, None), and `create=True` makes it. So a caller can ask
    before it cuts a block and create the section only once the block is out, when creating
    it cannot shift a line number the caller is still holding. A doc with no §99 at all keeps
    the old home, §4."""
    kind = (re.match(r"[A-Z]+", eid or "") or [""])[0][:1]
    if kind in FINDINGS_KINDS and _has_archive_section(lines):
        span = _findings_span(lines)
        if span is None and create:
            span = _add_findings_section(lines)
        if span is None:
            return "§%s %s (new)" % (ARCHIVE_SECTION, FINDINGS_TITLE), None
        return "§" + SECTION_RE.match(lines[span[0]]).group(1), span
    num = KIND_SECTION_NUM.get(kind, (None, None))[1]
    if num:
        span = _section_span(lines, num=num)
        if span:
            return "§" + num, span
    span = _section_span(lines, name=stray_name)
    return (stray_name, span) if span else (None, None)


def _entry_end(e):
    """Index one past an entry's last line. `len(body.splitlines())` is one short when the
    body ends in a blank line - splitlines() drops the empty string after the final newline -
    and that left a blank line behind at every cut, one more on every run."""
    if e.get("cold"):
        return e["line"] - 1 + e.get("cold_rows", 1)
    infence = False
    for i, ln in enumerate(e["body"].split("\n")):
        if is_fence_line(ln.lstrip()):
            infence = not infence
        elif i and not infence and _GENERATED_BEGIN_RE.search(ln):
            return e["line"] - 1 + i
    return e["line"] - 1 + e["body"].count("\n") + 1


def _stamp_cut(lines, a, b):
    """(first override stamp in lines[a:b] outside a fence, or b; True when everything from
    that stamp to b is stamps and blank lines). A stamp is its OVERRIDE line and the lines
    after it up to a blank line, the span `parse_entries` reads as one attestation."""
    infence, c = False, b
    for i in range(a, b):
        s = lines[i].lstrip()
        if is_fence_line(s):
            infence = not infence
            continue
        if not infence and OVERRIDE_RE.match(lines[i]):
            c = i
            break
    in_stamp = False
    for i in range(c, b):
        ln = lines[i]
        if not ln.strip():
            in_stamp = False
        elif OVERRIDE_RE.match(ln):
            in_stamp = True
        elif not in_stamp:
            return c, False
    return c, True


def relocate_stray(lines, stray_name, left=None):
    """Move entries out of the un-numbered `stray_name` section into their kinds' sections.
    Mutates `lines`. Returns [(id, destination label)] for what moved. When `left` is a list,
    each entry left behind is appended to it as (id, reason, the line that says so), for
    `_print_stray_left`. Drops the stray heading once nothing is under it.

    Only entries the archiver would have moved are touched - an archived heading or a terminal
    status - and of those, only the ones with nothing still open in them. Anything else stays
    and is reported by the caller.
    """
    moved, kept = [], {}
    span = _section_span(lines, name=stray_name)
    if not span:
        return moved
    while True:
        span = _section_span(lines, name=stray_name)
        if not span:
            break
        head, end = span
        entries, _ = parse_entries(lines)
        stop = follows_stopsign_convention(entries)
        pick = None
        for e in entries:
            a = e["line"] - 1
            if not (head < a < end) or e["id"] in kept:
                continue
            st = status_of(e["body"])
            if not (e.get("archived") or st in TERMINAL_STATUS):
                m = STATUS_RE.search(e["body"])
                kept[e["id"]] = ("not finished (%s)" % ("Status %s" % st if st else "no Status"),
                                 m.group(0) if m else lines[a])
                continue
            label, dspan = _destination(lines, e["id"], stray_name)
            # (label, None) is a Findings subsection that does not exist yet - it is created
            # below, once the block is cut out
            if label is None or (dspan and dspan[0] == head):
                kept[e["id"]] = ("no section of its kind", lines[a])
                continue
            b = min(_entry_end(e), end)
            c, clean = _stamp_cut(lines, a, b)
            if not clean:
                kept[e["id"]] = ("text after a stamp", lines[c])
                continue
            why = _stray_entry_looks_live("\n".join(lines[a:c]), stop)
            if why:
                kept[e["id"]] = why        # possibly live work - the owner decides, not this
                continue
            pick = (e, label, b, c)
            break
        if not pick:
            break
        e, label, b, c = pick
        a = e["line"] - 1
        while c > a + 1 and not lines[c - 1].strip():
            c -= 1
        block = lines[a:c]
        # take the blank lines that followed the block with it, so the stray section does not
        # collect gaps; the stamps after them are left alone
        cut_end = c
        while cut_end < b and not lines[cut_end].strip():
            cut_end += 1
        cut = lines[a:cut_end]
        del lines[a:cut_end]
        label, dspan = _destination(lines, e["id"], stray_name, create=True)
        if dspan is None:
            # the Findings subsection could not be placed: put the entry back and say so,
            # rather than fail the whole run
            lines[a:a] = cut
            kept[e["id"]] = ("no section of its kind", lines[a])
            continue
        _insert_in_section(lines, dspan, e["id"], block)
        moved.append((e["id"], label))
    # An emptied stray section goes: a heading over nothing is the same clutter the move
    # removed. Only when it holds nothing at all - no entry, no stamp, no prose.
    span = _section_span(lines, name=stray_name)
    if span and not any(l.strip() for l in lines[span[0] + 1:span[1]]):
        at_eof = span[1] >= len(lines)
        del lines[span[0]:span[1]]
        if at_eof:
            while lines and not lines[-1].strip():
                lines.pop()
    elif span and _only_stamps(lines[span[0] + 1:span[1]]):
        del lines[span[0]]
        if span[0] < len(lines) and not lines[span[0]].strip():
            del lines[span[0]]
    if left is not None:
        left.extend((eid, why[0], why[1]) for eid, why in kept.items())
    return moved


def relocate_closed_findings(lines, stray_name, left=None):
    """Move the closed findings an older `archive` left in §4 into the §99 Findings subsection.
    Mutates `lines`. Returns [(id, destination label)] for what moved. When `left` is a list,
    each closed finding left in §4 is appended to it as (id, reason, the line that says so).
    """
    if not _has_archive_section(lines):
        return []
    entries, _ = parse_entries(lines)
    stop = follows_stopsign_convention(entries)
    gov = _governing_outside_fences(lines)
    scan = scan_structure(lines)
    spans = [(x["level"], x["line"] - 1, _entry_end(x)) for x in entries]
    picks, kept = [], {}
    for e in entries:
        a = e["line"] - 1
        if (e["id"][:1] not in FINDINGS_KINDS or not e.get("id_demoted")
                or gov[a] != "4"):
            continue
        if any(lv < e["level"] and s < a < t for lv, s, t in spans):
            continue
        b = _entry_end(e)
        c, clean = _stamp_cut(lines, a, b)
        if not clean:
            kept[e["id"]] = ("text after a stamp", lines[c])
            continue
        end = c
        while end > a + 1 and not lines[end - 1].strip():
            end -= 1
        part = scan[a:end]
        depth_before = scan[a - 1][1] if a > 0 else 0
        if (depth_before or part[-1][1] or sum(s[2] for s in part) != sum(s[3] for s in part)):
            kept[e["id"]] = (FOLD_REASON, lines[a])
            continue
        if sum(1 for l in lines[a:end] if is_fence_line(l)) % 2:
            kept[e["id"]] = (FENCE_REASON, lines[a])
            continue
        inner = [x for x in entries if x is not e and a < x["line"] - 1 < end
                 and not x.get("archived") and status_of(x["body"]) not in TERMINAL_STATUS]
        if inner:
            kept[e["id"]] = (NESTED_LIVE_REASON, lines[inner[0]["line"] - 1])
            continue
        why = _stray_entry_looks_live("\n".join(lines[a:c]), stop)
        if why:
            kept[e["id"]] = why        # possibly live work - the owner decides, not this
            continue
        picks.append((a, b, end, e["id"]))

    def refuse(reason):
        for _a, _b, _c, eid in picks:
            kept[eid] = (reason, lines[_a])
        if left is not None:
            left.extend((eid, why[0], why[1]) for eid, why in kept.items())
        return []

    # Everything below happens on a copy, and the copy replaces `lines` only once it is checked.
    work = list(lines)
    # Cut bottom-up so the line numbers of the entries above stay valid. The entries do not
    # overlap: each body ends at the next heading of its own level or shallower.
    blocks = []
    for a, b, c, eid in sorted(picks, reverse=True):
        cut_end = c
        while cut_end < b and not work[cut_end].strip():
            cut_end += 1
        blocks.append((eid, work[a:c]))
        del work[a:cut_end]
    moved = []
    for eid, block in reversed(blocks):
        label, span = _destination(work, eid, stray_name, create=True)
        if span is None:
            return refuse(NOPLACE_REASON)
        _insert_in_section(work, span, eid, block)
        moved.append((eid, label))
    if moved:
        sig = lambda ls: sorted((x["id"], x["title"], bool(x.get("archived")))
                                for x in parse_entries(ls)[0])
        if sig(work) != sig(lines):
            return refuse(REPARSE_REASON)
        lines[:] = work
    if left is not None:
        left.extend((eid, why[0], why[1]) for eid, why in kept.items())
    return moved


def _only_stamps(section_lines):
    """True if every paragraph in `section_lines` is an override stamp, and there is one.

    A stamp is an `<!-- ORCHDOC:OVERRIDE -->` line plus any lines after it up to a blank
    line, the same unit `_stamp_cut` uses. Any other paragraph means the section still
    holds content, so its heading stays."""
    seen = in_stamp = False
    for l in section_lines:
        if not l.strip():
            in_stamp = False
        elif OVERRIDE_RE.match(l):
            seen = in_stamp = True
        elif not in_stamp:
            return False
    return seen


def _print_stray_left(dest_name, left):
    """What `archive` left in the stray section, and why, so nothing stays there unexplained.
    `left` is relocate_stray's (id, reason, line) list; each reason gets its own heading, so
    an open entry is never reported as one with nowhere to go."""
    groups = (
        ("may still be live work - tick or strike the line, or reopen the entry in §2/§3;"
         " the next archive moves a closed one",
         lambda r: r in ("unticked box", "open sub-item", NESTED_LIVE_REASON)
         or r.startswith("Status is")),
        ("not finished - an open entry under this heading belongs in §2/§3",
         lambda r: r.startswith("not finished")),
        ("text follows an override stamp inside the entry, so where it ends is unclear -"
         " move it by hand", lambda r: r == "text after a stamp"),
        ("no section of their kind to go to", lambda r: r == "no section of its kind"),
        ("moving them would split a <details> fold or a ``` fence, or change how the rest of"
         " the doc parses - move them by hand",
         lambda r: r in (FOLD_REASON, FENCE_REASON, NOPLACE_REASON, REPARSE_REASON)),
    )
    for title, test in groups:
        rows = [x for x in left if test(x[1])]
        if not rows:
            continue
        print("  left in `## %s`, %s:" % (dest_name, title))
        for eid, why, line in rows:
            print("    %-10s %-24s %s" % (eid, why, line.strip()[:80]))


def cmd_archive(args):
    """
    Move terminal-status entries out of sections that promise live items.

    A RESOLVED decision under a section that promises live items is clutter. The active list has to hold ONLY active items or the reader
    cannot trust it - which is the same property as the generated plate, applied to the
    body of the document.
    """
    doc = resolve_doc_arg(args.doc)
    if not doc or not doc.exists():
        print("no such doc: %s" % doc, file=sys.stderr)
        return 2
    if refuse_if_not_mine(doc, "archive", getattr(args, "not_mine", False)):
        return 1
    dest_name = args.into

    with _lock(doc):
        _before = doc.read_text(encoding="utf-8")
        lines = _before.splitlines()
        left = []
        _had_stray = _section_span(lines, name=dest_name) is not None
        relocated = relocate_stray(lines, dest_name, left=left)
        dropped = _had_stray and _section_span(lines, name=dest_name) is None
        left4 = []
        relocated4 = relocate_closed_findings(lines, dest_name, left=left4)
        entries, sections = parse_entries(lines)

        movers, held = [], []
        _govmap = _governing_outside_fences(lines)
        for e in entries:
            if e.get("archived"):
                continue
            st = status_of(e["body"])
            _gov = _govmap[e["line"] - 1]
            _live = is_active_section(e["section"]) or bool(
                _gov and _gov.split(".")[0] in ("2", "3", "4"))
            if st in TERMINAL_STATUS and _live:
                if archive_holds(e["body"], follows_stopsign_convention(entries),
                                 e["id"]) is not None:
                    held.append(e["id"])
                    continue
                movers.append(e)
        if held:
            print("orchdoc archive - %s" % doc.name)
            print("  HELD BACK, terminal status but a sub-item is still open: %s"
                  % ", ".join(held))
            print("  the rule: an item moves to 99 only when ALL its sub-items are")
            print("  done. Mark the container IN PROGRESS and strike the finished sub-items -")
            print("  they stay visible, which is the point: seeing where the done work sits")
            print("  is what makes the remaining decision readable.")
            print()
        _cold_any = (not movers and not relocated and not dropped and not relocated4
                     and cold_enabled(doc) and bool(cold_plan(doc, lines)[0]))
        if not movers and not relocated and not dropped and not relocated4 and not _cold_any:
            if not held:
                print("orchdoc archive - %s" % doc.name)
                print("  no terminal-status entries are sitting in an active section.")
            _print_stray_left(dest_name, left)
            _print_stray_left(FINDINGS4_LABEL, left4)
            return 0

        # Kept so a misplaced insert can be refused rather than written - see below the loop.
        _pre_move = list(lines)
        _renamed = {}
        refused_moves = []
        # Cut bottom-up so earlier line numbers stay valid.
        blocks = []
        for e in sorted(movers, key=lambda x: x["line"], reverse=True):
            start = e["line"] - 1
            end = _entry_end(e)
            blocks.append((e["id"], status_of(e["body"]), lines[start:end]))
            del lines[start:end]

        placed = []
        if blocks:
            for _id, _st, blk in reversed(blocks):
                blk = list(blk)
                if blk and blk[0].startswith("#"):
                    head = re.sub(r"^(#+)\s*\S*\s*\*{0,2}%s\*{0,2}\s*[-–—.:]\*{0,2}\s*"
                                  % re.escape(_id), r"\1 ", blk[0])
                    _m_hash = re.match(r"^(#+)\s*(.*)$", head)
                    if _m_hash and ID_RE.match(strip_decoration(_m_hash.group(2))):
                        head = "%s %s - %s" % (_m_hash.group(1), _st, _m_hash.group(2))
                    _old_t = re.match(r"^#{1,6}\s+(.*)$", blk[0])
                    blk[0] = head.rstrip() + archived_heading_suffix(_id, _st)
                    _new_t = re.match(r"^#{1,6}\s+(.*)$", blk[0])
                    if _old_t and _new_t:
                        _renamed[(_id, _old_t.group(1).rstrip())] = _new_t.group(1).rstrip()
                while len(blk) > 1 and not blk[-1].strip():
                    blk.pop()
                label, span = _destination(lines, _id, dest_name, create=True)
                if span is None:
                    lines += ["", "## %s" % dest_name, ""]
                    label, span = dest_name, _section_span(lines, name=dest_name)
                _insert_in_section(lines, span, _id, blk)
                placed.append((_id, _st, label))
            _want = sorted(
                (x["id"], _renamed.get((x["id"], x["title"]), x["title"]),
                 True if (x["id"], x["title"]) in _renamed else bool(x.get("archived")))
                for x in entries)
            _got = sorted((x["id"], x["title"], bool(x.get("archived")))
                          for x in parse_entries(lines)[0])
            if _want != _got:
                lines[:] = _pre_move
                refused_moves = [p[0] for p in placed]
                placed = []

        _old_lines = _before.splitlines()
        _pspan, _pwhy = plate_span(_old_lines)
        if not _pwhy and _pspan:
            if plate_generated_on(doc, _old_lines) is not None:
                _nspan, _nwhy = plate_span(lines)
                if not _nwhy and _nspan:
                    lines[_nspan[0]:_nspan[1] + 1] = build_plate_block(
                        parse_entries(lines, doc=doc)[0], lines)
        # The section index at the top lists every numbered section. When this run adds
        # `§99.x Findings` an index that was current before it stays current - the same rule
        # as the plate above, and nothing else would notice the index missing a section.
        _ispan, _iwhy = index_span(_old_lines)
        if (not _iwhy and _ispan
                and _old_lines[_ispan[0]:_ispan[1] + 1] == render_index(_old_lines)):
            _nspan, _nwhy = index_span(lines)
            if not _nwhy and _nspan:
                lines[_nspan[0]:_nspan[1] + 1] = render_index(lines)

        cold_moved, cold_held, cold_why, cold_new = [], {}, "", None
        if cold_enabled(doc) and not getattr(args, "no_cold", False):
            if not cold_safe_text("\n".join(lines) + "\n"):
                cold_why = "the doc holds a carriage return or another line break; nothing moved"
            else:
                _craw, _cblocks, _co, _cbad = read_cold_file(doc)
                if _cbad:
                    cold_why = "%s: %s; nothing moved" % (cold_rel(doc), _cbad)
                else:
                    _cmoves, cold_held = cold_plan(
                        doc, lines, exclude={p[0] for p in placed}
                        | {r[0] for r in relocated} | {r[0] for r in relocated4})
                    _nl, cold_new, cold_moved, cold_why = cold_apply(
                        doc, lines, _cmoves, _craw, _cblocks)
                    if cold_moved and not cold_why:
                        lines = _nl
                        if not args.dry_run:
                            # The archive file first: a doc that names a block is never on disk
                            # before the block is.
                            cold_write(doc, cold_new, _craw)

        if not args.dry_run:
            write_doc(doc, "\n".join(lines) + "\n", expect=_before,
                      removes=["## " + dest_name])     # that heading goes once it is empty
        elif getattr(args, "text_out", None) is not None:
            args.text_out.append("\n".join(lines) + "\n")

    print("orchdoc archive - %s - %s"
          % (doc.name, "DRY RUN (nothing written)" if args.dry_run else "APPLIED"))
    print()
    if placed:
        print("  %d finished entr%s would leave the active sections:"
              % (len(placed), "y" if len(placed) == 1 else "ies"))
        for _id, _st, label in placed:
            print("    %-10s %-10s -> %s" % (_id, _st, label))
    if refused_moves:
        print("  REFUSED, nothing in this batch moved: placing %s would have changed how another"
              " entry parses" % ", ".join(refused_moves))
        print("  (an insert landed inside a fence or a <details> fold). Move them by hand.")
    if relocated:
        print("  %d entr%s moved out of `## %s` into %s own section:"
              % (len(relocated), "y" if len(relocated) == 1 else "ies", dest_name,
                 "its" if len(relocated) == 1 else "their"))
        for _id, label in relocated:
            print("    %-10s -> %s" % (_id, label))
    if dropped:
        print("  `## %s` held nothing after the move, so its heading was removed." % dest_name)
    if relocated4:
        import textwrap
        print("  %d closed finding%s moved out of §4 into %s, unchanged:"
              % (len(relocated4), "" if len(relocated4) == 1 else "s",
                 ", ".join(sorted({lb for _i, lb in relocated4}))))
        for row in textwrap.wrap(", ".join(i for i, _lb in relocated4), 88):
            print("    " + row)
    _print_stray_left(dest_name, left)
    _print_stray_left(FINDINGS4_LABEL, left4)
    if cold_moved or cold_why:
        import textwrap
        if cold_moved and not cold_why:
            print("  %d section-99 entr%s older than %d days %s to %s (heading lines stay):"
                  % (len(cold_moved), "y" if len(cold_moved) == 1 else "ies", COLD_AGE_DAYS,
                     "would move" if args.dry_run else "moved", cold_rel(doc)))
            for row in textwrap.wrap(", ".join(cold_moved), 88):
                print("    " + row)
        if cold_why:
            print("  [REFUSE] %s: %s" % (cold_rel(doc), cold_why))
    if args.dry_run:
        print()
        print("  Re-run with --commit to move them. Nothing is deleted; they move.")
    return 0
