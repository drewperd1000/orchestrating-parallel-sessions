"""
<!-- subject: orchestration -->

**Two inputs, not four.** Owner and status had already done their work upstream, and
weighting a signal that has already been applied is how a ranking launders the id order it
started from as a judgement.
"""
import re
import sys
from datetime import date, datetime
from pathlib import Path

# The one word. A scale re-invents the collapse described above; one mark stays meaningful
# because most entries do not carry it.
MARK = "NOW"

PRIORITY_RE = re.compile(
    r"^\*\*Priority:\*\*\s*(NOW)\b\s*(?:\(\s*proposed(?:\s+by\s+(o\d+)\??)?\s*\))?",
    re.M | re.I)

PROPOSE_TIERS = ("NOW", "Critical", "High", "Medium", "Low", "Don't do")
PROPOSE_LEVELS = ("Critical", "High")
CATEGORIES = ("launch-blocking", "money", "security-legal", "data-loss", "blocks-another-orch")
_CATEGORY_RE = re.compile(r"^(%s)[ \t]*:[ \t]*(\S.*)$" % "|".join(CATEGORIES), re.I)
PROPOSAL_RE = re.compile(
    r"^\*\*Priority:\*\*[ \t]*(NOW|Critical|High|Medium|Low|Don['’]t do)[ \t]*"
    r"\([ \t]*proposed(?:[ \t]+by[ \t]+(o\d+)\??)?[ \t]*\)(?:[ \t]*[-–—][ \t]*(.*?))?[ \t]*$",
    re.M | re.I)


def proposal_of(body):
    """(tier, proposer, why) for a `(proposed by oN)` line of any tier, else None."""
    m = PROPOSAL_RE.search(body or "")
    if not m:
        return None
    tier = choice_norm(m.group(1))
    return tier, (m.group(2) or "?"), (m.group(3) or "").strip()


def split_why(why):
    """(category, what it blocks) from a proposal's text, or (None, text) when it has neither."""
    m = _CATEGORY_RE.match((why or "").strip())
    return (m.group(1).lower(), m.group(2).strip()) if m else (None, (why or "").strip())


def proposed_level(body):
    """(level, proposer, category, what) for a Critical or High proposal with a valid category and
    a what-it-blocks text, else None."""
    p = proposal_of(body)
    if not p or p[0] not in PROPOSE_LEVELS:
        return None
    cat, what = split_why(p[2])
    return (p[0], p[1], cat, what) if cat and what else None


def level_info(body):
    """What the Reader shows as a badge: None, or a dict
    {level, mine (the human's bare mark), proposer, category, what}. Any tier, legacy ones included."""
    ch = choice_of(body)
    if ch:
        return {"level": ch, "mine": True, "proposer": "", "category": "", "what": ""}
    mark, proposer = explicit_of(body)
    if mark and not proposer:
        return {"level": MARK, "mine": True, "proposer": "", "category": "", "what": ""}
    p = proposal_of(body)
    if not p:
        return None
    cat, what = split_why(p[2])
    return {"level": p[0], "mine": False, "proposer": p[1], "category": cat or "",
            "what": what}


def explicit_of(body):
    m = PRIORITY_RE.search(body or "")
    if not m:
        return None, None
    proposed = "(proposed" in (m.group(0) or "").lower()
    return MARK, (m.group(2) or "?") if proposed else None


CHOICES = ("NOW", "Critical", "High", "Medium", "Low", "Hold for Review", "Don't do")
CHOICE_CLASS = {"NOW": "A", "Critical": "B", "High": "B", "Medium": "C", "Low": "C", "Hold for Review": "C",
                "Don't do": "D"}
DONT_DO = "Don't do"
_CHOICE_LINE = re.compile(r"^\*\*Priority:\*\*[ \t]*(.+?)[ \t]*$", re.M)
_CLASS_LINE = re.compile(r"^\*\*Class:\*\*[ \t]*([A-D])\b", re.M)


def choice_norm(text):
    """The canonical choice for `text` (any case; a curly apostrophe; "dont do"), else None."""
    t = re.sub(r"\s+", " ", (text or "").replace("’", "'")).strip().lower()
    t = t.replace("dont do", "don't do")
    return next((c for c in CHOICES if c.lower() == t), None)


RECORDED_RE = re.compile(r"(Critical|High) \(the human, (?:batch (R\d+)|(o\d+):(D\d+[a-z]?)), "
                         r"(\d{1,2}:\d{2}) P[SD]?T (\d{4}-\d{2}-\d{2})\)")


