#!/usr/bin/env python3
"""
<!-- subject: orchestration -->

ORDER. Jobs of one doc land oldest first, one after another; a job is never landed while an
older job of its doc is waiting for its retry pause, so the commits reach main in the order the
saves were made.

Nothing here writes a doc or a commit itself. `orchdoc.py` stays the only writer, with its lock
and every check it already had.
"""
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    from no_window import flags
except ImportError:  # a partial delivery must not take the tool down
    def flags(extra=0):
        return extra

SCRIPTS = Path(__file__).resolve().parent
ORCHDOC = SCRIPTS / "orchdoc.py"

#: Must equal `orchdoc.READER_LANDING_REL` and `orchdoc.JOB_NAME_RE` (the test asserts both). Not
#: imported, so loading this module never runs orchdoc's workspace discovery.
QUEUE_REL = ".shared/state/reader-landing"
FAILED_REL = QUEUE_REL + "/failed"
JOB_NAME_RE = re.compile(r"^(\d{20})-[0-9a-f]{6}\.json$")

FIRST_PAUSE = 3.0          # seconds before the first retry; doubles on each failure
MAX_PAUSE = 300.0          # the longest pause, and how often a parked job is retried
CHANGED_PAUSE = 0.2        # the queue changed under a landing: try again almost at once
CHANGED_LIMIT = 20         # ...this many times in a row, then wait like any other failure
PARK_AFTER = 2             # "content" failures in a row before a job is parked
RESCAN_EVERY = 30.0        # look at the queue at least this often, even when nobody asks
JOB_TIMEOUT = 900          # seconds one `land-job` may run before it is stopped
def _env_seconds(name, default, floor=0):
    """Seconds from the environment. Not a number, nan, inf, or below `floor`: `default`."""
    try:
        v = float(os.environ.get(name) or default)
    except ValueError:
        return default
    return v if floor <= v < float("inf") else default


LOW_TRY_TIMEOUT = _env_seconds("READER_LOW_TRY_TIMEOUT", 60, floor=1)
TEMP_MAX_AGE = 600         # seconds before a leftover temp file in the queue is removed
DONE_KEEP = 900            # seconds a landed change stays in `status()["done"]`, for the page
DONE_MAX = 200             # ...and at most this many of them
LAND_DEBOUNCE = 2.0
#: Windows: the priority class each `land-job` runs at, with its git calls (they inherit it).
BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
NORMAL_PRIORITY_CLASS = 0x00000020
#: POSIX: how much `land-job` is niced.
LAND_NICE = 10

#: The copy watcher. Each can be set in the environment of the Reader (the tests shorten them).
COPY_GLOB = "ORCHESTRATOR-DECISIONS-*.md"
COPY_SCAN = 30.0           # READER_COPY_SCAN: seconds between looks at the copies
COPY_CONFIRM = 20.0        # READER_COPY_CONFIRM: a copy that stopped following main is shown
                           # once it has stayed so this long
COPY_BEHIND_GRACE = 600.0  # READER_COPY_BEHIND_GRACE: a copy that is only an older version of
COPY_DEPTH = 200
COPY_PAST_BEST = 12        # versions read past the closest one found, before the search stops
#: Must equal `orchdoc.READER_TIPS_REL` (the test asserts it): the Reader's record of its own
#: last write to each doc, which tells a copy waiting for its saves to land from a stuck one.
TIPS_REL = QUEUE_REL + "/tips"
NORMAL_REL = QUEUE_REL + "/normal-priority"
NORMAL_UNTIL_REL = QUEUE_REL + "/normal-until"
NORMAL_WINDOW = 1800.0     # seconds
NORMAL_WAITING = 3         # this many changes waiting: normal priority
GROUP_MAX = 20             # must equal `orchdoc.LAND_GROUP_MAX`
GROUP_SEP = "|"            # must equal `orchdoc.LAND_GROUP_SEP`

#: What git prints when GitHub cannot be reached.
_NET_RE = re.compile(r"unable to access|failed to connect|could not resolve host|couldn't "
                     r"connect|connection (was reset|reset|timed out|refused)|early eof|rpc "
                     r"failed|remote end hung up|unexpected disconnect|network is unreachable", re.I)


def plain_why(detail):
    """The reason the page shows. A network failure is said in ordinary words; anything else is
    unchanged. The log keeps the raw text."""
    if "TimeoutExpired" in detail and re.search(r"git (fetch|push) timed out|'(fetch|push)'",
                                                detail):
        return "GitHub did not answer in time; check the Wi-Fi"
    if _NET_RE.search(detail) and "returned error" not in detail:
        return "GitHub could not be reached from this computer; check the Wi-Fi"
    return detail


def job_keys(op):
    """What a queued change acts on: its note id and its entry id. A later change sharing one of
    these with a parked change waits for it rather than landing past it."""
    keys = set()
    if not isinstance(op, dict):
        return keys
    if op.get("nid"):
        keys.add("note:" + str(op["nid"]))
    if op.get("entry"):
        keys.add("entry:" + str(op["entry"]))
    today = op.get("today")
    if isinstance(today, dict) and today.get("eid"):
        keys.add("entry:" + str(today["eid"]))
    return keys


