# orchdoc part "delivery": lines moved unchanged from orchdoc.py, run there by _include("delivery"); not importable alone.


def _added_forms(raw):
    """The forms an added line can take in gate 1's comparison: as written, and as gate 1
    reduces it (`_authored_form`). `lost` holds the reduced form, so matching the raw text
    alone never recognised a heading, a field line or a note."""
    out = {raw.strip()}
    try:
        f = _authored_form(raw)
    except Exception:
        f = None
    if f:
        out.add(f.strip())
    out.discard("")
    return out


ORCH_SUBJECT_RE = re.compile(r"^(o\d+(?:L\d+)?)(?![A-Za-z0-9])", re.IGNORECASE)


def _commit_origin(subject, landers, me):
    """"own", "other" or "unknown" - whose landing a commit is, as far as it says.
    """
    me_l = (me or "").lower()
    if landers:
        if me_l and all(l.strip().lower() == me_l for l in landers):
            return "own"
        return "other"
    if READER_NOTE_SUBJECT_RE.match(subject or ""):
        return "other"
    m = ORCH_SUBJECT_RE.match((subject or "").strip())
    if m:
        return "own" if (me_l and m.group(1).lower() == me_l) else "other"
    return "unknown"


def _added_after_base(rel, ref, base, me):
    """
    -> a set of lines (see `_added_forms`), or None when that cannot be answered.
    """
    if not base:
        return None
    rc, out, _ = git(["log", "-p", "--unified=0", "--diff-algorithm=histogram",
                      "--format=ORCHDOC-COMMIT%%x09%%H%%x09%%(trailers:key=%s,valueonly,"
                      "separator=%%x2C)%%x09%%s" % LANDER_TRAILER,
                      "%s..%s" % (base, ref), "--", rel])
    if rc != 0:
        return None
    added, count, in_hunk = set(), False, False
    for ln in out.split("\n"):
        if ln.startswith("ORCHDOC-COMMIT\t"):
            parts = ln.split("\t", 3)
            landers = [x for x in (parts[2] if len(parts) > 2 else "").split(",") if x.strip()]
            subj = parts[3] if len(parts) > 3 else ""
            count = _commit_origin(subj, landers, me) == "other"
            in_hunk = False
            continue
        if ln.startswith("diff --git "):
            in_hunk = False
            continue
        if ln.startswith("@@"):
            in_hunk = True
            continue
        if in_hunk and count and ln.startswith("+"):
            added |= _added_forms(ln[1:])
    return added


def _own_lines_not_in_copy(rel, ref, base, me, mine):
    """B3: lines added in base..ref by this orchestrator's OWN commits that this copy never had.

    -> a set of lines (see `_added_forms`), or None when the log cannot be read.
    """
    if not base:
        return None
    mine = [m.strip() for m in mine if m and m.strip()]
    mine_set, joined = set(mine), "\n".join(mine)
    rc_b, base_txt, _ = git(["show", "%s:%s" % (base, rel)])
    base_forms = set()
    if rc_b == 0:
        for ln in base_txt.split("\n"):
            base_forms |= _added_forms(ln)
    rc, out, _ = git(["log", "-p", "--unified=0", "--diff-algorithm=histogram",
                      "--format=ORCHDOC-COMMIT%%x09%%H%%x09%%(trailers:key=%s,valueonly,"
                      "separator=%%x2C)%%x09%%s" % LANDER_TRAILER,
                      "%s..%s" % (base, ref), "--", rel])
    if rc != 0:
        return None
    per_commit, cur, in_hunk = [], None, False
    for ln in out.split("\n"):
        if ln.startswith("ORCHDOC-COMMIT\t"):
            parts = ln.split("\t", 3)
            landers = [x for x in (parts[2] if len(parts) > 2 else "").split(",") if x.strip()]
            subj = parts[3] if len(parts) > 3 else ""
            cur = set() if _commit_origin(subj, landers, me) == "own" else None
            if cur is not None:
                per_commit.append(cur)
            in_hunk = False
            continue
        if ln.startswith("diff --git "):
            in_hunk = False
            continue
        if ln.startswith("@@"):
            in_hunk = True
            continue
        if in_hunk and cur is not None and ln.startswith("+"):
            cur |= _added_forms(ln[1:]) - base_forms
    absent = set()
    for forms in per_commit:
        if not any(f in mine_set or (len(f) >= 20 and f in joined) for f in forms):
            absent |= forms
    return absent