def choice_of(body):
    for m in _CHOICE_LINE.finditer(body or ""):
        if "(proposed" in m.group(1).lower():
            continue
        record = RECORDED_RE.fullmatch(m.group(1))
        c = record.group(1) if record else choice_norm(m.group(1))
        if c:
            return c
    return None


def class_of(body):
    """The choice outranks the class.
    """
    c = choice_of(body)
    if c:
        return CHOICE_CLASS[c]
    m = _CLASS_LINE.search(body or "")
    return m.group(1) if m else None


# The night shift is opt-in: it takes only an entry that carries the field line
# `**Night shift:** OK`, because an unattended run must not pick up a production release or a key
# rotation. Fenced blocks and HTML comments are blanked first: a field line shown there is an
# example, not a mark.
_NIGHT_LINE = re.compile(r"^\*\*Night shift:\*\*[ \t]*(.*?)[ \t]*$", re.M)
_SHOWN_BLOCK = re.compile(r"^[ \t]*(```|~~~).*?(?:^[ \t]*\1|\Z)|<!--.*?-->", re.M | re.S)


def night_shift_ok(body):
    """True when the entry's `**Night shift:**` field line says exactly OK. No line, any other
    value, or two lines that disagree is False. Only a line that starts with the field counts, so
    a mention in prose, a quotation, a code span or a checkbox does not."""
    values = _NIGHT_LINE.findall(_SHOWN_BLOCK.sub("", body or ""))
    return bool(values) and all(v == "OK" for v in values)


# What `orchdoc.py add --kind work` writes after the letter when no --class was given. The letter
# is a guess, so W-NOCLASS still reports the entry and the night shift does not take it.
DEFAULT_CLASS_REASON = "default, not assessed"


def is_default_class(body):
    """True when the class in force is the unassessed one `add` wrote (no the human choice)."""
    # Only the text straight after the letter counts, so "C - tooling; was default, not assessed"
    # is an assessed class.
    return not choice_of(body) and class_reason(body).startswith(DEFAULT_CLASS_REASON)


def age_days(opened, today=None):
    """Days since the entry was opened, or None when it never said."""
    if not opened:
        return None
    try:
        d = datetime.fromisoformat(str(opened)[:10]).date()
    except (ValueError, TypeError):
        return None
    return ((today or date.today()) - d).days


def referrer_count(entry_id, siblings):
    """How many OTHER live entries in the same doc name this one.
    """
    return referrer_counts(siblings).get(entry_id, 0)


_ID_TOKEN = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,2}\d{1,4}[a-z]?)(?![A-Za-z0-9])")


def referrer_counts(bodies):
    """{entry_id: how many of these bodies name it} - one pass, not one pass per id.
    """
    counts = {}
    for b in bodies:
        for tok in set(_ID_TOKEN.findall(b or "")):
            counts[tok] = counts.get(tok, 0) + 1
    return counts


DEPENDS_LINE = re.compile(r"(?mi)^\*\*(?:Depends|Blocked-by|Waiting-on|Sequenced-behind):?"
                          r"\*\*([^\n]*)$")


def blocker_counts(bodies):
    """{entry_id: how many bodies DECLARE a dependency on it} - the real edge, not a mention.

    #: failure-value: {}   # a body with no Depends line contributes nothing, which is the
    #                        same as an unparsed one. That is correct here: both mean "no
    #                        declared edge", and the caller shows a mention count either way.
    """
    counts = {}
    for b in bodies:
        for m in DEPENDS_LINE.finditer(b or ""):
            for tok in set(_ID_TOKEN.findall(m.group(1))):
                counts[tok] = counts.get(tok, 0) + 1
    return counts


def _refs(entry_id, bodies, counts):
    """One definition of "how many name it", whether or not a tally was handed in."""
    if counts is None:
        counts = referrer_counts(bodies)
    return counts.get(entry_id, 0)


OWNER_TIER = {"NOW": 0, "Critical": 1, "High": 2, "Medium": 3, "Low": 7, "Hold for Review": 8,
             "Don't do": 9}
PROPOSED_TIER = {"Critical": 4, "High": 5}
COMPUTED_TIER = 6
# What a caller uses when ranking failed: after every real tier.
FALLBACK_TIER = 99


