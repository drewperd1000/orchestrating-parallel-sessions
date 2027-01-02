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


def _put_back_by_copy(rel, ref, extra, base=None, edited_ns=None):
    """Which of `extra` (authored lines of the copy that the ref lacks) the ref LOST after this
    copy was taken: landing them would undo somebody's removal. -> a list, or None when git
    could not answer.
    """
    left = [l for l in extra if l.strip()]
    if not left:
        return []
    old = set()
    if base:
        rc, txt, _ = git(["show", "%s:%s" % (base, rel)])
        for l in (txt.split("\n") if rc == 0 else ()):      # not there at the base: nothing old
            old |= _added_forms(l)
    if edited_ns is not None:
        since = _dt.datetime.fromtimestamp(edited_ns / 1e9).astimezone().isoformat()
        rc, out, _ = git(["log", "-p", "--format=", "--unified=0", "--diff-algorithm=histogram",
                          "--since=%s" % since, ref, "--", rel])
        if rc != 0:
            return None
        in_hunk = False
        for l in out.split("\n"):
            if l.startswith("diff --git "):
                in_hunk = False
            elif l.startswith("@@"):
                in_hunk = True
            elif in_hunk and l.startswith("-"):
                old |= _added_forms(l[1:])
    return [l for l in left if l.strip() in old]


def _split_by_seen(doc, rel, ref, lost, base=None, mine=None, edited_ns=None):
    """(seen, unseen) - lines the author had when they wrote this copy, and lines they did not.

    Who "me" is: `running_orchestrator()`, else the orchestrator the doc's filename names.

    Fails CLOSED: if the mtime, the log or the base cannot be read, everything counts as unseen
    and the gate behaves exactly as it did before. A discriminator that cannot answer must not
    become permission.
    """
    me = running_orchestrator() or doc_owner_id(doc)
    try:
        mtime = _dt.datetime.fromtimestamp(
            (edited_ns_of(doc) if edited_ns is None else edited_ns) / 1e9).astimezone()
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


EDITED_DIR = "orchdoc-edited"
EDITED_KEPT = 8


def _edited_path(doc):
    """The record file for the copy at `doc`, in that checkout's own git directory (each worktree
    has one), so it never shows as an untracked file. None outside a git checkout."""
    doc = Path(doc)
    rc, out, _ = git(["rev-parse", "--git-path", "%s/%s.json" % (EDITED_DIR, doc.name)],
                     cwd=doc.parent)
    if rc != 0 or not out.strip():
        return None
    p = Path(out.strip())
    return p if p.is_absolute() else doc.parent / p


def _edited_rows(path):
    """[[blob id, ns], ...] from a record file, newest first; [] when there is none to read."""
    try:
        rows = json.loads((_job_bytes(path) or b"[]").decode("utf-8"))
        return [r for r in rows if isinstance(r, list) and len(r) == 2
                and isinstance(r[0], str) and isinstance(r[1], int)]
    except (OSError, ValueError, TypeError):
        return []


def edited_ns_of(doc):
    """When the author last wrote the copy at `doc`, in ns: the recorded time when the file holds
    exactly the text it was recorded for, else the file's modified time. Raises OSError when the
    file cannot be read."""
    doc = Path(doc)
    now = doc.stat().st_mtime_ns
    path = _edited_path(doc)
    rows = _edited_rows(path) if path is not None else []
    if rows:
        try:
            blob = _text_blob(doc.read_bytes().decode("utf-8"))
        except UnicodeDecodeError:
            return now
        for b, ns in rows:
            if b == blob:
                return min(ns, now)
    return now


def _keep_edited(doc, text, ns):
    """Record that a copy holding exactly `text` was last written by its author at `ns`. Never
    raises: without the record the file's own time answers, as before."""
    try:
        path = _edited_path(doc)
        if path is None:
            return
        blob = _text_blob(text)
        rows = [r for r in _edited_rows(path) if r[0] != blob]
        _job_write(path, [[blob, ns]] + rows[:EDITED_KEPT - 1])
    except Exception:
        pass


def write_for_reader(doc, text, expect=None):
    """`write_doc` for a write that is not the author reading and editing the doc: a Reader save,
    an ack, a renumbering. Call it under the doc's lock.

    The record goes first. It names the text about to be written, so a process killed between
    the two leaves a record of a text that is not on disk, which changes nothing."""
    try:
        _keep_edited(doc, text, edited_ns_of(doc))
    except OSError:
        pass
    # removes=True: each of these callers takes out its own note or row, or puts back a text it
    # kept, and checks by re-reading.
    write_doc(doc, text, expect=expect, removes=True)