def _split_by_seen(doc, rel, ref, lost, base=None, mine=None):
    """(seen, unseen) - lines the author had when they wrote this copy, and lines they did not.

    Who "me" is: `running_orchestrator()`, else the orchestrator the doc's filename names.

    Fails CLOSED: if the mtime, the log or the base cannot be read, everything counts as unseen
    and the gate behaves exactly as it did before. A discriminator that cannot answer must not
    become permission.
    """
    me = running_orchestrator() or doc_owner_id(doc)
    try:
        mtime = _dt.datetime.fromtimestamp(doc.stat().st_mtime).astimezone()
    except OSError:
        return [], list(lost)
    since = mtime.isoformat()
    rc, blob, _ = git(["log", "--format=%H", "--since=%s" % since, ref, "--", rel])
    if rc != 0:
        return [], list(lost)
    shas = [s for s in blob.split() if s]
    added = set()
    for sha in shas[:40]:
        # `histogram`: under the default algorithm a reorder lists every moved line as added.
        rc2, diff, _ = git(["show", "--format=", "--unified=0", "--diff-algorithm=histogram",
                            sha, "--", rel])
        if rc2 != 0:
            continue
        in_hunk = False
        for ln in diff.split("\n"):
            if ln.startswith("diff --git "):
                in_hunk = False
            elif ln.startswith("@@"):
                in_hunk = True
            elif in_hunk and ln.startswith("+"):
                added |= _added_forms(ln[1:])
    after_base = _added_after_base(rel, ref, base, me)
    if after_base is None:
        return [], list(lost)
    added |= after_base
    # B3: this orchestrator's own commits that this copy never had (see the helper). Only when
    # the caller passed the copy's authored lines; None means the log failed: fail closed.
    if mine is not None:
        own_absent = _own_lines_not_in_copy(rel, ref, base, me, mine)
        if own_absent is None:
            return [], list(lost)
        added |= own_absent
    seen, unseen = [], []
    for l in lost:
        (unseen if l.strip() in added else seen).append(l)

    me = running_orchestrator()
    if seen and me:
        keep = []
        for l in seen:
            m = re.search(r"\*\*Attested-by:\*\*\s*(o\d+)\b", l)
            if m and m.group(1).lower() != me.lower():
                unseen.append(l)
            else:
                keep.append(l)
        seen = keep
    return seen, unseen


def _advance_plain_checkout(base):
    """Never overwrites anything: a landed file is
    staged only when the copy on disk is byte-identical to the landed one, and git refuses the merge
    if any other changed file is dirty. Returns one line for the report."""
    if (Path(base) / ".shared" / "scripts").is_dir():
        return "left where it was (this workspace keeps its own tools)"
    branch = CANONICAL_REF.split("/", 1)[-1]
    rc, cur, _ = git(["symbolic-ref", "--short", "HEAD"], cwd=base)
    if rc != 0 or cur.strip() != branch:
        return "left where it was (not on %s)" % branch
    _, names, _ = git(["diff", "--name-only", "HEAD", CANONICAL_REF], cwd=base)
    same = []
    for n in names.splitlines():
        p = Path(base) / n
        _, disk, _ = git(["hash-object", "--path", n, str(p)], cwd=base) if p.is_file() else (1, "", "")
        _, tip, _ = git(["rev-parse", "%s:%s" % (CANONICAL_REF, n)], cwd=base)
        if disk.strip() and disk.strip() == tip.strip():
            same.append(n)
    if same:
        git(["add", "--"] + same, cwd=base)
    rc, _, err = git(["merge", "--ff-only", "--quiet", CANONICAL_REF], cwd=base)
    if rc == 0:
        return "moved to %s" % CANONICAL_REF
    if same:
        git(["reset", "-q", "--"] + same, cwd=base)
    return "left where it was (%s)" % ((err or "git refused").splitlines()[0][:90])