class LandingWorker:
    """One background thread that lands the Reader's queued changes, one at a time.

    With `ref` and `watch_copies`, a second thread (`CopyWatch`) compares each OrchDoc on this
    computer with `ref`, and `status()["copies"]` says which have stopped following it."""

    def __init__(self, workspace, orchdoc=ORCHDOC, python=None, log=None, ref=None,
                 watch_copies=False):
        self.workspace = Path(workspace)
        self.dir = self.workspace / QUEUE_REL
        self.orchdoc = Path(orchdoc)
        self.python = python or sys.executable
        self.log = log or (lambda msg: None)
        self.copies = CopyWatch(self.workspace, ref, queued=self._queued_docs, log=self.log,
                                queued_blobs=self._queued_blobs) \
            if (watch_copies and ref) else None
        self._cv = threading.Condition()
        self._poked = False
        self._stopping = False
        self._thread = None
        self._proc = None
        self._last_save = None   # monotonic time of the latest notify(), for LAND_DEBOUNCE
        self.debounce = _env_seconds("READER_LAND_DEBOUNCE", LAND_DEBOUNCE)
        # Everything below is shared with `status()`, which runs on the server's threads.
        self._mx = threading.Lock()
        self._meta = {}         # job name -> ((mtime_ns, size), meta or None)
        self._state = {}        # job name -> its failures so far
        self._unreadable = {}   # job name -> why it could not be read
        self._running = None    # the job being landed now
        self._grouped = set()
        self._no_group = False
        self._stuck = {}        # doc -> notes on this computer its last landing left off main
        self._last = None       # the last landing that succeeded
        self._landed = 0
        self._done = []         # recent landings, oldest first: the page marks their notes
        self._final = self._load_failed()

    def _load_failed(self):
        """[{doc, nid, text, why, job}] for each change kept in FAILED_REL, oldest first."""
        out = []
        d = self.workspace / FAILED_REL
        try:
            names = sorted(p.name for p in d.iterdir() if JOB_NAME_RE.match(p.name))
        except OSError:
            return out
        for name in names:
            try:
                with open(str(d / name), "rb") as fh:
                    job = json.loads(fh.read().decode("utf-8"))
                f = job.get("failed") if isinstance(job.get("failed"), dict) else {}
                out.append({"job": name, "doc": str(job.get("doc") or ""),
                            "nid": str(f.get("entry") or ""),
                            "text": str(f.get("change") or job.get("message") or ""),
                            "why": str(f.get("why") or "it can no longer land")})
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        return out

    # ---- control -------------------------------------------------------------------------
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="reader-note-lander",
                                            daemon=True)
            self._thread.start()
        if self.copies is not None:
            self.copies.start()
        return self

    def notify(self):
        """A save was just queued: look now, and retry a failed landing without waiting."""
        now = time.monotonic()
        with self._mx:
            for st in self._state.values():
                if not st.get("parked"):
                    st["next"] = min(st.get("next", now), now)
            self._last_save = now
        with self._cv:
            self._poked = True
            self._cv.notify_all()

    def _debounce_left(self):
        """Seconds until LAND_DEBOUNCE has passed since the latest save, or 0."""
        with self._mx:
            last = self._last_save
        if last is None or self.debounce <= 0:
            return 0.0
        return max(0.0, self.debounce - (time.monotonic() - last))

    def stop(self, timeout=None, kill=False):
        """Stop the thread. With `kill`, also stop a `land-job` that is running: its job file
        stays, and the next start lands it (a landing that already pushed is found on main)."""
        with self._cv:
            self._stopping = True
            self._cv.notify_all()
        if self.copies is not None:
            self.copies.stop()
        p = self._proc
        if kill and p is not None and p.poll() is None:
            try:
                p.kill()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout)
        if self.copies is not None:
            self.copies.join(timeout)

    def _queued_docs(self):
        """{doc file name: how many of its changes are queued}, from the job files."""
        out = {}
        try:
            names = [p.name for p in self.dir.iterdir() if JOB_NAME_RE.match(p.name)]
        except OSError:
            return out
        for n in names:
            meta = self._read(n)[0]
            if meta and meta.get("doc"):
                k = Path(meta["doc"]).name
                out[k] = out.get(k, 0) + 1
        return out

    def _queued_blobs(self):
        out = {}
        try:
            names = [p.name for p in self.dir.iterdir() if JOB_NAME_RE.match(p.name)]
        except OSError:
            return out
        for n in names:
            meta = self._read(n)[0]
            if meta and meta.get("doc") and meta.get("blob"):
                out.setdefault(Path(meta["doc"]).name, set()).add(meta["blob"])
        return out

    def alive(self):
        return self._thread is not None and self._thread.is_alive()

    def brief(self):
        """One folder listing; reads no job file and waits on nothing but this object's own short
        lock."""
        try:
            waiting = sum(1 for n in os.listdir(str(self.dir)) if JOB_NAME_RE.match(n))
        except OSError:
            waiting = 0
        with self._mx:
            running = self._running is not None
        return running, waiting

    # ---- the loop ------------------------------------------------------------------------
    def _run(self):
        self._remove_old_temp_files()
        self._remove_stale_normal_marks()
        while True:
            with self._cv:
                if self._stopping:
                    return
                self._poked = False
            wait = 5.0
            try:
                meta, wait = self._next()
                left = self._debounce_left() if meta is not None else 0.0
                if left > 0:
                    meta, wait = None, left      # a save just came in: let the burst finish
                if meta is not None:
                    self._land(meta, self._followers(meta))
                    continue
            except Exception as ex:          # the thread must outlive any one bad pass
                self.log("landing: the worker hit %s: %s" % (type(ex).__name__, ex))
                wait = 5.0
            with self._cv:
                if self._stopping:
                    return
                if not self._poked:
                    self._cv.wait(timeout=max(0.05, min(wait, RESCAN_EVERY)))

    def _remove_old_temp_files(self):
        """Temp files a crashed writer left in the queue folder (never a job file)."""
        try:
            for p in self.dir.iterdir():
                if p.name.startswith(".") and ".tmp-" in p.name \
                        and time.time() - p.stat().st_mtime > TEMP_MAX_AGE:
                    p.unlink()
        except OSError:
            pass

    def _is_normal(self, name):
        """Does this change's next try run at normal priority? Yes once a try of it timed out.
        This run of the Reader keeps that in `_state`; the mark in NORMAL_REL outlives a restart."""
        with self._mx:
            if (self._state.get(name) or {}).get("normal"):
                return True
        return os.path.isfile(str(self.workspace / NORMAL_REL / name))

    def _mark_normal(self, name):
        d = self.workspace / NORMAL_REL
        try:
            d.mkdir(parents=True, exist_ok=True)
            with open(str(d / name), "ab"):
                pass
        except OSError as ex:
            self.log("landing: could not write the normal-priority mark of %s in %s (%s); only "
                     "this run of the Reader remembers it" % (name, NORMAL_REL, type(ex).__name__))

    def _unmark_normal(self, name):
        try:
            os.unlink(str(self.workspace / NORMAL_REL / name))
        except OSError:
            pass

    def _wants_normal(self, name):
        """Does this try run at normal priority? Yes once a try of it timed out, for
        NORMAL_WINDOW after any below-normal try did, and with NORMAL_WAITING changes waiting."""
        if self._is_normal(name):
            return True
        try:
            left = float((self.workspace / NORMAL_UNTIL_REL).read_text(encoding="utf-8")) \
                - time.time()
            if 0 < left <= NORMAL_WINDOW:
                return True
        except (OSError, ValueError):
            pass
        try:
            names = [n for n in os.listdir(str(self.dir)) if JOB_NAME_RE.match(n)]
        except OSError:
            return False
        with self._mx:
            waiting = sum(1 for n in names if not (self._state.get(n) or {}).get("parked"))
        return waiting >= NORMAL_WAITING

    def _open_normal_window(self):
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.workspace / NORMAL_UNTIL_REL).write_text(str(time.time() + NORMAL_WINDOW),
                                                           encoding="utf-8")
        except OSError as ex:
            self.log("landing: could not write %s (%s)" % (NORMAL_UNTIL_REL, type(ex).__name__))

    def _followers(self, head):
        """The changes of `head`'s doc that can land with it, in order: the ones straight after
        it that are ready. It stops at the first that is waiting or parked, that shares a note
        or entry with a parked one, or that deletes an instruction (a delete main refuses puts
        the file back, so it is only ever first)."""
        now = time.monotonic()
        with self._mx:
            state = dict((k, dict(v)) for k, v in self._state.items())
            metas = sorted((m for _k, m in self._meta.values()
                            if m and m["doc"] == head["doc"]),
                           key=lambda m: (m["seq"], m["name"]))
        first = state.get(head["name"]) or {}
        if self._no_group or first.get("parked") or first.get("content") or first.get("alone"):
            return []
        out, blocked = [], set()
        for m in metas:
            st = state.get(m["name"]) or {}
            if (m["seq"], m["name"]) <= (head["seq"], head["name"]):
                if st.get("parked") and m["name"] != head["name"]:
                    blocked |= m["keys"]
                continue
            if len(out) >= GROUP_MAX - 1 or st.get("parked") or st.get("content") \
                    or st.get("next", 0.0) > now or m["op"] in ("withdraw", "retire") \
                    or blocked & m["keys"] or not (self.dir / m["name"]).exists():
                break
            out.append(m)
        return out

    def _job_gone(self, name):
        """True only when the job file is not there. Any other error (Windows refuses a file
        that is being replaced this instant) does not mean the change left the queue."""
        try:
            os.stat(str(self.dir / name))
        except FileNotFoundError:
            return True
        except OSError:
            pass
        return False

    def _remove_stale_normal_marks(self):
        """At start: the marks of changes no longer queued (one landed while no Reader ran, or a
        Reader stopped between a landing and its record of it)."""
        try:
            names = [p.name for p in (self.workspace / NORMAL_REL).iterdir()
                     if JOB_NAME_RE.match(p.name)]
        except OSError:
            return
        for name in names:
            if self._job_gone(name):
                self._unmark_normal(name)

    def _read(self, name):
        """-> (meta or None, found) for one job file, re-read only when it changed. `found` is
        False when the file is gone, or is being replaced this instant and was never read. Runs on
        the worker and, for a job the worker has not looked at yet, on the page's `status()`."""
        p = self.dir / name
        try:
            st = p.stat()
        except OSError:
            return None, False
        key = (st.st_mtime_ns, st.st_size)
        with self._mx:
            hit = self._meta.get(name)
        if hit and hit[0] == key:
            return hit[1], True
        try:
            with open(str(p), "rb") as fh:
                job = json.loads(fh.read().decode("utf-8"))
            op = job.get("op") if isinstance(job.get("op"), dict) else {}
            today = op.get("today") if isinstance(op.get("today"), dict) else {}
            # The ids it was saved under, which the page knows it by, and the ids it has now:
            # a landing renames a note or a new entry whose id main gave to another one.
            was = job.get("was") if isinstance(job.get("was"), dict) else {}
            nid_now = str(op.get("nid") or "")
            entry_now = str(op.get("entry") or today.get("eid") or "")
            meta = {"name": name, "seq": int(job.get("seq") or 0),
                    "doc": str(job.get("doc") or ""),
                    "message": str(job.get("message") or ""),
                    "keys": job_keys(job.get("op")),
                    "created": str(job.get("created") or ""),
                    # Which note or entry it is, so the page can mark it in place.
                    "nid": str(was.get("nid") or nid_now),
                    "entry": str(was.get("entry") or entry_now),
                    "nid_now": nid_now, "entry_now": entry_now,
                    "op": str(op.get("op") or ""),
                    "blob": blob_id(job["snapshot"].encode("utf-8"))
                            if isinstance(job.get("snapshot"), str) else ""}
            why = None
        except FileNotFoundError:
            return None, False
        except PermissionError:
            # Being replaced this instant (os.replace on Windows): read it next pass.
            return (hit[1], True) if hit else (None, False)
        except (OSError, ValueError, TypeError, AttributeError) as ex:
            meta, why = None, "its queue file could not be read (%s)" % type(ex).__name__
        with self._mx:
            self._meta[name] = (key, meta)
            if why:
                self._unreadable[name] = why
            else:
                self._unreadable.pop(name, None)
        return meta, True

    def _scan(self):
        """{job name: meta} for the queue, re-reading only the files that changed."""
        try:
            names = [p.name for p in self.dir.iterdir() if JOB_NAME_RE.match(p.name)]
        except OSError:
            names = []
        out = {}
        for name in names:
            meta, found = self._read(name)
            if found:
                out[name] = meta
        left = []
        with self._mx:
            for name in list(self._meta):
                if name not in out:
                    self._meta.pop(name, None)
                    self._state.pop(name, None)
                    self._unreadable.pop(name, None)
                    left.append(name)
        for name in left:
            if self._job_gone(name):
                self._unmark_normal(name)
        return out

    def _next(self):
        """(the job to land now or None, seconds until one is due)."""
        jobs = self._scan()
        now = time.monotonic()
        by_doc = {}
        for meta in jobs.values():
            if meta is not None:
                by_doc.setdefault(meta["doc"], []).append(meta)
        best, wait = None, RESCAN_EVERY
        with self._mx:
            state = {k: dict(v) for k, v in self._state.items()}
        for metas in by_doc.values():
            metas.sort(key=lambda m: (m["seq"], m["name"]))
            blocked = set()
            for m in metas:
                st = state.get(m["name"]) or {}
                due = st.get("next", 0.0)
                if st.get("parked"):
                    if due > now:
                        # Parked and not due: the changes behind it may go first, unless they
                        # act on the same note or entry.
                        wait = min(wait, due - now)
                        blocked |= m["keys"]
                        continue
                elif blocked & m["keys"]:
                    blocked |= m["keys"]      # and whatever waits on THIS one waits too
                    continue
                elif due > now:
                    # Waiting out its retry pause: nothing newer in this doc goes before it.
                    wait = min(wait, due - now)
                    break
                if best is None or (m["seq"], m["name"]) < (best["seq"], best["name"]):
                    best = m
                break
        return best, wait

    def _land(self, meta, followers=()):
        name = meta["name"]
        with self._mx:
            self._running = name
            self._grouped = set(m["name"] for m in followers)
        res, why = None, ""
        more = {}
        timed_out = False
        normal = self._wants_normal(name)
        job_arg = GROUP_SEP.join([str(self.dir / name)] + [m["name"] for m in followers])
        try:
            env = dict(os.environ, ORCHDOC_WORKSPACE=str(self.workspace))
            p = subprocess.Popen([self.python, str(self.orchdoc), "land-job",
                                  "--job", job_arg, "--json"],
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, cwd=str(self.workspace), env=env,
                                 creationflags=flags(_normal_priority() if normal
                                                     else _low_priority()))
            self._proc = p
            if not normal:
                _lower_priority(p.pid)
            limit = JOB_TIMEOUT if normal else min(JOB_TIMEOUT, LOW_TRY_TIMEOUT)
            try:
                out, err = p.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                timed_out = True
                p.kill()
                out, err = p.communicate()
                if normal:
                    why = ("the landing took longer than %d seconds and was stopped; it is "
                           "tried again" % limit)
                else:
                    why = ("the landing, run at low priority so as not to slow the other work, "
                           "did not finish in %d seconds; it is tried again at normal priority"
                           % limit)
            for line in reversed((out or b"").decode("utf-8", "replace").splitlines()):
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    got = json.loads(line)
                except ValueError:
                    continue
                if isinstance(got, dict) and "ok" in got:
                    if got.get("job") not in (None, name):
                        more.setdefault(got["job"], got)
                    elif res is None:
                        res = got
            if res is None and not why:
                tail = (err or b"").decode("utf-8", "replace").strip().splitlines()
                why = "orchdoc.py land-job gave no result (exit %s)%s" % (
                    p.returncode, (": " + tail[-1][:160]) if tail else "")
        except OSError as ex:
            why = "orchdoc.py land-job could not be started (%s)" % type(ex).__name__
        finally:
            self._proc = None
            with self._mx:
                self._running = None
                self._grouped = set()
        if followers and res is not None and not res.get("ok") \
                and "is not a job in this workspace" in str(res.get("error")):
            self._no_group = True      # an orchdoc.py from before groups: one at a time
            return
        self._record(meta, res, why, timed_out=timed_out, low=not normal)
        for m in followers:
            if m["name"] in more:
                self._record(m, more[m["name"]], "")

    def _record(self, meta, res, why, timed_out=False, low=False):
        """Remember how one landing went. The log line is written after the lock is let go, so
        a slow console can never hold up `status()` and with it a page request.

        `timed_out`: `_land` stopped the `land-job` itself after JOB_TIMEOUT. A `land-job` whose
        git call hit its 60-second limit says so in `land_detail` (see `_fetch_timed_out`).
        The normal-priority mark (NORMAL_REL) is written or removed after the lock too."""
        name, doc = meta["name"], meta["doc"]
        now = time.monotonic()
        mark = None
        if low and (timed_out or _fetch_timed_out(res)):
            self._open_normal_window()
        with self._mx:
            if res is not None and res.get("restored"):
                self._state.pop(name, None)
                mark = False
                wall = time.time()
                self._done = [d for d in self._done if wall - d["at"] < DONE_KEEP][-DONE_MAX:]
                self._done.append({"job": name, "doc": doc, "nid": meta.get("nid") or "",
                                   "nid_final": "", "entry": meta.get("entry") or "",
                                   "op": meta.get("op") or "", "restored": True,
                                   "error": str(res.get("error") or "")[:400],
                                   "detail": str(res.get("land_detail") or "")[:300],
                                   "at": wall})
                line = "landing: main refused %s, and this computer's copy was put back: %s" % (
                    name, str(res.get("error") or "")[:160])
            elif res is not None and res.get("terminal"):
                self._state.pop(name, None)
                mark = False
                self._final = [f for f in self._final if f["job"] != name] + [{
                    "job": name, "doc": doc, "nid": str(res.get("entry") or meta.get("entry")
                                                        or ""),
                    "text": str(res.get("change") or meta.get("message") or ""),
                    "why": str(res.get("error") or res.get("land_detail") or "")[:400]}]
                line = "landing: %s can never land and is not retried (kept in %s): %s" % (
                    name, FAILED_REL, str(res.get("error") or "")[:200])
            elif res is not None and res.get("ok") and (res.get("landed") or res.get("gone")):
                self._state.pop(name, None)
                mark = False
                if res.get("landed"):
                    self._landed += 1
                    # The ids it landed under, when a landing renamed it (this one or an
                    # earlier attempt, whose renaming is in the job file).
                    nid_final = res.get("nid_final") or (
                        meta.get("nid_now") if meta.get("nid_now") != meta.get("nid") else "")
                    entry_final = res.get("eid_final") or (
                        meta.get("entry_now") if meta.get("entry_now") != meta.get("entry")
                        else "")
                    self._last = {"job": name, "doc": doc, "what": meta["message"],
                                  "detail": str(res.get("land_detail") or "")[:300],
                                  "nid_final": nid_final, "entry_final": entry_final,
                                  "at": time.time()}
                    wall = time.time()
                    self._done = [d for d in self._done if wall - d["at"] < DONE_KEEP][-DONE_MAX:]
                    self._done.append({"job": name, "doc": doc, "nid": meta.get("nid") or "",
                                       "nid_final": nid_final or "",
                                       "entry": meta.get("entry") or "",
                                       "entry_final": entry_final or "",
                                       "op": meta.get("op") or "",
                                       "detail": str(res.get("land_detail") or "")[:300],
                                       "at": wall})
                    self._stuck[doc] = list(res.get("stuck") or [])
                    # Its doc moved on: the parked changes behind it get their next try now.
                    for other, ost in self._state.items():
                        m = (self._meta.get(other) or (None, None))[1]
                        if m and m["doc"] == doc:
                            ost["next"] = now
                line = "landing: %s %s (%s)" % (
                    "landed" if res.get("landed") else "no longer queued", name,
                    meta["message"][:80])
            else:
                st = self._state.setdefault(name, {"attempts": 0, "content": 0, "changed": 0})
                if res is not None and not res.get("ok"):
                    kind = "content"
                    detail = str(res.get("error") or "the landing was refused")
                elif res is not None:
                    kind = res.get("fail") or "transient"
                    detail = str(res.get("land_detail") or "no reason given")
                    # Only a landing that got as far as comparing with main knows which notes
                    # are stuck; a failed fetch says nothing about them, so the last list stays.
                    if res.get("stuck"):
                        self._stuck[doc] = list(res.get("stuck") or [])
                else:
                    kind, detail = "transient", why or "no reason given"
                if kind == "changed" and st["changed"] < CHANGED_LIMIT:
                    # Not a failure: something moved under it, and the next run reads the new
                    # state. The page is not told unless it keeps happening.
                    st["changed"] += 1
                    pause = CHANGED_PAUSE
                else:
                    st["kind"], st["why"], st["when"] = (kind, plain_why(detail)[:400],
                                                         time.time())
                    st["changed"] = 0
                    st["attempts"] += 1
                    st["content"] = st["content"] + 1 if kind == "content" else 0
                    pause = min(MAX_PAUSE, FIRST_PAUSE * (2 ** (st["attempts"] - 1)))
                    if st["content"] >= PARK_AFTER:
                        st["parked"] = True
                        pause = MAX_PAUSE
                if timed_out and not low:
                    st["alone"] = True
                if timed_out or _fetch_timed_out(res):
                    st["normal"] = True
                    mark = True
                st["next"] = now + pause
                st["next_wall"] = time.time() + pause
                line = "landing: NOT landed %s (%s, retry in %.0fs): %s%s" % (
                    name, kind, pause, detail[:160],
                    "; it timed out, so its next tries run at normal priority" if mark else "")
        if mark:
            self._mark_normal(name)
        elif mark is False:
            self._unmark_normal(name)
        self.log(line)
        if self.copies is not None:
            self.copies.poke()        # a landing may have refreshed its doc's copy

    # ---- what the page shows -------------------------------------------------------------
    def status(self):
        """For GET /landing: how many changes are waiting, which are failing and why, each
        queued change with the note it is (`jobs`), and the changes landed in the last
        DONE_KEEP seconds (`done`), so the page can mark each note in place. Reads the queue
        folder and this object's memory; never waits on a landing."""
        try:
            names = sorted(p.name for p in self.dir.iterdir() if JOB_NAME_RE.match(p.name))
        except OSError:
            names = []
        # A job saved while the worker is busy landing another has not been read by it yet.
        metas = dict((n, self._read(n)[0]) for n in names)
        now = time.time()
        with self._mx:
            failing, unreadable, jobs = [], [], []
            for n in names:
                st = self._state.get(n) or {}
                m = metas.get(n) or {}
                if n in self._unreadable:
                    unreadable.append({"job": n, "why": self._unreadable[n]})
                nxt = max(0, int(round(st.get("next_wall", now) - now)))
                jobs.append({"job": n, "id": n[:-len(".json")], "doc": m.get("doc", ""),
                             "nid": m.get("nid", ""), "entry": m.get("entry", ""),
                             "nid_final": m.get("nid_now", "") if m.get("nid_now", "")
                             != m.get("nid", "") else "",
                             "entry_final": m.get("entry_now", "") if m.get("entry_now", "")
                             != m.get("entry", "") else "",
                             "op": m.get("op", ""),
                             "running": n == self._running or n in self._grouped,
                             "state": ("unreadable" if n in self._unreadable else
                                       "parked" if st.get("parked") else
                                       "failing" if st.get("attempts") else "waiting"),
                             "why": st.get("why") or self._unreadable.get(n) or "",
                             "attempts": st.get("attempts", 0), "next_try_in": nxt})
                if not st.get("attempts"):
                    continue
                failing.append({"job": n, "doc": m.get("doc", ""),
                                "what": m.get("message") or n, "why": st.get("why") or "",
                                "kind": st.get("kind") or "", "attempts": st.get("attempts", 0),
                                "parked": bool(st.get("parked")), "next_try_in": nxt})
            stuck = []
            for d, items in sorted(self._stuck.items()):
                for s in items[:20]:
                    stuck.append({"doc": d, "nid": s.get("nid"),
                                  "text": str(s.get("text") or "")[:160],
                                  "why": str(s.get("why") or "")[:200]})
            final = list(self._final)
        for f in final:
            if (self.workspace / FAILED_REL / f["job"]).exists():
                stuck.append({"doc": f["doc"], "nid": f["nid"], "text": f["text"][:160],
                              "why": f["why"][:400], "final": True})
        with self._mx:
            done =[dict(d, id=d["job"][:-len(".json")], ago=int(now - d["at"]))
                    for d in self._done if now - d["at"] < DONE_KEEP]
            out = {"enabled": True, "pending": len(names), "running": self._running is not None,
                   "failing": failing, "unreadable": unreadable, "stuck": stuck,
                   "landed": self._landed, "last": dict(self._last) if self._last else None,
                   "alive": self.alive(), "jobs": jobs, "done": done}
        out["copies"] = self.copies.status() if self.copies is not None else []
        return out


