# orchdoc part "sessions": lines moved unchanged from orchdoc.py, run there by _include("sessions"); not importable alone.


REGISTRY = PROJECTS / "ORCHESTRATOR-REGISTRY.md"


def registry_status(oid):
    """The status word the REGISTRY carries for this orchestrator, or None.

    The registry is the record of that intent, so it is the authority on whether quiet is a
    finding. Parsed by SHAPE - the last cell of the row whose first cell is `oN` - rather than
    by prose, because the descriptions in that column are long and change often.
    """
    try:
        text = REGISTRY.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        if cells[0].strip("`* ").lower() != oid:
            continue
        last = cells[-1].lower()
        for word in ("retired", "graduated", "dormant", "active", "consolidated"):
            if word in last:
                return word
    return None


SELF_STAMP = re.compile(
    r"\*\*(?:Attested-by|Reviewed|Opened|Recorded|Resolved):\*\*[^\n]*?(\d{4}-\d{2}-\d{2})")


def last_worked(doc):
    """Days since this orchestrator last stamped its OWN doc, or None if it never has.

    A dated stamp inside the doc is written by that orchestrator while doing the work. No other
    session can move it, which is exactly the property the other three lacked.
    """
    try:
        text = doc.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    dates = sorted(set(SELF_STAMP.findall(text)))
    if not dates:
        return None
    try:
        newest = _dt.date.fromisoformat(dates[-1])
    except ValueError:
        return None
    return (_dt.date.today() - newest).days


def cmd_sessions(args):
    """Which OrchDocs have a session naming them, and which do not.

    Widening the matcher covers the prefixes anyone thought of. This covers the one nobody did,
    by asking the question from the other end: every OrchDoc declares an owner in its filename,
    so does any session name that owner? A doc with no session is either a retired orchestrator
    or a rename that broke identification, and the two are told apart by looking.
    """
    docs = {}
    for p in sorted(PROJECTS.glob("ORCHESTRATOR-DECISIONS-*.md")):
        oid = doc_owner_id(p)
        if oid:
            docs[oid] = p.name

    seen = {}
    try:
        for f in _app_session_files():
            d = session_head(f)
            if d is None:
                continue
            title = (d.get("title") or "").strip()
            m = TITLE_ID.match(title)
            if m:
                seen.setdefault(m.group(1).lower(), []).append((title, d.get("isArchived")))
    except Exception as e:
        print("  [WARN] could not read the session store: %s" % e)

    unnamed = [o for o in docs if o not in seen]
    orphan = [o for o in seen if o not in docs]

    print("orchestrator docs: %d   of which the hook can IDENTIFY a session for: %d"
          % (len(docs), len(seen)))
    print("(identifiable is not active - see LAST-WORKED, which no other session can move)")
    print()
    for oid in sorted(docs, key=lambda s: int(s[1:])):
        rows = seen.get(oid) or []
        live = [t for t, arch in rows if not arch]
        mark = "ok  " if live else ("arch" if rows else "NONE")
        age = last_worked(PROJECTS / docs[oid])
        when = ("never stamped" if age is None
                else "today" if age == 0
                else "%d days" % age)
        status = registry_status(oid)
        quiet = age is None or age > 14
        flag = (" <- COLD" if quiet and status in (None, "active")
                else "  (%s)" % status if status else "")
        print("  [%s] %-5s %-30s %-14s %s%s"
              % (mark, oid, docs[oid][:30], when,
                 (live or [t for t, _ in rows] or ["-- no session names this doc --"])[0][:30],
                 flag))

    if orphan:
        print()
        print("  sessions naming an orchestrator with no doc: %s" % ", ".join(sorted(orphan)))
    if unnamed:
        print()
        print("  \u26d4 %d doc(s) have NO session naming them. Each is either a retired"
              % len(unnamed))
        print("     orchestrator - fine - or a session renamed into a shape the matcher no")
        print("     longer parses, in which case its Stop hook is SILENT and nothing else")
        print("     would say so. Check the titles in the sidebar against: %s"
              % ", ".join(sorted(unnamed)))
    return 0


