# orchdoc part "landing_queue": lines moved unchanged from orchdoc.py, run there by _include("landing_queue"); not importable alone.
READER_LANDING_REL = ".shared/state/reader-landing"
JOB_NAME_RE = re.compile(r"^(\d{20})-[0-9a-f]{6}\.json$")


def reader_landing_dir():
    """Where this workspace's landing queue lives. Local state: never committed."""
    return Path(PROJECTS) / READER_LANDING_REL


def _job_retry(fn):
    """`fn()`, retried for up to two seconds while Windows refuses a file that another process
    (the worker, a virus scanner) has open for a moment."""
    for k in range(40):
        try:
            return fn()
        except PermissionError:
            if k == 39:
                raise
            time.sleep(0.05)


def _job_bytes(path):
    """A job file's bytes, or None when there is no such file."""
    def _r():
        try:
            with open(str(path), "rb") as fh:
                return fh.read()
        except FileNotFoundError:
            return None
    return _job_retry(_r)


def _job_write(path, job):
    """Write one job file atomically (temp file beside it, then os.replace). -> its bytes."""
    path = Path(path)
    body = json.dumps(job, ensure_ascii=False, sort_keys=True).encode("utf-8")
    tmp = path.with_name(".%s.tmp-%d" % (path.name, os.getpid()))

    def _w():
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(tmp), "wb") as fh:
            fh.write(body)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
    try:
        _job_retry(_w)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    return body


def _job_unlink(path):
    """Delete a job file; one already gone is fine."""
    def _u():
        try:
            os.unlink(str(path))
        except FileNotFoundError:
            pass
    _job_retry(_u)


def _jobs_for(doc):
    """[(path, job, bytes)] for every queued job of `doc`, oldest first. A job file that cannot
    be read is left out here; the worker reports it by name."""
    d = reader_landing_dir()
    rel = os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")
    try:
        names = sorted(p.name for p in d.iterdir() if JOB_NAME_RE.match(p.name))
    except OSError:
        return []
    out = []
    for name in names:
        raw = _job_bytes(d / name)
        if raw is None:
            continue
        try:
            job = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        if isinstance(job, dict) and job.get("doc") == rel:
            out.append((d / name, job, raw))
    out.sort(key=lambda t: (int(t[1].get("seq") or 0), t[0].name))
    return out


def _inline_land_kwargs(doc, mine_text, own_nid=None):
    try:
        queued = [j for _p, j, _r in _jobs_for(doc)]
    except Exception:
        queued = []
    skip, avoid = set(), set()
    for j in queued:
        snap = j.get("snapshot") or ""
        skip.add((j.get("op") or {}).get("nid"))
        avoid |= set(n["nid"] for n in parse_notes(snap))
        avoid |= set(e["id"] for e in parse_entries(snap.split("\n"))[0])
    skip.discard(None)
    skip.discard(own_nid)
    return {"mine_text": mine_text, "rebuild": bool(queued), "skip": skip, "avoid": avoid}


def _queue_job(args, doc, message, removed, op, snapshot, pre=None):
    """With `--queue-landing` (and no `--no-land`): journal one change. -> the job path, or None.

    Called INSIDE the doc's lock and BEFORE the doc is written, so a change that reached the disk
    always has its job. The caller deletes the job again if the write or its verification
    fails, because a change it reports as failed must not land.

    `pre` is the doc's text as this save read it, before its change: see `_tip_note`.
    """
    if getattr(args, "no_land", False) or not getattr(args, "queue_landing", False):
        return None
    d = reader_landing_dir()
    d.mkdir(parents=True, exist_ok=True)
    last = 0
    for p in d.iterdir():
        m = JOB_NAME_RE.match(p.name)
        if m:
            last = max(last, int(m.group(1)))
    # Ordered by the clock, and never at or before a job still queued, so the order the worker
    # lands them in is the order they were saved even if the clock steps back.
    seq = max(time.time_ns(), last + 1)
    path = d / ("%020d-%s.json" % (seq, os.urandom(3).hex()))
    _job_write(path, {"v": 1, "id": path.stem, "seq": seq,
                      "doc": os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/"),
                      "message": message, "removed": list(removed), "op": op,
                      "snapshot": snapshot, "created": _now_iso(),
                      "caller": reader_caller_value()})
    _tip_note(doc, path.name, pre, snapshot)
    return path