def rank_key(entry_id, body, sibling_bodies, today=None, counts=None):
    """A sort key. Lower sorts FIRST. Every component is explainable on its own.
    """
    mark, proposed = explicit_of(body)
    humans = 0 if (mark and not proposed) else COMPUTED_TIER
    ch = choice_of(body)
    if ch:
        humans = OWNER_TIER[ch]
    elif humans == COMPUTED_TIER:
        pl = proposed_level(body)
        if pl:
            humans = PROPOSED_TIER[pl[0]]
    refs = _refs(entry_id, sibling_bodies, counts)
    age = age_days(_opened(body), today) or 0
    return (humans, -refs, -age, entry_id)


def reason(entry_id, body, sibling_bodies, today=None, counts=None, blockers=None):
    """Why this sits where it does - the sentence that makes the order defensible.
    """
    mark, proposed = explicit_of(body)
    if mark and not proposed:
        return "you marked it NOW"
    refs = _refs(entry_id, sibling_bodies, counts)
    age = age_days(_opened(body), today)
    bits = []
    if blockers is None:
        blockers = blocker_counts(sibling_bodies)
    blocked = blockers.get(entry_id, 0)
    if blocked:
        bits.append("%d entr%s waiting on it" % (blocked, "y is" if blocked == 1 else "ies are"))
    if refs:
        bits.append("named by %d" % refs)
    if age:
        bits.append("open %d day%s" % (age, "" if age == 1 else "s"))
    if proposed:
        bits.append("%s proposes NOW" % proposed)
    elif proposal_of(body) and proposal_of(body)[0] != MARK:
        bits.append("%s proposes %s" % (proposal_of(body)[1], proposal_of(body)[0]))
    return ", ".join(bits) or "nothing waiting on it, named by nothing"


def reason_short(entry_id, body, sibling_bodies, today=None, counts=None, blockers=None):
    """The same facts, sized for a table cell.
    """
    mark, proposed = explicit_of(body)
    if mark and not proposed:
        return "\u2b50 yours"
    refs = _refs(entry_id, sibling_bodies, counts)
    age = age_days(_opened(body), today)
    if blockers is None:
        blockers = blocker_counts(sibling_bodies)
    blocked = blockers.get(entry_id, 0)
    bits = []
    if blocked:
        bits.append("%d waiting" % blocked)
    if refs:
        bits.append("named %d" % refs)
    if age:
        bits.append("%dd" % age)
    if proposed:
        bits.append("%s asks" % proposed)
    elif proposal_of(body) and proposal_of(body)[0] != MARK:
        bits.append("%s asks %s" % (proposal_of(body)[1], proposal_of(body)[0]))
    return ", ".join(bits) or "-"


_OPENED = re.compile(r"\*\*Opened:\*\*\s*([0-9]{4}-[0-9]{2}-[0-9]{2})")


def _opened(body):
    m = _OPENED.search(body or "")
    return m.group(1) if m else None


QUEUE_CLASSES = ("A", "B", "C")
_CLASS_REASON = re.compile(r"^\*\*Class:\*\*[ \t]*[A-D]\b[ \t]*[-–—:]?[ \t]*(.*?)[ \t]*$",
                           re.M)


def _base_class(body):
    c = class_of(body)
    if c == "A" and choice_of(body) != "NOW":
        return "B"
    return c


_QUALIFIED_ID = re.compile(r"(?<![A-Za-z0-9])(o\d+):(?=[A-Z]{1,2}\d{1,4}[a-z]?(?![A-Za-z0-9]))")


def _drop_foreign(body, doc):
    if not doc or not body:
        return body
    out, pos = [], 0
    for m in _QUALIFIED_ID.finditer(body):
        if m.group(1) == doc:
            continue
        tok = _ID_TOKEN.match(body, m.end())
        out.append(body[pos:m.start()])
        pos = tok.end() if tok else m.end()
    out.append(body[pos:])
    return "".join(out)


def _lifters(bodies, doc=None):
    """{entry_id: count} of declared dependencies from the open A and B bodies among `bodies`."""
    return blocker_counts([_drop_foreign(b, doc) for b in bodies
                           if _base_class(b) in ("A", "B")])


def _lifted(entry_id, body, lifters):
    c = _base_class(body)
    if c in (None, "C") and lifters.get(entry_id, 0):
        return "B"
    return c or "C"


def effective_class(entry_id, body, sibling_bodies, doc=None):
    """A, B, C or D for one open entry. `sibling_bodies` are the other open entries' bodies;
    `doc` is the document's name, so a dependency on another document's entry is not read
    as one on this document's entry with the same number."""
    return _lifted(entry_id, body, _lifters(sibling_bodies, doc))