class _EditTime:
    """
    `_split_by_seen` reads the modified time as the time the author last wrote the copy. `commit`
    refreshes the meta block, archives and merges notes before gate 1 runs, and each write set
    that time to now: gate 1 then read a line another session had landed since the real last edit
    as one the author had seen, and removed it. `ns` is the author's time when `commit` started
    (`edited_ns_of`). `keep` records it for the text such a write left, so that a refused `commit`
    does not make the next one pass.
    """

    def __init__(self, doc):
        self.doc = doc
        self.ns = edited_ns_of(doc)
        self.last = doc.stat().st_mtime_ns

    def keep(self):
        try:
            now = self.doc.stat().st_mtime_ns
            if now != self.last:
                self.last = now
                _keep_edited(self.doc, self.doc.read_text(encoding="utf-8"), self.ns)
        except (OSError, UnicodeDecodeError):
            pass            # held open: `ns` still tells this run; only a re-run loses it


def _authored_forms(text):
    """The authored lines of `text` in the form gate 1 compares, generated regions left out.
    Raises ValueError when a region's markers are broken."""
    rows = text.splitlines()
    spans, why = derived_spans(rows)
    if why:
        raise ValueError(why)
    forms = (_authored_form(l) for i, l in enumerate(rows)
             if l.strip() and not any(lo <= i <= hi for lo, hi in spans))
    return [f for f in forms if f]


def entries_missing_from(canon_txt, mine_txt, doc):
    """Nothing in this tool removes an entry's heading, so a missing one means an old copy or a
    deletion made by hand."""
    have = {e["id"] for e in parse_entries(mine_txt.splitlines())[0]} | set(_cold_blocks_cached(doc))
    return list(dict.fromkeys(e["id"] for e in parse_entries(canon_txt.splitlines())[0]
                              if e["id"] not in have))


def stale_copy_reason(doc):
    """
    The copy is stale when it lacks an entry that is on the canonical ref, or a line gate 1 would
    refuse to remove. A missing note is not counted: `commit` merges notes in (B1). Reads the ref
    as last fetched. None when git has no such file or cannot say, so an offline run, a new doc
    and a folder outside git all go on.
    """
    doc = Path(doc)
    try:
        rc, canon, _ = git(["show", "%s:./%s" % (CANONICAL_REF, doc.name)], cwd=doc.parent)
        if rc != 0:
            return None
        mine_txt = doc.read_text(encoding="utf-8", errors="replace")
        if mine_txt.rstrip() == canon.rstrip():
            return None
        ids = entries_missing_from(canon, mine_txt, doc)
        if ids:
            return "it lacks %d entr%s that %s on %s: %s%s" % (
                len(ids), "y" if len(ids) == 1 else "ies", "is" if len(ids) == 1 else "are",
                CANONICAL_REF, ", ".join(ids[:8]), " and more" if len(ids) > 8 else "")
        if Path(doc).resolve().parent != Path(PROJECTS).resolve():
            return None         # gate 1's test runs git in the workspace
        merged = merge_canonical_notes(canon, mine_txt, moved_txt=cold_text(doc))[0] or mine_txt
        mine = _authored_forms(merged)
        have, joined = set(mine), "\n".join(mine)
        lost = [l for l in _authored_forms(canon) if l not in have and l.strip() not in joined
                and not NOTE_LINE_RE.match(l)]
        if not lost:
            return None
        _, base, _ = git(["merge-base", CANONICAL_REF, "HEAD"])
        unseen = _split_by_seen(doc, doc.name, CANONICAL_REF, lost, base=base, mine=mine)[1]
    except Exception:
        return None
    if not unseen:
        return None
    return "it lacks %d line%s that reached %s after this copy was taken. First: %s" % (
        len(unseen), "" if len(unseen) == 1 else "s", CANONICAL_REF, unseen[0].strip()[:120])


def refuse_if_stale_copy(doc, verb, allowed):
    """True when the caller must stop: the doc on disk is older than main. Prints why, and what
    to run instead."""
    why = None if allowed else stale_copy_reason(doc)
    if not why:
        return False
    print("[REFUSE] %s WRITES, and %s on disk is an old copy: %s" % (verb, doc.name, why),
          file=sys.stderr)
    print("         Nothing was written. Work in a worktree at the ref:\n"
          "           git -C %s worktree add --detach /tmp/od %s\n"
          "           cd /tmp/od   # then run the same `%s` there\n"
          "         Did you remove those on purpose, or must it be this copy? Add --allow-stale."
          % (doc.parent, CANONICAL_REF, verb), file=sys.stderr)
    return True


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