def _drop_job(path, doc=None):
    """Delete a job whose change did not happen. Never raises: the caller is already failing."""
    if path is not None:
        try:
            _job_unlink(path)
        except OSError:
            pass
        if doc is not None:
            _tip_forget(doc, path.name)


READER_TIPS_REL = READER_LANDING_REL + "/tips"


def _text_blob(text):
    """The git blob id of `text` as `write_doc` writes it: sha1 of the blob header and the UTF-8
    bytes, CRLF read as LF. No git call. None for None."""
    import hashlib
    if text is None:
        return None
    data = text.replace("\r\n", "\n").encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _tip_path(doc):
    return Path(PROJECTS) / READER_TIPS_REL / ("%s.json" % Path(doc).name)


def _tip_read(doc):
    """The doc's record of the Reader's run of writes, or None."""
    raw = _job_bytes(_tip_path(doc))
    if raw is None:
        return None
    try:
        rec = json.loads(raw.decode("utf-8"))
    except ValueError:
        return None
    return rec if isinstance(rec, dict) else None


def _tip_write(doc, rec):
    """Write the record. Never raises: without it the copy is not refreshed, nothing is lost."""
    try:
        _job_write(_tip_path(doc), rec)
    except OSError as ex:
        sys.stderr.write("[orchdoc] could not record the Reader's write to %s (%s)\n"
                         % (Path(doc).name, type(ex).__name__))


def _tip_note(doc, name, pre, snapshot):
    """Inside the doc's lock, before the write: the Reader is writing `snapshot` over `pre`, as
    queued change `name`. The run goes on when the copy is still what the Reader last wrote and
    one of its changes is still queued; otherwise a new run starts at `pre`."""
    old = _tip_read(doc) or {}
    d = reader_landing_dir()
    live = [n for n in (old.get("jobs") or [])
            if isinstance(n, str) and JOB_NAME_RE.match(n) and (d / n).exists()]
    pre_blob = _text_blob(pre)
    if live and old.get("base") and old.get("tip") and old.get("tip") == pre_blob:
        base = old["base"]
    else:
        base, live = pre_blob, []
        _keep_base(pre, doc)
    _tip_write(doc, {"v": 1, "doc": os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/"),
                     "tip": _text_blob(snapshot), "base": base, "jobs": live + [name],
                     "at": _now_iso()})


def _tip_forget(doc, name):
    """A queued change that did not happen ends the run: the copy is no longer `tip` plus it."""
    rec = _tip_read(doc)
    if rec and name in (rec.get("jobs") or []):
        rec["tip"] = None
        rec["jobs"] = [n for n in rec["jobs"] if n != name]
        _tip_write(doc, rec)


def _version_blobs(rel, commit, depth=200):
    """Blob ids `rel` has had at or before `commit`, as far back as `depth` commits that changed
    it. One git call that reads no file contents: the raw diff lines name the blob before and
    after each change, merges included."""
    rc, log, _ = git(["log", "--format=%H", "-n", str(depth), "--raw", "-m", "--no-abbrev",
                      "--no-renames", commit, "--", rel])
    out = set()
    if rc != 0:
        return out
    for line in log.splitlines():
        if line.startswith(":"):
            for b in line.split()[2:4]:
                if re.match(r"^[0-9a-f]{40}$", b) and b.strip("0"):
                    out.add(b)
    return out


QUEUED_DETAIL = ("queued: the Reader's landing worker puts it on %s in the background, and the "
                 "page shows when it is there")


READER_SENT_REL = READER_LANDING_REL + "/sent"
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
SENT_KEEP_SECONDS = 14 * 86400


def reader_sent_dir():
    """Where the `--client-id` records live. Local state, like the landing queue."""
    return Path(PROJECTS) / READER_SENT_REL


READER_FAILED_REL = READER_LANDING_REL + "/failed"


def reader_failed_dir():
    return Path(PROJECTS) / READER_FAILED_REL


