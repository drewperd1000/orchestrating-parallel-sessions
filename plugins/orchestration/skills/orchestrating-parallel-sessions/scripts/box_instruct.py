"""One instruction about ONE checkbox of an entry.

A person can approve some boxes of an entry and give feedback on one other box without naming
that box in the entry's own instruction. The Reader sends the box's text as one extra field,
`box`, beside the instruction text. This module is the one place that turns the pair into the
text stored in the OrchDoc, in this format:

    Instruction on box: <box text>
    <what the person typed>

The stored note is an ordinary INSTRUCTION note whose text opens with that line, so
`orchdoc.py note --list --unseen`, the Stop hook and the Reader's instruction display all show
which box it is about with no change to the note line format. A note with no box is unchanged.
"""
import re

BOX_PREFIX = "Instruction on box: "
BOX_MAX = 400


def clean_box(box):
    """The box text as one line, at most BOX_MAX characters; None when there is none."""
    if not isinstance(box, str):
        return None
    t = re.sub(r"\s+", " ", box).strip()
    if not t:
        return None
    if len(t) > BOX_MAX:
        t = t[:BOX_MAX - 3].rstrip() + "..."
    return t


def entry_has_box(body, box):
    """True when `box` names one of the boxes of the entry whose markdown is `body`, open or
    ticked, by the same match `orchdoc.py tick-box` uses (the same words, else the same letters
    and digits). The Reader refuses any other `box`: the field comes from
    the page, and only a box that is really on the entry may be named in a stored note."""
    b = clean_box(box)
    if b is None or not isinstance(body, str):
        return False
    import orchdoc  # lazy: only an instruction on a box needs it
    spans = orchdoc.todo_box_spans(body) + orchdoc.todo_box_spans(body, True)
    return bool(orchdoc._box_matches(spans, b))


def entry_body(doc_path, eid):
    """The markdown of the live entry `eid` in the OrchDoc at `doc_path`, or None."""
    import orchdoc
    from pathlib import Path
    try:
        lines = Path(doc_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    es = [e for e in orchdoc.parse_entries(lines)[0] if e["id"] == eid and not e.get("archived")]
    return es[0]["body"] if len(es) == 1 else None


def compose(box, text):
    """The text to store: the box line, then the instruction; just `text` when no box."""
    b = clean_box(box)
    return text if b is None else "%s%s\n%s" % (BOX_PREFIX, b, text)