def _write_landed(path, data, judged=None):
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
    if judged is not None and hasattr(_deliver, "ChangedMeanwhile"):
        return writer(path, data, judged=judged)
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


def _copy_differs(base, name, ref):
    """(exit code, git's error) of `git diff --quiet ref -- name` in `base`, run on a copy of the
    index. 0 the same, 1 different, anything else git could not say."""
    rc, index, _ = git(["rev-parse", "--git-path", "index"], cwd=base)
    with tempfile.TemporaryDirectory(prefix="orchdoc-index-") as tmp:
        env = None
        try:
            if rc == 0:
                copy = os.path.join(tmp, "index")
                shutil.copy2(os.path.join(str(base), index), copy)
                env = dict(os.environ, GIT_INDEX_FILE=copy)
        except OSError:
            pass                    # no index to copy: compare against the real one
        p = subprocess.run(["git", "-C", str(base), "diff", "--quiet", ref, "--", name], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, creationflags=flags())
    return p.returncode, p.stderr.strip()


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
    try:
        _waits = getattr(_deliver_module(), "queued_reader_job", None)
    except Exception:
        _waits = None
    if _waits and _waits(str(base), doc.name) is not False:
        print("  NOT DELIVERED YET: a change the human made to %s in %s is still waiting to land, and"
              % (doc.name, base))
        print("     that copy is refreshed when it has landed.")
        return

    if doc.resolve() != reader.resolve():
        _dm, _stat = None, None
        try:
            _judged = reader.read_bytes()
        except OSError:
            _judged = None
        try:
            _dm = _deliver_module()
            _past = _dm._is_a_past_version_fast(base, doc.name, ref=CANONICAL_REF) if _dm else False
        except Exception:
            _dm, _past = None, False
        if _past and _past is not True:
            print("  %s in %s differs from a landed version only in %s, so deliver.py"
                  % (doc.name, base,
                     "note acks" if _past == "acks" else "text that has landed already"))
            print("     writes the landed copy over it; its run log names what it replaced.")
            return
        _stale_not_unique = bool(_past)
        _rc_h2, _disk_sha, _ = git(["hash-object", "--path", doc.name, str(reader)])
        _disk_sha = _disk_sha.strip()
        if _disk_sha and not _stale_not_unique and _dm is None:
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
            _rc_d, _err_d = _copy_differs(base, doc.name, CANONICAL_REF)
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
            _held = _lock(reader)
            try:
                _held.__enter__()
            except SystemExit:
                print("  \u26a0\ufe0f NOT DELIVERED. %s is locked by another orchdoc command, so"
                      % reader)
                print("     nothing was written over it. The next delivery checks it again.")
                return
            try:
                _key = getattr(_dm, "_stat_key", None)
                _stat = _key(reader) if _key else None
                if reader.read_bytes() != _judged:
                    print("  \u26a0\ufe0f NOT DELIVERED. %s changed while it was being checked, so"
                          % reader)
                    print("     nothing was written over it. The next delivery checks it again.")
                    return
                _tries = _write_landed(reader, _p.stdout, _stat)
                _rc_v, _now, _ = git(["hash-object", "--path", doc.name, str(reader)])
                if _rc_v == 0 and _now.strip() == landed.strip():
                    print("  DELIVERED. Wrote the landed copy to %s%s"
                          % (reader, "" if _tries == 1 else " (on try %d)" % _tries))
                    _rc_o, _head, _ = git(["rev-parse", "HEAD:" + doc.name], cwd=base)
                    if (_rc_o == 0 and _disk_sha and _head.strip() != _disk_sha
                            and git(["cat-file", "-e", _disk_sha], cwd=base)[0] == 0):
                        print("     It held an old copy that was not HEAD's; `git show %s` prints"
                              " it." % _disk_sha)
                else:
                    print("  \u26a0\ufe0f WROTE %s but it does not hash to what landed."
                          % reader)
                    print("     Do not trust that copy - compare it by hand.")
                return
            except OSError as e:
                print("  \u26a0\ufe0f could not write the reader's copy: %s" % e)
            except getattr(_dm, "ChangedMeanwhile", ()):
                print("  \u26a0\ufe0f NOT DELIVERED. %s changed while it was being written, so it"
                      " was left." % reader)
                return
            finally:
                _held.__exit__(None, None, None)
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