def classes_for_doc(entries, doc=None):
    """({"A": [(id, body)], "B": [...], "C": [...], "D": [...]}, [ids with no assessed class]).

    `entries` is [(id, body)] for the open W entries of one document, in document order;
    `doc` is that document's name (see `effective_class`).
    """
    lifters = _lifters([b for _i, b in entries], doc)
    groups = {"A": [], "B": [], "C": [], "D": []}
    unclassed = []
    for eid, b in entries:
        groups[_lifted(eid, b, lifters)].append((eid, b))
        if class_of(b) is None or is_default_class(b):
            unclassed.append(eid)
    return groups, unclassed


def _id_key(entry_id):
    m = re.match(r"^([A-Za-z]*)(\d+)(.*)$", entry_id or "")
    return (m.group(1), int(m.group(2)), m.group(3)) if m else (entry_id or "", 0, "")


def queue(docs, today=None):
    """Every open entry across `docs` ({doc name: [(id, body)]}) in reading order.

    Returns [(doc, id, body, class)]: class A, B, C; inside a class oldest `**Opened:**` first
    (an entry with no date after the dated ones), ties by doc name then id. D is never queued.
    """
    rows = []
    for doc, entries in docs.items():
        groups, _un = classes_for_doc(entries, doc)
        for cls in QUEUE_CLASSES:
            for eid, b in groups[cls]:
                age = age_days(_opened(b), today)
                rows.append((QUEUE_CLASSES.index(cls), age is None, -(age or 0), doc,
                             _id_key(eid), eid, b, cls))
    rows.sort(key=lambda r: r[:5])
    return [(r[3], r[5], r[6], r[7]) for r in rows]


def class_reason(body):
    """What the human's own choice says, else the text after the letter on the `**Class:**` line."""
    ch = choice_of(body)
    if ch:
        return "the human chose %s" % ch
    m = _CLASS_REASON.search(body or "")
    return m.group(1) if m else ""


def _title(entry):
    t = entry.get("title") or ""
    return re.sub(r"^[^\w]*%s\b\s*[-–—:]?\s*" % re.escape(entry.get("id") or ""), "",
                  t).strip()


def open_entries(doc_path):
    """[(id, title, body)] for the open W entries of one OrchDoc file (orchdoc's own parser)."""
    import orchdoc as od
    lines = Path(doc_path).read_text(encoding="utf-8").splitlines()
    entries, _ = od.parse_entries(lines)
    return [(e["id"], _title(e), e["body"]) for e in entries
            if not e.get("archived") and re.match(r"^W\d", e["id"])
            and od.status_of(e["body"]) == "OPEN"]


def _doc_name(path):
    return re.sub(r"^ORCHESTRATOR-DECISIONS-|\.md$", "", Path(path).name)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="priority.py",
                                 description="Open W entries by class and queue order.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classes", help="one document's open W entries grouped by class")
    c.add_argument("--doc", required=True, help="o99, ORCHESTRATOR-DECISIONS-o99.md or a path")
    sub.add_parser("queue", help="the fleet queue: class order, then oldest first")
    args = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import orchdoc as od
    if args.cmd == "classes":
        doc = od.resolve_doc_arg(args.doc)
        if not doc or not Path(doc).exists():
            print("no such doc: %s" % doc, file=sys.stderr)
            return 2
        items = open_entries(doc)
        titles = {i: t for i, t, _b in items}
        groups, unclassed = classes_for_doc([(i, b) for i, _t, b in items], _doc_name(doc))
        for cls in ("A", "B", "C", "D"):
            print("Class %s%s (%d)" % (cls, " (never queued)" if cls == "D" else "",
                                       len(groups[cls])))
            for eid, b in groups[cls]:
                tag = " [unclassed]" if eid in unclassed else ""
                why = class_reason(b)
                print("  %s  %s%s%s" % (eid, titles.get(eid, ""), tag, "  - " + why if why else ""))
        if unclassed:
            print("Unclassed (counted as C): %s" % ", ".join(unclassed))
        return 0
    docs, titles = {}, {}
    for p in sorted(Path(od.PROJECTS).glob("ORCHESTRATOR-DECISIONS-o*.md")):
        name = _doc_name(p)
        items = open_entries(p)
        docs[name] = [(i, b) for i, _t, b in items]
        titles.update({(name, i): t for i, t, _b in items})
    for doc, eid, _b, cls in queue(docs):
        print("%s  %s:%s  %s" % (cls, doc, eid, titles.get((doc, eid), "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