def _low_priority():
    """creationflags for a background `land-job`: below-normal priority on Windows, so the
    browser and the Reader keep the processor while it fetches, rebases and pushes."""
    return BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0


def _normal_priority():
    """Elsewhere 0: the try is simply not niced.
    """
    return NORMAL_PRIORITY_CLASS if os.name == "nt" else 0


def _fetch_timed_out(res):
    """The class name is at the start of the text, so the 160-character cut cannot hide it.
    """
    return (isinstance(res, dict) and not res.get("landed")
            and "lander raised TimeoutExpired" in str(res.get("land_detail") or ""))


def _lower_priority(pid):
    """POSIX: nice a `land-job` that was just started. Its git calls inherit it; done right
    after the start rather than in preexec_fn, which is unsafe in a process with threads."""
    if os.name == "nt" or not hasattr(os, "setpriority"):
        return
    try:
        os.setpriority(os.PRIO_PROCESS, pid,
                       min(19, os.getpriority(os.PRIO_PROCESS, pid) + LAND_NICE))
    except (OSError, AttributeError):
        pass


def blob_id(data):
    """The git blob id of a doc's bytes, CRLF read as LF as the docs are stored. Must agree with
    `orchdoc._text_blob` (the test checks it)."""
    data = data.replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _lines(text):
    return set(l for l in text.replace("\r\n", "\n").split("\n") if l.strip())