def _sent_path(args, doc, what):
    """-> the record path for this save (`<client id>.<content hash>.json`), or None without a
    usable `--client-id`."""
    import hashlib
    cid = getattr(args, "client_id", None)
    if not cid or not CLIENT_ID_RE.match(cid):
        return None
    key = dict(what, doc=os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/"))
    h = hashlib.sha256(json.dumps(key, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return reader_sent_dir() / ("%s.%s.json" % (cid, h))


def _sent_check(args, doc, what):
    """-> (record or None, refusal or None) for this call's `--client-id`. Call it inside the
    doc's lock, so a repeat waits for the first save to finish writing."""
    cid = getattr(args, "client_id", None)
    if not cid:
        return None, None
    if not CLIENT_ID_RE.match(cid):
        return None, "--client-id is 8 to 64 letters, digits, - or _"
    raw = _job_bytes(_sent_path(args, doc, what))
    if raw is None:
        return None, None
    try:
        rec = json.loads(raw.decode("utf-8"))
    except ValueError:
        rec = None
    # A record that cannot be read still says this save reached the disk.
    return (rec if isinstance(rec, dict) else {}), None


def _sent_record(args, doc, what, reply):
    """Record this call's `--client-id`, inside the doc's lock and right after the doc is
    written. -> the record's path, or None. A record that cannot be written is reported, never
    raised: the change is on disk already, and without the record only a resend could repeat it."""
    path = _sent_path(args, doc, what)
    if path is None:
        return None
    cid, d = args.client_id, path.parent
    try:
        _job_write(path, {"v": 1, "cid": cid, "at": _now_iso(), "reply": reply,
                          "doc": os.path.relpath(str(doc), str(PROJECTS)).replace("\\", "/")})
    except OSError as ex:
        sys.stderr.write("[orchdoc] could not record client id %s (%s); a resend of this save "
                         "would write it again\n" % (cid, type(ex).__name__))
        return None
    cutoff = time.time() - SENT_KEEP_SECONDS
    try:
        for p in d.iterdir():
            if p.suffix == ".json" and p.name != path.name and p.stat().st_mtime < cutoff:
                _job_unlink(p)
    except OSError:
        pass
    return path


def _sent_update(path, reply):
    """Put the full answer into a record `_sent_record` wrote. Never raises."""
    if path is None:
        return
    try:
        raw = _job_bytes(path)
        rec = json.loads(raw.decode("utf-8")) if raw else None
        if isinstance(rec, dict):
            rec["reply"] = dict((k, v) for k, v in reply.items() if k != "notes")
            _job_write(path, rec)
    except (OSError, ValueError):
        pass


def _sent_drop(path):
    """Delete the record of a save that did not take, so sending it again writes it."""
    if path is not None:
        try:
            _job_unlink(path)
        except OSError:
            pass


def _ref_text(rel):
    """`rel` as the canonical ref has it, or None when the ref cannot be read. One local
    `git show`, no network."""
    try:
        p = subprocess.run(["git", "-C", str(PROJECTS), "show", "%s:%s" % (CANONICAL_REF, rel)],
                           capture_output=True, timeout=60, creationflags=flags())
        if p.returncode == 0:
            return p.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    except Exception:
        pass
    return None


def _ref_next_id(rel, prefix):
    """The next free `prefix` id (W, N) in `rel` as the canonical ref has it, or None when the
    ref cannot be read."""
    text = _ref_text(rel)
    if text is None:
        return None
    return next_id(parse_entries(text.split("\n"))[0], prefix, text)


def _sent_reply(args, rec):
    """Answer a repeat of a save that is already on disk. Writes nothing."""
    reply = dict(rec.get("reply") or {})
    reply.update(ok=True, duplicate=True)
    if args.json:
        print(json.dumps(reply))
    else:
        print("[ALREADY SAVED] client id %s was saved before (%s %s in %s); nothing was written"
              % (args.client_id, reply.get("action") or "?", reply.get("nid") or
                 reply.get("id") or "?", reply.get("doc") or rec.get("doc") or "?"))
    return 0


def _undo_failed_write(doc, raw, post):
    """Call it inside the lock the write was made in. -> the words to add to the refusal.

    Only when the file still holds exactly `post`: a file that changed since is someone else's
    work, so it is left alone and the refusal says so. `raw` is the file's bytes decoded, and
    `write_doc` writes it with no newline translation, so the bytes come back as they were."""
    try:
        write_for_reader(doc, raw, expect=post)
    except (DocPathError, OSError) as ex:
        return (". It could NOT be taken back out of the file (%s), so look at %s before "
                "sending it again" % (ex, doc.name))
    return ". Nothing was left in the file: it is back as it was before the write"
