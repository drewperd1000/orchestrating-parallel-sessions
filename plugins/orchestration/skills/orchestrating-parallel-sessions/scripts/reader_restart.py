#!/usr/bin/env python3
"""
<!-- subject: orchestration -->
"""
import ast
import hashlib
import os
import threading
import time
from pathlib import Path

import include_parts

SETTLE_SECONDS = 20.0       # files must be unchanged this long before a restart
POLL_SECONDS = 5.0
RETRY_FIRST_SECONDS = 60.0
RETRY_MAX_SECONDS = 900.0   # ...and each later one waits twice as long, up to this
LOCK_STALE_SECONDS = 600


def _imported_names(path):
    """Top-level module names imported anywhere in `path` (function-local imports included)."""
    try:
        tree = ast.parse(Path(path).read_bytes())
    except (OSError, SyntaxError, ValueError):
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                names.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
            for a in node.names:                  # `from folder import module`
                names.add(a.name)
    return names


def import_closure(entry, scripts_dir=None):
    """Every .py file in `scripts_dir` that `entry` imports, directly or through another, plus
    `entry` itself, and every part a file in the set runs with `_include("x")`, followed the same
    way. Sorted list of resolved Paths. Names that are not a file there (the standard
    library) are skipped; so is a name whose file does not exist yet."""
    entry = Path(entry).resolve()
    folder = Path(scripts_dir).resolve() if scripts_dir else entry.parent
    seen, todo = {entry}, [entry]
    while todo:
        cur = todo.pop()
        cands = [folder / (name + ".py") for name in _imported_names(cur)]
        cands += include_parts.included_parts(cur)
        for cand in cands:
            if cand.is_file():
                cand = cand.resolve()
                if cand not in seen:
                    seen.add(cand)
                    todo.append(cand)
    return sorted(seen)


def _stat_sig(p):
    try:
        st = Path(p).stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _digest(p):
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()
    except OSError:
        return None


def snapshot(entry, scripts_dir=None):
    """{path: sha1 of its content} for the whole set. Taken at start-up, before the slow work,
    so it describes the code the process loaded."""
    return dict((p, _digest(p)) for p in import_closure(entry, scripts_dir))


def compile_problem(paths):
    """The first (path, error) among `paths` that does not compile, or None."""
    for p in paths:
        try:
            compile(Path(p).read_bytes(), str(p), "exec")
        except (SyntaxError, ValueError, OSError) as e:
            return p, e
    return None


def deliver_lock_held(workspace):
    lk = Path(workspace) / ".git" / "deliver.lock"
    try:
        return time.time() - lk.stat().st_mtime < LOCK_STALE_SECONDS
    except OSError:
        return False


class Restarter:
    """Decides when to restart; `step()` is called every POLL_SECONDS by `watch`.

    Callbacks (the Reader supplies them; tests supply fakes):
      idle()      -> True when no request is in flight and no landing is running
      drain()     -> True once new writes are refused AND it is still idle; else it undoes itself
      undrain()   -> writes are accepted again
      restart(reason) -> True when a new process now answers the port
      log(line)
      lock_held() -> True while a delivery is writing files
    """

    def __init__(self, entry, baseline, idle, drain, undrain, restart, log,
                 scripts_dir=None, settle=SETTLE_SECONDS, lock_held=lambda: False,
                 clock=time.monotonic, retry_first=RETRY_FIRST_SECONDS,
                 retry_max=RETRY_MAX_SECONDS):
        self.entry = Path(entry).resolve()
        self.scripts_dir = scripts_dir
        self.base = dict(baseline)
        self.idle, self.drain, self.undrain = idle, drain, undrain
        self.restart, self.log = restart, log
        self.settle, self.lock_held, self.clock = settle, lock_held, clock
        self.files = sorted(self.base)
        self.stats = dict((p, _stat_sig(p)) for p in self.files)
        self.changed_at = None
        self.pending = []          # names of the files that differ from the running code
        self.done = False
        self._said = None          # the last "waiting" reason logged, so it is said once
        self._failed = None        # the content signature of a restart that failed
        self.retry_first, self.retry_max = retry_first, retry_max
        self._retry_at = None      # when a failed restart is tried again
        self._retry_in = retry_first
        self._retry_said = False

    def _say(self, key, line):
        if self._said != key:
            self._said = key
            self.log(line)

    def _look(self):
        """Re-read the set after any file's stat moved; fills `pending`."""
        self.files = import_closure(self.entry, self.scripts_dir)
        # The stats first: a file written while the contents are read then differs from its
        # stat, and the next step looks again. The other way round it was never seen.
        self.stats = dict((p, _stat_sig(p)) for p in self.files)
        cur = dict((p, _digest(p)) for p in self.files)
        diff = [p for p in sorted(set(cur) | set(self.base))
                if cur.get(p) != self.base.get(p)]
        self.pending = diff
        self._cur = cur

    def step(self):
        """One look. True when a restart happened (the caller then ends)."""
        if self.done:
            return False
        now = self.clock()
        stats = dict((p, _stat_sig(p)) for p in self.files)
        if stats != self.stats:
            self._look()
            self.changed_at = now
            self._said = None
        if not self.pending or self.changed_at is None:
            return False
        if now - self.changed_at < self.settle:
            return False
        names = ", ".join(sorted(Path(p).name for p in self.pending))
        sig = tuple(sorted((str(p), self._cur.get(p)) for p in self.pending))
        if sig == self._failed:
            if self._retry_at is None or now < self._retry_at:
                return False
            if not self._retry_said:      # once per wait, not on every look while it is busy
                self._retry_said = True
                self.log("restart: trying again after the earlier failure")
        else:
            self._retry_in = self.retry_first
        if self.lock_held():
            self._say("lock", "restart: waiting - a delivery holds the apply lock (%s changed)"
                      % names)
            return False
        bad = compile_problem(self.files)
        if dict((p, _stat_sig(p)) for p in self.files) != self.stats:
            return False      # written during the compile check: the next step looks, then settles
        if bad:
            self._say(("bad", sig), "restart: NOT restarting - %s does not compile: %s"
                      % (Path(bad[0]).name, str(bad[1])[:200]))
            return False
        if not self.idle():
            self._say("busy", "restart: waiting - a request or a landing is running (%s changed)"
                      % names)
            return False
        if not self.drain():
            return False
        reason = "code changed: %s" % names
        self.log("restart: %s - restarting onto the new code" % reason)
        ok = False
        try:
            ok = bool(self.restart(reason))
        except Exception as e:
            self.log("restart: FAILED with %s: %s" % (type(e).__name__, str(e)[:200]))
        if ok:
            self.done = True
            return True
        self._failed = sig
        self._retry_at = self.clock() + self._retry_in
        wait = self._retry_in
        self._retry_in = min(self._retry_in * 2, self.retry_max)
        self._retry_said = False
        self.undrain()
        self.log("restart: FAILED - the old process went on serving; will try again in %d s"
                 % wait)
        return False


def watch(restarter, poll=POLL_SECONDS, stop=None):
    """Run `restarter.step()` every `poll` seconds on a daemon thread. Never raises."""
    stop = stop or threading.Event()

    def loop():
        while not stop.wait(poll):
            try:
                if restarter.step():
                    return
            except Exception as e:      # a watcher bug must not take the Reader down
                try:
                    restarter.log("restart: watcher error %s: %s" % (type(e).__name__, e))
                except Exception:
                    pass
    t = threading.Thread(target=loop, name="reader-restart-watch", daemon=True)
    t.start()
    return t, stop