class CopyWatch:
    """One thread that compares each OrchDoc copy in `workspace` with `ref`."""

    def __init__(self, workspace, ref, queued=None, log=None, queued_blobs=None):
        self.workspace = Path(workspace)
        self.ref = ref
        self.tips = self.workspace / TIPS_REL
        self.queued = queued or (lambda: {})
        self.queued_blobs = queued_blobs or (lambda: {})
        self.log = log or (lambda msg: None)
        self.every = _env_seconds("READER_COPY_SCAN", COPY_SCAN)
        self.confirm = _env_seconds("READER_COPY_CONFIRM", COPY_CONFIRM)
        self.grace = _env_seconds("READER_COPY_BEHIND_GRACE", COPY_BEHIND_GRACE)
        self._cv = threading.Condition()
        self._poked = False
        self._stopping = False
        self._thread = None
        self._mx = threading.Lock()
        self._copies = []       # what `status()` returns
        self._seen = {}         # doc -> (state, monotonic time it was first seen in it)
        self._blobs = {}        # doc -> ((mtime_ns, size), blob id)
        self._versions = {}     # (doc, ref commit) -> its versions on main, newest first
        self._judged = {}       # (doc, disk blob, ref commit, ...) -> what `_judge` found
        self._own = {}          # this pass: doc -> blob ids of the texts its queued changes wrote
        self.passes = 0

    # ---- control -------------------------------------------------------------------------
    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="reader-copy-watch",
                                            daemon=True)
            self._thread.start()
        return self

    def poke(self):
        with self._cv:
            self._poked = True
            self._cv.notify_all()

    def stop(self):
        with self._cv:
            self._stopping = True
            self._cv.notify_all()

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def status(self):
        with self._mx:
            return [dict(c) for c in self._copies]

    def _run(self):
        while True:
            with self._cv:
                if self._stopping:
                    return
                self._poked = False
            try:
                self.scan_once()
            except Exception as ex:          # the thread must outlive any one bad pass
                self.log("copies: the watcher hit %s: %s" % (type(ex).__name__, ex))
            with self._cv:
                if self._stopping:
                    return
                if not self._poked:
                    self._cv.wait(timeout=max(0.2, self.every))

    # ---- one pass ------------------------------------------------------------------------
    def _git(self, args, data=None):
        try:
            p = subprocess.run(["git", "-C", str(self.workspace)] + args, input=data,
                               capture_output=True, timeout=120,
                               creationflags=flags(_low_priority()))
        except (OSError, subprocess.SubprocessError):
            return 1, b""
        return p.returncode, p.stdout

    def _tree(self, commit):
        """{doc file name: blob id} at `commit`, for the docs at the top of the workspace."""
        rc, out = self._git(["ls-tree", commit])
        res = {}
        if rc != 0:
            return res
        for line in out.decode("utf-8", "replace").splitlines():
            meta, _t, name = line.partition("\t")
            f = meta.split()
            if len(f) == 3 and f[1] == "blob" and fnmatch.fnmatchcase(name, COPY_GLOB):
                res[name] = f[2]
        return res

    def _disk_blob(self, path):
        try:
            st = path.stat()
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        hit = self._blobs.get(path.name)
        if hit and hit[0] == key:
            return hit[1]
        try:
            blob = blob_id(path.read_bytes())
        except OSError:
            return None
        self._blobs[path.name] = (key, blob)
        return blob

    def _versions_of(self, name, ref_sha):
        """[(commit, commit time, blob id, subject)] of `name` on `ref_sha`, newest first: one
        `git log` that reads no file contents. A run of commits that leave the same text (a merge
        shows the file again) is kept as its oldest one, the commit that made that text."""
        key = (name, ref_sha)
        if key in self._versions:
            return self._versions[key]
        rc, out = self._git(["log", "--format=%x01%H %ct %s", "-n", str(COPY_DEPTH), "--raw",
                             "-m", "--no-abbrev", "--no-renames", ref_sha, "--", name])
        res, seen, cur = [], set(), None
        for line in out.decode("utf-8", "replace").splitlines() if rc == 0 else ():
            if line.startswith("\x01"):
                f = line[1:].split(" ", 2)
                cur = (f[0], int(f[1]), f[2] if len(f) > 2 else "") if len(f) >= 2 else None
            elif line.startswith(":") and cur and cur[0] not in seen:
                b = line.split()[3] if len(line.split()) > 3 else ""
                if re.match(r"^[0-9a-f]{40}$", b) and b.strip("0"):
                    seen.add(cur[0])
                    if res and res[-1][2] == b:
                        res[-1] = (cur[0], cur[1], b, cur[2])
                    else:
                        res.append((cur[0], cur[1], b, cur[2]))
        self._versions = dict((k, v) for k, v in self._versions.items() if k[1] == ref_sha)
        self._versions[key] = res
        return res

    def _contents(self, blobs):
        """Yield the text of each blob, in order: `git cat-file --batch`, a few at a time."""
        for i in range(0, len(blobs), 8):
            rc, buf = self._git(["cat-file", "--batch"],
                                data="".join(b + "\n" for b in blobs[i:i + 8]).encode())
            if rc != 0:
                return
            pos = 0
            while pos < len(buf):
                nl = buf.find(b"\n", pos)
                if nl < 0:
                    return
                head = buf[pos:nl].split()
                pos = nl + 1
                if len(head) != 3 or head[1] != b"blob":
                    yield ""
                    continue
                size = int(head[2])
                yield buf[pos:pos + size].decode("utf-8", "replace")
                pos += size + 1

    def _tip(self, name):
        try:
            rec = json.loads((self.tips / (name + ".json")).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return rec if isinstance(rec, dict) else None

    def scan_once(self):
        """Look at every copy once, and keep what `status()` reports."""
        rc, out = self._git(["rev-parse", self.ref, "HEAD"])
        shas = out.decode("ascii", "replace").split()
        if rc != 0 or len(shas) != 2:
            with self._mx:
                self._copies = []
            return
        ref_sha, head_sha = shas
        ref_tree = self._tree(ref_sha)
        head_tree = ref_tree if head_sha == ref_sha else self._tree(head_sha)
        queued = self.queued() or {}
        self._own = self.queued_blobs() or {}
        mono, wall = time.monotonic(), time.time()
        res = []
        for path in sorted(self.workspace.glob(COPY_GLOB)):
            name = path.name
            ref_blob = ref_tree.get(name)
            disk = self._disk_blob(path)
            if not ref_blob or not disk:
                continue                      # a doc main does not have follows nothing
            v = {"doc": name, "state": "current", "since": None, "lacks": 0, "missing": 0,
                 "extra": 0, "queued": queued.get(name, 0), "first_missing": "",
                 "changed": None, "older": False}
            if disk != ref_blob:
                v.update(self._judge(path, disk, ref_sha, ref_blob, head_tree.get(name),
                                     queued.get(name, 0)))
            prev = self._seen.get(name)
            first = prev[1] if prev and prev[0] == v["state"] else mono
            self._seen[name] = (v["state"], first)
            held = mono - first
            if v["state"] == "stopped":
                v["alert"] = held >= self.confirm
            elif v["state"] in ("behind", "sending"):
                v["alert"] = bool(v["lacks"]) and (
                    held >= self.grace or (v["since"] is not None and wall - v["since"] >= self.grace))
            elif v["state"] == "ahead":
                v["alert"] = bool(v.get("stranded")) and not v["queued"] and held >= self.grace
            else:
                v["alert"] = False
            res.append(v)
        with self._mx:
            self._copies = res
        self.passes += 1

    def _judge(self, path, disk, ref_sha, ref_blob, head_blob, nqueued):
        """What a copy that is not main's version is (see the section header). Worked out once
        for each text of the copy, version of main and record of the Reader's writes, and kept."""
        name = path.name
        tip = self._tip(name) or {}
        run = tip if tip.get("tip") and tip.get("tip") == disk else None
        key = (name, disk, ref_sha, head_blob, bool(nqueued), bool(tip.get("tip")),
               (run or {}).get("base"))
        hit = self._judged.get(key)
        if hit is None and nqueued and run is None and disk in self._own.get(name, ()):
            return {"state": "sending"}
        if hit is None:
            hit = self._judge_new(path, disk, ref_sha, ref_blob, head_blob, nqueued, tip, run)
            if len(self._judged) >= 64:
                self._judged = {}
            self._judged = dict((k, v) for k, v in self._judged.items() if k[2] == ref_sha)
            self._judged[key] = hit
        return dict(hit)

    def _judge_new(self, path, disk, ref_sha, ref_blob, head_blob, nqueued, tip, run):
        versions = self._versions_of(path.name, ref_sha)
        blobs = [b for _c, _t, b, _s in versions]
        base = (run or {}).get("base")
        # 1. This Reader's own saves, on top of a version of main, still on their way.
        if nqueued:
            if not tip.get("tip") and disk in self._own.get(path.name, ()):
                return {"state": "sending"}   # queued before the record existed: cannot tell
            if run is not None and base in blobs:
                idx = blobs.index(base)
                missed = []
                if idx:
                    mine, _when = self._read_lines(path)
                    missed = list(range(idx)) if mine is None else \
                        self._follow(mine, blobs, base=idx)[1]
                out = self._after(versions, idx, missed)
                out["state"] = "sending"
                return out
            if run is not None and base and base == head_blob:
                return {"state": "sending"}
        # 2. An older version of main, word for word: it lacks every change made after it.
        if disk in blobs:
            idx = blobs.index(disk)
            out = self._after(versions, idx, list(range(idx)))
            out["state"] = "behind"
            return out
        if head_blob and disk == head_blob:
            return {"state": "behind"}
        # 3. Neither: which version did it last have, and which later changes does it lack?
        mine, changed = self._read_lines(path)
        if mine is None:
            return {"state": "stopped"}
        out = {"changed": changed}
        for text in self._contents([ref_blob]):
            have = _lines(text)
            out["missing"] = len(have - mine)
            out["extra"] = len(mine - have)
        if out.get("missing") == 0:
            out["state"] = "ahead"
            out["stranded"] = True
            return out
        if run is not None and base in blobs:
            # This Reader's saves on top of a version of main, all landed (nothing is queued),
            # and the copy was not refreshed after them.
            idx, missed = self._follow(mine, blobs, base=blobs.index(base))
        else:
            idx, missed = self._follow(mine, blobs)
        if idx and not missed:
            out["state"] = "ahead"            # it has every change main made after its version
            return out
        out["state"] = "stopped"
        if idx:
            out.update(self._after(versions, idx, missed))
        return out

    def _read_lines(self, path):
        """(the copy's lines, when it last changed), or (None, None)."""
        try:
            data = path.read_bytes().decode("utf-8", "replace")
            return _lines(data), path.stat().st_mtime
        except OSError:
            return None, None

    def _after(self, versions, idx, missed):
        """What the page is told of a copy whose version of main is versions[idx], lacking the
        changes made by the later versions at the indexes `missed`."""
        if not missed:
            return {"lacks": 0, "since": None, "first_missing": "", "older": False}
        j = max(missed)
        return {"lacks": len(missed), "since": versions[j][1],
                "first_missing": versions[j][3][:160],
                # The oldest version listed, with no older one to compare: it may have stopped
                # before that.
                "older": idx == len(versions) - 1 and len(versions) >= COPY_DEPTH}

    def _follow(self, mine, blobs, base=None):
        """-> (index of the version of main the copy last followed, or None when no older
        version is closer to it than main's newest; [indexes of the later versions whose change
        the copy lacks]). With `base`, that version is known, and only the changes after it are
        read.

        The copy is its version, plus what was saved here, minus what main changed after it. Its
        version is the one closest to it, counting the lines in one and not the other: an older
        version also lacks lines the copy has, a newer one has lines the copy lacks. The
        versions are read newest first, until COPY_PAST_BEST in a row come no closer.

        A later change counts as lacking unless the copy has every line it added and none it took
        out: a save made here that main took in later, without this copy being refreshed, is
        the copy's own change and not one it lacks."""
        if base == 0:
            return None, []
        best, past, prev, has = None, 0, None, []
        for i, text in enumerate(self._contents(blobs if base is None else blobs[:base + 1])):
            have = _lines(text)
            if prev is not None:
                has.append((prev - have) <= mine and not ((have - prev) & mine))
            prev = have
            if base is None:
                score = len(have - mine) + len(mine - have)
                if best is None or score < best[0]:
                    best, past = (score, i), 0
                else:
                    past += 1
                    if past >= COPY_PAST_BEST:
                        break
        idx = base if base is not None else (best[1] if best else None)
        if not idx:
            return None, []
        return idx, [j for j in range(idx) if j >= len(has) or not has[j]]


if __name__ == "__main__":
    # Run once in the foreground, for a person checking the queue by hand:
    #   python reader_landing.py <workspace>    lands what is queued there, then exits
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    w = LandingWorker(sys.argv[1], log=print).start()
    while True:
        time.sleep(1.0)
        s = w.status()
        if not s["pending"] or (s["failing"] and len(s["failing"]) == s["pending"]
                                and not s["running"]):
            break
    w.stop(timeout=30)
    s = w.status()
    print("landing: %d landed, %d still queued, %d failing"
          % (s["landed"], s["pending"], len(s["failing"])))
    for f in s["failing"]:
        print("  %s: %s" % (f["what"][:80], f["why"][:200]))
    sys.exit(1 if s["pending"] else 0)