def _write_landed(path, data):
    """Write landed bytes into the shared checkout. Returns the attempt that succeeded.
    """
    try:
        _deliver = _deliver_module()
        writer = _deliver.write_bytes_durably if _deliver else None
    except Exception:
        writer = None
    if writer is None:
        Path(path).write_bytes(data)
        return 1
    return writer(path, data)


DELIVER_TIMEOUT = 30
DELIVER_OUT_MAX_AGE = 3600
DELIVER_SCRIPT = None


def _real_deliver_path():
    """None if neither exists, or if the one found predates `--summary` and would run the 69s
    survey."""
    for cand in (Path(__file__).resolve().parent / "deliver.py",
                 Path(PROJECTS) / ".shared" / "scripts" / "deliver.py"):
        try:
            if cand.exists():
                return cand if "--summary" in cand.read_text(encoding="utf-8",
                                                               errors="replace") else None
        except OSError:
            continue
    return None


def _deliver_module():
    """Never an older copy: loading one of those in-process would run its import-time stdout swap
    inside this process."""
    import importlib.util
    path = _real_deliver_path()
    if path is None:
        return None
    spec = importlib.util.spec_from_file_location("orchdoc_deliver", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sweep_deliver_outputs(now=None):
    """
    `_deliver_landed_files` removes its file when the run ends inside DELIVER_TIMEOUT; a run
    still going is left running with the file open, so the file stays. This removes those
    older than DELIVER_OUT_MAX_AGE. On Windows a file still open in a running delivery cannot
    be removed; that error is ignored and the next landing tries again. Never raises.
    """
    now = time.time() if now is None else now
    try:
        for p in Path(tempfile.gettempdir()).glob("orchdoc-deliver-*.out"):
            try:
                if now - p.stat().st_mtime > DELIVER_OUT_MAX_AGE:
                    p.unlink()
            except OSError:
                pass
    except OSError:
        pass


def _checkout_human_reads():
    """The main worktree of the repo PROJECTS is in - the checkout every session reads."""
    rc, out, _ = git(["worktree", "list", "--porcelain"], cwd=PROJECTS)
    if rc == 0:
        for line in out.split("\n"):
            if line.startswith("worktree "):
                return Path(line[len("worktree "):].strip())
    return _main_worktree() or Path(PROJECTS)


def _deliver_landed_files():
    """After a landing, bring EVERY landed file into the shared checkout, not only this doc.
    """
    try:
        _sweep_deliver_outputs()
        base = _checkout_human_reads()
        script = Path(DELIVER_SCRIPT) if DELIVER_SCRIPT else _real_deliver_path()
        if script is None or not script.exists():
            print("  deliver: skipped - no current delivery script beside orchdoc.py or in %s"
                  % (Path(PROJECTS) / ".shared" / "scripts"))
            print("  local branch: %s" % _advance_plain_checkout(base))
            return
        out_fh = tempfile.NamedTemporaryFile(mode="w+b", prefix="orchdoc-deliver-",
                                             suffix=".out", delete=False)
        out_path = out_fh.name
        kw = {"stdin": subprocess.DEVNULL, "stdout": out_fh, "stderr": subprocess.STDOUT}
        if os.name == "nt":
            try:
                from no_window import SERVER_FLAGS as _f
            except ImportError:
                _f = 0x08000000 | 0x00000200
            kw["creationflags"] = _f
        else:
            kw["start_new_session"] = True
        try:
            proc = subprocess.Popen(
                [sys.executable, str(script), "--apply", "--summary", "--no-fetch",
                 "--repo", str(base), "--caller", "orchdoc.py"], **kw)
        finally:
            out_fh.close()
        try:
            proc.wait(timeout=DELIVER_TIMEOUT)
        except subprocess.TimeoutExpired:
            print("  deliver: still running after %ds (process id %d). It was left running and "
                  "not stopped; its result will be in ~/.claude/state/deliver.log. The landing "
                  "stands." % (DELIVER_TIMEOUT, proc.pid))
            return
        try:
            out = Path(out_path).read_text(encoding="utf-8", errors="replace")
        finally:
            try:
                os.remove(out_path)
            except OSError:
                pass
        err = ""
        lines = [l.strip() for l in (out or "").splitlines()]
        said = [l for l in lines if l.startswith("deliver:")]
        # An ALERT (the shared checkout's `main` holds commits origin does not) is printed in
        # full, above the summary line - it names commits a person has to deal with.
        alert, inside = [], False
        for raw in (out or "").splitlines():
            if raw.startswith("deliver: ALERT"):
                inside = True
            elif inside and not raw.startswith((" ", "\t")):
                inside = False
            if inside:
                alert.append(raw.rstrip())
        for a in alert:
            print("  %s" % a[:300])
        said = [l for l in said if not l.startswith("deliver: ALERT")]
        if said:
            print("  %s" % said[-1][:300])
            return
        crashed = [l for l in lines if l.startswith("deliver error:")]
        if crashed:
            print("  deliver: skipped - %s" % crashed[-1][len("deliver "):][:200])
            return
        tail = [l.strip() for l in ((err or "") + "\n" + (out or "")).splitlines() if l.strip()]
        print("  deliver: skipped - it exited %s without a summary: %s"
              % (proc.returncode, (tail[-1] if tail else "no output")[:200]))
    except Exception as e:
        print("  deliver: skipped - %s: %s" % (type(e).__name__, str(e)[:200]))


def _report_delivery(doc):
    """Does the copy the human actually opens match what just landed? Say so either way.
    """
    base = _main_worktree() or pathlib.Path(PROJECTS)
    reader = base / doc.name
    if not reader.exists():
        print("  ⚠️ NOT ON THE HUMAN'S DISK: %s is missing from %s" % (doc.name, base))
        return
    # Every `hash-object` of the reader's copy in this function passes `--path doc.name`: the
    # blobs it is compared with were stored with the attributes of that repo path, and without
    # `--path` git looks attributes up by the absolute path, which matches no slashed pattern.
    rc_a, disk, _e = git(["hash-object", "--path", doc.name, str(reader)])
    rc_b, landed, _e2 = git(["rev-parse", "%s:%s" % (CANONICAL_REF, doc.name)])
    if rc_a != 0 or rc_b != 0:
        print("  ⚠️ could not compare the reader's copy - check by hand: %s" % reader)
        return
    if disk.strip() == landed.strip():
        print("  DELIVERED. The copy the human reads at %s is byte-identical." % reader)
        return

    if doc.resolve() != reader.resolve():
        _stale_not_unique = False
        _rc_h2, _disk_sha, _ = git(["hash-object", "--path", doc.name, str(reader)])
        _disk_sha = _disk_sha.strip()
        if _disk_sha:
            _rc_l, _hist, _ = git(["rev-list", "--max-count=500", CANONICAL_REF, "--",
                                   doc.name], cwd=base)
            for _sha in (_hist.split() if _rc_l == 0 else []):
                _rc_b2, _blob_sha, _ = git(["rev-parse", "%s:%s" % (_sha, doc.name)], cwd=base)
                if _rc_b2 == 0 and _blob_sha.strip() == _disk_sha:
                    _stale_not_unique = True
                    break

        _uncommitted = False
        _unanswerable = ""
        try:
            _rc_d, _diff, _err_d = git(["diff", "--quiet", "%s" % CANONICAL_REF, "--",
                                        doc.name], cwd=base)
            if _rc_d in (0, 1):
                _uncommitted = (_rc_d == 1 and not _stale_not_unique)
            else:
                _uncommitted = True
                _unanswerable = _err_d or ("git exited %d" % _rc_d)
        except Exception as _ex_d:
            _uncommitted = True        # cannot tell -> treat as at risk, never as safe
            _unanswerable = str(_ex_d)[:120]
        if _uncommitted and _unanswerable:
            # A malformed question and a genuine difference call for opposite responses: one
            # is fixed by reconciling a file, the other by fixing this tool. Merging them is
            # how the first masqueraded as the second for a fleet-wide run of landings.
            print("  \u26a0\ufe0f NOT DELIVERED - the check could not be answered, so it")
            print("     refused rather than guessing: %s" % _unanswerable)
            print("     This is a defect in the CHECK, not a dirty copy. Compare by hand:")
            print("       git -C %s diff %s -- %s" % (base, CANONICAL_REF, doc.name))
            return
        if _uncommitted:
            try:
                _dm = _deliver_module()
                _acks_only = bool(_dm is not None and hasattr(_dm, "_ack_only_match")
                                  and _dm._ack_only_match(base, doc.name, ref=CANONICAL_REF))
            except Exception:
                _acks_only = False
            if _acks_only:
                print("  %s in %s differs from a landed version only in note acks, so deliver.py"
                      % (doc.name, base))
                print("     writes the landed copy over it; its run log names the acks it replaced.")
                return
            print("  \u26d4 NOT DELIVERED, ON PURPOSE. %s in %s differs from the canonical ref"
                  % (doc.name, base))
            print("     and may hold work that is on NO ref - which gate 1 cannot see, because")
            print("     gate 1 only compares against the ref. Overwriting it could destroy an")
            print("     entry that exists nowhere else.")
            print("     ASK WHY THAT COPY IS DIRTY. The one confirmed case was a LANE writing")
            print("     into the shared checkout - which it cannot land from. Stopping the")
            print("     overwrite is not the fix; a lane writing there is.")
            print("     Reconcile by hand, or land that copy first:")
            print("       git -C %s diff %s -- %s" % (base, CANONICAL_REF, doc.name))
            return
        _p = subprocess.run(["git", "-C", str(PROJECTS), "cat-file", "-p",
                             "%s:%s" % (CANONICAL_REF, doc.name)],
                            capture_output=True, timeout=60, creationflags=flags())
        if _p.returncode == 0:
            try:
                _tries = _write_landed(reader, _p.stdout)
                _rc_v, _now, _ = git(["hash-object", "--path", doc.name, str(reader)])
                if _rc_v == 0 and _now.strip() == landed.strip():
                    print("  DELIVERED. Wrote the landed copy to %s%s"
                          % (reader, "" if _tries == 1 else " (on try %d)" % _tries))
                else:
                    print("  \u26a0\ufe0f WROTE %s but it does not hash to what landed."
                          % reader)
                    print("     Do not trust that copy - compare it by hand.")
                return
            except OSError as e:
                print("  \u26a0\ufe0f could not write the reader's copy: %s" % e)
    print("  ⛔ NOT DELIVERED. %s on the human's disk DIFFERS from what just landed." % doc.name)
    print("     The human is reading something else. Point them at the landed version, or")
    print("     reconcile their copy - do NOT assume 'it is on main' reached them.")


def untracked_orchdocs():
    """OrchDocs that exist on disk and are on NO ref. Invisible to every freshness check.
    """
    root = pathlib.Path(PROJECTS)
    out = []
    for p in sorted(root.glob("ORCHESTRATOR-DECISIONS-*.md")):
        rc, _o, _e = git(["rev-parse", "--verify", "%s:%s" % (CANONICAL_REF, p.name)])
        if rc != 0:
            out.append(p.name)
    return out