def cmd_registry(args):
    """Scope conflicts in ORCHESTRATOR-REGISTRY.md - the parts that are FACTS, not prose.
    """
    reg = PROJECTS / "ORCHESTRATOR-REGISTRY.md"
    if not reg.exists():
        print("no ORCHESTRATOR-REGISTRY.md at %s" % reg, file=sys.stderr)
        return 2
    text = reg.read_text(encoding="utf-8", errors="replace")

    rows = []
    for ln in text.split("\n"):
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        oid = cells[0].strip("`* ")
        if re.fullmatch(r"o\d+", oid):
            rows.append((oid, cells[1], cells[-1]))

    rc = 0
    print("orchdoc registry - %d row(s)" % len(rows))

    claims, notes = {}, []
    for oid, desc, _status in rows:
        for sent in re.split(r"(?<=[.!?])\s+|—|–", desc):
            for m in re.finditer(r"<your-github-user>/([A-Za-z0-9._-]+)", sent):
                repo = m.group(1).lower()
                others = sorted(set(re.findall(r"\bo\d+\b", sent)) - {oid})
                if others:
                    notes.append((oid, repo, others))
                else:
                    claims.setdefault(repo, []).append(oid)
    clash = {r: sorted(set(o)) for r, o in claims.items() if len(set(o)) > 1}
    # Every ERROR is also collected for the one-line summary printed last. See the end of
    # this function for why the LAST line has to carry it.
    errors = []
    if clash:
        rc = 1
        print()
        for repo, owners in sorted(clash.items()):
            errors.append("%s is claimed by %s" % (repo, " and ".join(owners)))
            print("  [ERROR] %s is claimed by %s" % (repo, " and ".join(owners)))
        print("          Two rows naming one repo is a conflict, not a division of labour -")
        print("          a lane reading either row concludes it owns the whole thing.")
        print("          Fix: narrow one row, or name the split explicitly in both.")
    else:
        print("  [ok] no repo is claimed by two rows")
    # Shown always: a reader checking ownership wants to see the handovers, and printing them
    # is what makes the under-detection above visible rather than silent.
    for oid, repo, others in notes:
        print("  [note] %s's row names %s while pointing at %s - read as a handover, not a claim"
              % (oid, repo, ", ".join(others)))

    # --- C. a terminal row must point somewhere that exists ---
    dead = []
    for oid, desc, status in rows:
        if not re.search(r"retired|superseded|graduated|consolidat", status, re.I):
            continue
        for t_ in sorted(set(re.findall(r"\b(o\d+)\b", desc)) - {oid}):
            if not (PROJECTS / ("ORCHESTRATOR-DECISIONS-%s.md" % t_)).exists():
                dead.append((oid, t_))
    if dead:
        rc = 1
        for oid, t_ in dead:
            errors.append("%s is terminal and points at %s, which has no OrchDoc" % (oid, t_))
            print("  [ERROR] %s is terminal and points at %s, which has no OrchDoc" % (oid, t_))
    else:
        print("  [ok] every terminal row points at a doc that exists")

    # --- B. reported, never fatal unless --strict ---
    try:
        voc = json.loads((Path(__file__).resolve().parent
                          / "facets_vocabulary.json").read_text(encoding="utf-8"))
        repos = [n for n in voc.get("nested_repos", []) if n]
    except Exception:
        repos = []
    low = text.lower()
    unowned = [r for r in repos if r.lower() not in low]
    # Every name, not the first six: the old `[:6]` printed "7 of 12" beside six names and no
    # word that one was missing.
    print("  [note] %d of %d declared product repo(s) are named in no row: %s"
          % (len(unowned), len(repos), ", ".join(sorted(unowned)) or "-"))
    print("         Not an error - most should not have one. It is the number to watch when a")
    print("         repo starts getting real work and nobody has said whose it is.")
    if unowned and getattr(args, "strict", False):
        rc = 1
        errors.append("--strict: %d declared repo(s) named in no row" % len(unowned))

    if errors:
        print("registry: FAILED - %d error%s - %s"
              % (len(errors), "" if len(errors) == 1 else "s", "; ".join(errors)))
    else:
        print("registry: ok - no repo claimed twice, every terminal row points at a doc "
              "(%d handover note(s), %d repo(s) with no row)" % (len(notes), len(unowned)))
    return rc


def cmd_whoami(args):
    """
    Print THIS session's send_message id, verified by the refusal oracle.

    Two different session identifiers live in the environment and they do not match:
      CLAUDE_CODE_SESSION_ID       the transcript/scratchpad id (a BARE uuid)
      CLAUDE_CODE_HOST_SESSION_ID  what send_message wants (prefixed 'local_')
    """
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")
    tran = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    bound = _bound_orchestrator()
    if bound:
        print("orchestrator         : %s   (from this session's NAME - static, not learned)"
              % bound)
        print()
    print("\u26d4 DO NOT PUBLISH ANYTHING BELOW. ASK THE TOOL:")
    print()
    print("      get_session(session_id='self')   ->  .sessionId IS your send_message id")
    print()
    print("   One call, authoritative, nothing to derive. If you never")
    print("   construct a candidate, the transcript-vs-messaging trap cannot fire. The")
    print("   values below are a CROSS-CHECK, not the answer.")
    print()
    print("   ⛔ AND THE TWO IDS ARE NOT HARD TO TELL APART: one carries local_ and the")
    print("   other is a bare uuid, which is a free string test. Telling them apart was")
    print("   never the problem. HAVING TWO CANDIDATES was, and self removes that.")
    print()
    print("environment says:")
    print("  send_message id : %s" % (host or "<UNSET>"))
    print("  transcript id   : %s   (NOT a messaging target)" % (tran or "<unset>"))
    print()
    if not host:
        print("[note] CLAUDE_CODE_HOST_SESSION_ID is unset - the env cross-check is")
        print("       unavailable. That does NOT block you: get_session('self') still")
        print("       answers. Do NOT guess from a path.")
        return 0
    if not host.startswith("local_"):
        print("[FAIL] no 'local_' prefix - this is a transcript id, not a messaging id.")
        return 1
    print("[OK]   prefix check passed (free, no tool call - a bare uuid is never a target).")
    print()
    print("CROSS-CHECK, once you have called it:")
    print("  self.sessionId == %s   -> environment agrees; nothing to do" % host)
    print("  anything else                                  -> TRUST 'self', and say so:")
    print("     the env var is wrong in this session, which is worth reporting.")
    print()
    return 0
