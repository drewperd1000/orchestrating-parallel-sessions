"""Which headless lanes are alive right now, and what each has produced.

<!-- subject: orchestration -->

  1. the PROCESS   - its ORCHDOC_LANE marker on the command line
  2. the WORKTREE  - a checkout named for it
  3. the BRANCH    - local or pushed

<!-- route-tags: lane status running finished wait watch wake orchestrator background ended
     headless blocked notify re-arm watcher -->

It polls the process list and exits the moment ANY listed lane stops running,
printing where to read what that lane left. The watcher lives on the
orchestrator's side, not inside the lane, because a lane that crashes cannot
report that it crashed.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
try:
    from no_window import NO_WINDOW
except ImportError:  # a partial delivery must not take the tool down
    NO_WINDOW = 0x08000000 if os.name == "nt" else 0
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from workspace_paths import MAIN_CHECKOUT as _MAIN, TOOLS_CHECKOUT as _TOOLS
    WORKSPACE = str(_MAIN).replace("\\", "/")
    TOOLS = str(_TOOLS).replace("\\", "/")
except Exception:  # a partial delivery: the checkout under the home folder
    WORKSPACE = TOOLS = os.path.join(os.path.expanduser("~"), "<your-workspace>").replace("\\", "/")
DEFAULT_REPO = WORKSPACE if os.path.isdir(WORKSPACE) else os.getcwd()
PS = ["powershell", "-NoProfile", "-NonInteractive", "-Command"]

WATCH_SCRIPT = TOOLS + "/.shared/scripts/lane_status.py"
# Where a lane's worktree and branch can be. A lane works in whichever repo its
# task is in, so --wait looks in all of them rather than guessing one.
WAIT_REPOS = [DEFAULT_REPO] + [r for r in os.environ.get("LANE_STATUS_REPOS", "").split(os.pathsep) if r]

EXIT_ENDED = 0
EXIT_NEVER_RUNNING = 3
EXIT_MAX_HOURS = 4
EXIT_SCAN_FAILED = 5

LANE_FULL = re.compile(r"o\d+L\d+(?:\.\d+)*")
LANE_MARK = re.compile(r"ORCHDOC_LANE=(o\d+L\d+(?:\.\d+)*)\b")
# A lane id standing alone in a command-line token.
LANE_TOKEN = re.compile(r"(?<![0-9A-Za-z])(o\d+L\d+(?:\.\d+)*)(?![0-9A-Za-z])")
# `lane_status.py ... --wait <ids>`, with the ids captured as the rest of the line.
WATCH_ARG = re.compile(r"lane_status(?:\.py)?\b.*?\s--wait(?:=|\s+)(.*)", re.S)


class ScanError(RuntimeError):
    """The process list could not be read. Never to be treated as "nothing is running"."""


def _ps():
    # LANE_STATUS_PS_EXE exists so a test can make the scan fail on purpose.
    return [os.environ.get("LANE_STATUS_PS_EXE") or PS[0]] + PS[1:]


def _on_windows():
    return os.name == "nt"


def _proc_rows(needles, strict, either=False):
    """Live processes whose command line holds every needle (any, with `either`), from /proc.
    """
    root = os.environ.get("LANE_STATUS_PROC_ROOT") or "/proc"
    try:
        names = os.listdir(root)
    except OSError as e:
        if strict:
            raise ScanError("could not list %s: %s" % (root, e))
        return []
    boot = None
    try:
        with open(os.path.join(root, "stat"), encoding="utf-8", errors="replace") as f:
            for line in f:
                if line.startswith("btime "):
                    boot = int(line.split()[1])
    except (OSError, ValueError):
        boot = None
    try:
        ticks = os.sysconf("SC_CLK_TCK")
    except (AttributeError, ValueError, OSError):
        ticks = 100
    rows = []
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(os.path.join(root, name, "cmdline"), "rb") as f:
                cmd = f.read().replace(b"\x00", b" ").decode("utf-8", "replace").strip()
        except OSError:
            continue
        if not cmd or not (any if either else all)(n in cmd for n in needles):
            continue
        started_ms = 0
        try:
            with open(os.path.join(root, name, "stat"), encoding="utf-8", errors="replace") as f:
                after_comm = f.read().rsplit(")", 1)[1].split()
            start_ticks = int(after_comm[19])      # field 22 of stat; 'state' is after_comm[0]
            if boot:
                started_ms = int((boot + start_ticks / float(ticks)) * 1000)
        except (OSError, IndexError, ValueError):
            pass
        rows.append({"ProcessId": int(name), "CreationDate": "/Date(%d)/" % started_ms,
                     "CommandLine": cmd})
    return rows


def _cim_rows(where, strict):
    """Live processes matching a PowerShell Where-Object clause, as dicts.

    Off Windows (a Linux cloud VM) the same rows come from /proc, matched on the substrings the
    clause tests for with -like '*text*' (_proc_rows).
    """
    if not _on_windows() and not os.environ.get("LANE_STATUS_PS_EXE"):
        return _proc_rows(re.findall(r"-like '\*(.*?)\*'", where), strict,
                          either=" -or " in where)
    script = ("try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}; "
              "Get-CimInstance Win32_Process | Where-Object { %s } | "
              "Select-Object ProcessId, CreationDate, CommandLine | ConvertTo-Json -Depth 3"
              % where)
    try:
        r = subprocess.run(_ps() + [script], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=120 if strict else None,
                           creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as e:
        if strict:
            raise ScanError("could not run PowerShell: %s" % e)
        raise
    if strict and r.returncode != 0:
        raise ScanError("PowerShell exited %d: %s"
                        % (r.returncode, (r.stderr or "").strip()[:300]))
    out = (r.stdout or "").lstrip("\ufeff").strip()
    if not out:
        return []
    try:
        rows = json.loads(out, strict=False)
    except ValueError as e:
        if strict:
            raise ScanError("could not parse the process list: %s" % e)
        raise
    if isinstance(rows, dict):
        rows = [rows]
    return rows


def watched_ids_in(cmd):
    """The lane ids a `lane_status.py --wait` command line is watching, or an empty set.
    """
    m = WATCH_ARG.search(cmd or "")
    if not m:
        return set()
    ids = set()
    for tok in m.group(1).split():
        tok = tok.strip("\"'")
        if tok.startswith("-"):
            break
        parts = re.split(r"[;&|<>()`]", tok, 1)
        found = LANE_TOKEN.findall(parts[0])
        if not found:
            break
        ids.update(found)
        if len(parts) > 1:
            break
    return ids


def watched_lanes():
    """{lane_id} named by a live `lane_status.py --wait` process.

    Raises ScanError when the process list cannot be read. It never returns an
    empty set for a failed scan: an empty set means "looked, and no watcher".
    """
    rows = _cim_rows("$_.CommandLine -like '*lane_status*' -and "
                     "$_.CommandLine -like '*--wait*'", strict=True)
    out = set()
    for r in rows:
        out |= watched_ids_in(r.get("CommandLine") or "")
    return out


def cim_date(v):
    """ConvertTo-Json renders a CIM datetime as /Date(<epoch-ms>)/."""
    s = str(v or "")
    m = re.search(r"/Date\((\d+)", s)
    if not m:
        return s[:19]
    t = datetime.datetime.fromtimestamp(int(m.group(1)) / 1000)
    return f"{t:%Y-%m-%d %H:%M:%S}"


_COMMIT_CMD = re.compile(r"orchdoc\.py\b.*?\scommit\b", re.S)
_ENV_MARK = re.compile(r"ORCHDOC_LANE=(o\d+L\d+(?:\.\d+)*)\s*$")
_ENV_MOST = 256 * 1024


def _win_environ(pid):
    """The "NAME=value" strings of process `pid` on 64-bit Windows, read from its memory
    (Win32_Process has no environment): PEB -> ProcessParameters (+0x20) -> Environment (+0x80),
    EnvironmentSize (+0x3F0). Empty when it cannot be read."""
    import ctypes
    from ctypes import wintypes
    if ctypes.sizeof(ctypes.c_void_p) != 8:
        return []
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                                wintypes.ULONG, ctypes.c_void_p]
    handle = k32.OpenProcess(0x0400 | 0x0010, False, int(pid))   # query information, read memory
    if not handle:
        return []

    def read(address, size):
        buf, got = ctypes.create_string_buffer(size), ctypes.c_size_t()
        if not k32.ReadProcessMemory(handle, address, buf, size, ctypes.byref(got)):
            raise OSError("cannot read process %s" % pid)
        return buf.raw[:got.value]

    def number(address):
        return int.from_bytes(read(address, 8), "little")

    try:
        basic = (ctypes.c_void_p * 6)()                          # PROCESS_BASIC_INFORMATION
        if ntdll.NtQueryInformationProcess(handle, 0, basic, ctypes.sizeof(basic), None) != 0:
            return []
        params = number(basic[1] + 0x20)
        size = min(number(params + 0x3F0), _ENV_MOST) & ~1
        return read(number(params + 0x80), size).decode("utf-16-le", "replace").split("\0")
    finally:
        k32.CloseHandle(handle)


def _env_lane(pid):
    """The lane id in process `pid`'s ORCHDOC_LANE, or None, also when it cannot be read."""
    try:
        if _on_windows():
            entries = _win_environ(pid)
        else:
            root = os.environ.get("LANE_STATUS_PROC_ROOT") or "/proc"
            with open(os.path.join(root, str(int(pid)), "environ"), "rb") as f:
                entries = f.read(_ENV_MOST).decode("utf-8", "replace").split("\0")
        for entry in entries:
            m = _ENV_MARK.match(entry)
            if m:
                return m.group(1)
    except Exception:
        pass
    return None


def running_lanes(strict=False, full=False):
    """{lane_id: {pid, started}} from the ORCHDOC_LANE marker on live processes: in the
    command line, or in the environment of a running `orchdoc.py commit`.

    --wait passes strict=True (a failed scan raises ScanError) and full=True
    (a sublane keeps its own dotted id, and a process that is itself a
    `lane_status.py --wait` is skipped). The skip matters when one shell command
    both launches a lane and starts the watcher: that shell carries the marker
    and stays alive for as long as the watcher does, so without the skip the
    watcher would count its own shell as the lane and never exit.
    """
    rows = _cim_rows("$_.CommandLine -like '*ORCHDOC_LANE=*' -or "
                     "$_.CommandLine -like '*orchdoc.py*'", strict)

    lanes = {}
    for r in rows:
        cmd = r.get("CommandLine") or ""
        m = LANE_MARK.search(cmd)
        found = m.group(1) if m else None
        if not found and _COMMIT_CMD.search(cmd):
            found = _env_lane(r.get("ProcessId"))
        if not found:
            continue
        if full and watched_ids_in(cmd):
            continue
        lane = found if full else found.split(".")[0]
        # env.exe and the bash wrapper both carry the marker; keep the oldest,
        # which is the one that was actually launched
        started = cim_date(r.get("CreationDate"))
        prev = lanes.get(lane)
        if prev is None or started < prev["started"]:
            lanes[lane] = {"pid": r.get("ProcessId"), "started": started}
    return lanes


AGENT_MAX_AGE = 30 * 60
AGENT_DONE_STOPS = ("end_turn", "stop_sequence")
AGENT_INTERRUPTED = "[Request interrupted"
_AGENT_FILE = re.compile(r"^agent-(.+?)(\.meta\.json|\.jsonl)$")
_TAIL_CHUNK = 64 * 1024
_TAIL_BUDGET = 32 * 1024 * 1024        # a tool result can be megabytes; past this, give up


def session_dir(transcript_path):
    """A session's folder - where its subagents are - from the Stop payload's transcript_path.

    The transcript is <projects dir>/<session id>.jsonl and the folder is that path without
    ".jsonl".
    """
    p = str(transcript_path)
    return p[:-len(".jsonl")] if p.lower().endswith(".jsonl") else p


def _read_or_none(path, limit=None):
    """A file's bytes (at most `limit`), or None when it does not exist. Any other OSError is a
    failed scan: an unreadable file must not read as an absent one."""
    try:
        with open(path, "rb") as f:
            return f.read() if limit is None else f.readline(limit)
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ScanError("could not read %s: %s" % (path, e))


def _json_or_none(raw):
    try:
        val = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return val if isinstance(val, dict) else None


def _record_text(rec):
    """The text of a transcript record's message: a string content, or its text blocks joined."""
    msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    c = msg.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b.get("text") or "" for b in c
                         if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _agent_lane_id(meta_path, transcript_path):
    """The lane id an Agent-tool subagent was started as, or None when it names none.
    """
    meta = _json_or_none(_read_or_none(meta_path) or b"")
    if meta:
        m = LANE_TOKEN.search(str(meta.get("description") or ""))
        if m:
            return m.group(1)
    first = _json_or_none(_read_or_none(transcript_path, limit=8 * 1024 * 1024) or b"")
    if not first or first.get("type") != "user":
        return None
    line = next((ln for ln in _record_text(first).splitlines() if ln.strip()), "")
    m = LANE_TOKEN.search(line)
    return m.group(1) if m else None


def _last_message(path, chunk=_TAIL_CHUNK, budget=_TAIL_BUDGET):
    """The transcript's last user or assistant record, read backward from the end; None when it
    has none yet. Attachments, system records and unparseable lines (one being written as this
    reads) are skipped. Each line is joined once however many chunks it spans."""
    def message(raw):
        rec = _json_or_none(raw.strip()) if raw.strip() else None
        return rec if rec and rec.get("type") in ("user", "assistant") else None

    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return None
    except OSError as e:
        raise ScanError("could not read %s: %s" % (path, e))
    with f:
        f.seek(0, os.SEEK_END)
        pos = f.tell()
        pieces = []                    # the newest unfinished line, as chunks, newest first
        spent = 0
        while pos > 0:
            if spent >= budget:
                raise ScanError("no user or assistant record in the last %d bytes of %s"
                                % (spent, path))
            step = min(chunk, pos)
            pos -= step
            f.seek(pos)
            block = f.read(step)
            spent += step
            end = len(block)
            while True:
                nl = block.rfind(b"\n", 0, end)
                if nl < 0:
                    pieces.append(block[:end])
                    break
                pieces.append(block[nl + 1:end])
                rec = message(b"".join(reversed(pieces)))
                pieces = []
                if rec:
                    return rec
                end = nl
        return message(b"".join(reversed(pieces)))


def agent_finished(rec):
    """True when a transcript's last user or assistant record ends the subagent's work."""
    if not rec:
        return False                   # nothing but its setup records yet: it has just started
    if rec.get("type") == "assistant":
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        return bool(rec.get("isApiErrorMessage")) or msg.get("stop_reason") in AGENT_DONE_STOPS
    return _record_text(rec).lstrip().startswith(AGENT_INTERRUPTED)


BG_MAX_AGE = 2 * 60 * 60
_BG_STARTED = re.compile(r"^Command running in background with ID: (\w+)")
_BG_REPORTED = re.compile(r"<tool-use-id>([^<\s]+)</tool-use-id>")


def _unreported_commands(records):
    """The run_in_background commands in a transcript's records that no later task notice names
    and no TaskStop ended.

    A notice is read only where the harness writes one: a queued_command attachment, a
    queue-operation, or a user message's own text. A tool result that quotes one is not a notice.
    """
    asked, started = set(), {}                  # tool use ids; tool use id -> background task id
    for rec in records:
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        blocks = msg.get("content") if isinstance(msg.get("content"), list) else []
        notice = ""
        if rec.get("type") == "assistant":
            for b in blocks:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                if inp.get("run_in_background"):
                    asked.add(b.get("id"))
                if b.get("name") in ("TaskStop", "KillShell"):
                    gone = inp.get("task_id") or inp.get("shell_id")
                    started = {k: v for k, v in started.items() if v != gone}
        elif rec.get("type") == "user":
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "tool_result" \
                        and b.get("tool_use_id") in asked:
                    body = b.get("content")
                    if isinstance(body, list):
                        body = "".join(x.get("text") or "" for x in body if isinstance(x, dict))
                    m = _BG_STARTED.match(str(body or ""))
                    if m:
                        started[b.get("tool_use_id")] = m.group(1)
            content = msg.get("content")
            notice = content if isinstance(content, str) else "\n".join(
                b.get("text") or "" for b in blocks
                if isinstance(b, dict) and b.get("type") == "text")
        elif rec.get("type") == "attachment":
            att = rec.get("attachment") if isinstance(rec.get("attachment"), dict) else {}
            if att.get("type") == "queued_command":
                notice = str(att.get("prompt") or "")
        elif rec.get("type") == "queue-operation":
            notice = str(rec.get("content") or "")
        for tid in _BG_REPORTED.findall(notice):
            started.pop(tid, None)
    return set(started)


def _waiting_on_background(folder, now=None):
    """{lane_id} of the Agent-tool subagents in `folder` whose turn ended while a background
    command of their own had not reported. A file that exists and cannot be read raises
    ScanError, as running_agent_lanes does: could not look."""
    now = time.time() if now is None else now
    sub = os.path.join(str(folder), "subagents")
    try:
        names = os.listdir(sub)
    except FileNotFoundError:
        return set()
    except OSError as e:
        raise ScanError("could not list %s: %s" % (sub, e))
    lanes = set()
    for name in names:
        m = _AGENT_FILE.match(name)
        if not m or m.group(2) != ".jsonl":
            continue
        transcript = os.path.join(sub, name)
        try:
            if now - os.path.getmtime(transcript) > BG_MAX_AGE:
                continue
        except FileNotFoundError:
            continue
        except OSError as e:
            raise ScanError("could not stat %s: %s" % (transcript, e))
        data = _read_or_none(transcript)
        if data is None or b"run_in_background" not in data:
            continue
        last = _last_message(transcript) or {}
        msg = last.get("message") if isinstance(last.get("message"), dict) else {}
        # Only a turn the agent ended itself waits: an API error or an interrupt is the end.
        if last.get("type") != "assistant" or last.get("isApiErrorMessage") \
                or msg.get("stop_reason") not in AGENT_DONE_STOPS:
            continue
        records = [r for r in map(_json_or_none, data.splitlines()) if r]
        if _unreported_commands(records):
            meta = os.path.join(sub, "agent-%s.meta.json" % m.group(1))
            lane = _agent_lane_id(meta, transcript)
            if lane:
                lanes.add(lane)
    return lanes


def running_agent_lanes(folder, now=None, max_age=AGENT_MAX_AGE):
    """{lane_id} of the subagents of the session in `folder` that are still running: those the
    Agent tool started, whose files are in <folder>/subagents/, and those inside the session's
    Workflow-tool runs, whose files are in <folder>/subagents/workflows/<run id>/ or in any
    folder below that.

    The same rules hold in every one of those folders. A subagent counts when its meta file's
    description, or failing that the first line of its prompt, names a lane id; its transcript
    does not show it finished (agent_finished); and its transcript, or its meta file when it has
    no transcript yet, was written in the last `max_age` seconds. Sublanes keep their dotted id.
    """
    now = time.time() if now is None else now
    sub = os.path.join(str(folder), "subagents")
    try:
        names = os.listdir(sub)
    except FileNotFoundError:
        return set()
    except OSError as e:
        raise ScanError("could not list %s: %s" % (sub, e))
    lanes = _running_among(sub, names, now, max_age) | _waiting_on_background(folder, now)
    root = os.path.join(sub, "workflows")
    runs = {}                          # run id -> its finished agents, or None when the run is over
    for here, _folders, files in os.walk(root, onerror=_unlisted):
        rel = os.path.relpath(here, root)
        run = None if rel == "." else rel.split(os.sep)[0]
        if run not in runs:
            runs[run] = set() if run is None else _finished_in_run(str(folder), root, run)
        if runs[run] is None:
            continue                   # the run is over: every agent in it has finished
        lanes |= _running_among(here, files, now, max_age, runs[run])
    return lanes


RUN_RUNNING = ("running", "started", "queued", "pending")


def _finished_in_run(folder, workflows, run):
    """The agent ids of Workflow run `run` that have finished, or None when the whole run has.

    `folder` is the session folder, `workflows` its subagents/workflows folder. A run has ended
    when <folder>/workflows/<run>.json exists with a status that is not a running one. Else an
    agent has finished when the run's journal.jsonl has a "result" line for it. A file that is
    missing says nothing; one that exists and cannot be read raises ScanError; a line that does
    not parse (one being written) is skipped.
    """
    summary = _json_or_none(_read_or_none(os.path.join(folder, "workflows", run + ".json")) or b"")
    status = summary.get("status") if summary else None
    if isinstance(status, str) and status.strip().lower() not in RUN_RUNNING:
        return None
    raw = _read_or_none(os.path.join(workflows, run, "journal.jsonl"))
    done = set()
    for line in (raw or b"").splitlines():
        rec = _json_or_none(line.strip()) if line.strip() else None
        if rec and rec.get("type") == "result" and rec.get("agentId"):
            done.add(str(rec["agentId"]))
    return done


def _unlisted(e):
    """os.walk's onerror under subagents/workflows/. os.walk skips a folder it cannot list
    unless this raises, so a folder that cannot be listed is a ScanError; one that does not exist
    (no workflows folder, or one removed since it was listed) adds nothing."""
    if not isinstance(e, FileNotFoundError):
        raise ScanError("could not list %s: %s" % (e.filename, e))


def _running_among(folder, names, now, max_age, finished=()):
    """{lane_id} of the running subagents whose files, named in `names`, are in `folder`, by the
    rules running_agent_lanes gives."""
    ids = sorted({m.group(1) for m in map(_AGENT_FILE.match, names) if m})
    lanes = set()
    for aid in ids:
        if aid in finished:
            continue                   # its run's journal holds its result
        meta = os.path.join(folder, "agent-%s.meta.json" % aid)
        transcript = os.path.join(folder, "agent-%s.jsonl" % aid)
        written = None
        for p in (transcript, meta):
            try:
                written = os.path.getmtime(p)
                break
            except FileNotFoundError:
                continue
            except OSError as e:
                raise ScanError("could not stat %s: %s" % (p, e))
        if written is None or now - written > max_age:
            continue
        lane = _agent_lane_id(meta, transcript)
        if lane and not agent_finished(_last_message(transcript)):
            lanes.add(lane)
    return lanes


def git(args, cwd):
    if not os.path.isdir(cwd):  # a repo that is not on this computer has nothing to report
        return ""
    return subprocess.run(["git"] + args, cwd=cwd, capture_output=True,
                          text=True,
                          encoding="utf-8", errors="replace", creationflags=NO_WINDOW).stdout


CLOUD_REF_PREFIX = "refs/remotes/origin/claude/"
CLOUD_START_REF = CLOUD_REF_PREFIX + "cloud-start/"
CLOUD_MAIN_REF = "refs/remotes/origin/main"
CLOUD_MAX_AGE = 24 * 3600              # a branch with no commit for a day is not a running lane
CLOUD_BRIEF = "CLOUD-TASK.md"
CLOUD_REPORT_DIR = "cloud-reports/"
CLOUD_BRIEF_LINES = 5                  # where a brief names its own lane
CLOUD_FETCH_TIMEOUT = 60
# The repository the cloud branches are read from: the checkout this file is in. Refs are shared
# by every worktree of a repository, so a worktree copy of this file reads the same refs.
CLOUD_REPO = os.path.dirname(os.path.abspath(__file__))


def _cloud_repos():
    """The other repositories a cloud lane can run in: each folder of the main workspace checkout
    with a `.git` folder of its own (no worktree) that holds an origin/claude/ ref.
    """
    root = os.path.dirname(os.path.dirname(CLOUD_REPO))
    try:
        with open(os.path.join(root, ".git"), encoding="utf-8") as f:   # a worktree: go to main's
            common = f.read().split("gitdir:", 1)[1].strip().replace(os.sep, "/")
        root = common.split("/.git/worktrees/", 1)[0]
    except (OSError, IndexError):
        pass
    found = []
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    for name in names:
        gd = os.path.join(root, name, ".git")
        if not os.path.isdir(gd):
            continue
        has = os.path.isdir(os.path.join(gd, "refs", "remotes", "origin", "claude"))
        if not has:
            try:
                with open(os.path.join(gd, "packed-refs"), encoding="utf-8") as f:
                    has = " " + CLOUD_REF_PREFIX in f.read()
            except (OSError, UnicodeDecodeError):
                has = False
        if has:
            found.append(os.path.join(root, name).replace(os.sep, "/"))
    return found


def _default_ref(repo):
    """origin's default branch in `repo` as a full ref: the GPU repository's is master."""
    try:
        with open(os.path.join(repo, ".git", "refs", "remotes", "origin", "HEAD"),
                  encoding="utf-8") as f:
            return f.read().split("ref:", 1)[1].strip()
    except (OSError, IndexError):
        return CLOUD_MAIN_REF


def _git_at(info):
    """`git`, or `git -C <repository>` for a lane outside the workspace, for a printed command."""
    return "git -C %s" % info["repo"] if info.get("repo") else "git"

try:
    from no_window import flags as _flags
except ImportError:  # a partial delivery must not take the tool down
    def _flags(extra=0):
        return extra


def _cloud_git(args, cwd=None, stdin=None, timeout=60):
    """stdout of one git command: bytes when `stdin` is given (the cat-file batch), else text.

    Raises ScanError on a failure, so that "could not read the refs" never reads as "no cloud
    lane is running". Tests replace this function.
    """
    try:
        r = subprocess.run(["git"] + list(args), cwd=cwd or CLOUD_REPO, input=stdin,
                           capture_output=True, timeout=timeout,
                           creationflags=_flags())
    except (OSError, subprocess.SubprocessError) as e:
        raise ScanError("git %s: %s" % (args[0], e))
    if r.returncode != 0:
        raise ScanError("git %s exited %d: %s" % (
            args[0], r.returncode, r.stderr.decode("utf-8", "replace").strip()[:300]))
    return r.stdout if stdin is not None else r.stdout.decode("utf-8", "replace")


def lane_in_brief(text):
    """The lane id a CLOUD-TASK.md names in its first lines, or None."""
    head = "\n".join((text or "").splitlines()[:CLOUD_BRIEF_LINES])
    m = LANE_TOKEN.search(head)
    return m.group(1) if m else None


_LANE_FILE = re.compile(r"o\d+L\d+(?:\.\d+)*")


def _sub_report(path, lane):
    """True when a cloud-reports/ path is named for a lane other than `lane` (or its sublane)."""
    stem = os.path.splitext(os.path.basename(path))[0]
    if not _LANE_FILE.fullmatch(stem):
        return False
    return stem.split(".")[0] != lane.split(".")[0]


def _is_report(path):
    name = path[len(CLOUD_REPORT_DIR):] if path.startswith(CLOUD_REPORT_DIR) else "/"
    stem, ext = os.path.splitext(name)
    return ("/" not in name and ext.lower() == ".md"
            and (not _LANE_FILE.match(stem) or bool(_LANE_FILE.fullmatch(stem))))


_BATCH_LANE = re.compile(r"(?m)^## Lane (o\d+L\d+(?:\.\d+)*) \(")


def _parse_batch(raw):
    """Contents from `git cat-file --batch` output, in request order; None for a missing object."""
    out, i = [], 0
    while i < len(raw):
        nl = raw.index(b"\n", i)
        header = raw[i:nl].split()
        i = nl + 1
        if len(header) == 3 and header[2].isdigit():
            size = int(header[2])
            out.append(raw[i:i + size].decode("utf-8", "replace"))
            i += size + 1                  # the content, then its trailing newline
        else:
            out.append(None)               # "<request> missing" (or ambiguous)
    return out


def cloud_lanes(repo=None, now=None, max_age=CLOUD_MAX_AGE):
    """_cloud_lanes_in() for `repo`, or for the workspace and every repository of _cloud_repos().

    A lane outside the workspace carries its repository's path as `repo`. ScanError for the
    workspace is raised. Another repository that cannot be read is left out: its lanes then read
    as not running, and it must not blind the check for all the others.
    """
    others = [] if repo else _cloud_repos()

    def read(other):
        try:
            return _cloud_lanes_in(other, now, max_age, _default_ref(other))
        except ScanError:
            return {}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(6) as pool:                # git waits; one after another took 3.7 s
        rest = [pool.submit(read, other) for other in others]
        lanes = _cloud_lanes_in(repo, now, max_age)
        rest = [f.result() for f in rest]
    for other, found in zip(others, rest):
        for one, info in found.items():
            if one not in lanes or info["committed"] > lanes[one]["committed"]:
                lanes[one] = dict(info, repo=other)
    return lanes


ORIGIN_PREFIX = "refs/remotes/origin/"


def _carries(ref, lane):
    return bool(re.search(r"(?<![0-9A-Za-z])%s(?![0-9A-Za-z]|\.\d)" % re.escape(lane),
                          ref[len(ORIGIN_PREFIX):]))


def _lane_branch_reports(lanes, others, repo, main_ref):
    """Finish each running lane whose report is on another origin branch named for it. A branch
    older than the lane's own start holds an earlier run's report, and is left out."""
    wanted = {}
    for lane, info in lanes.items():
        if info["report"]:
            continue
        for ref, when in others:
            if _carries(ref, lane) and when >= info["committed"] \
                    and ref != ORIGIN_PREFIX + info["branch"]:
                wanted.setdefault(ref, []).append(lane)
    if not wanted:
        return
    log = ["log", "--format=%x00%H%x09%S", "--name-only", "--no-renames", "--diff-filter=A"]
    source = None
    added = {}
    for line in _cloud_git(log + sorted(wanted) + ["--not", main_ref], repo).splitlines():
        if line.startswith("\x00"):
            source = line[1:].split("\t", 1)[-1].strip()
        elif line.strip() and source:
            added.setdefault(source, []).append(line.strip())
    for ref, when in sorted(others, key=lambda o: o[1]):     # the newest branch wins
        for lane in wanted.get(ref, ()):
            reports = sorted(p for p in added.get(ref, [])
                             if _is_report(p) and not _sub_report(p, lane))
            if reports:
                lanes[lane].update(branch=ref[len(ORIGIN_PREFIX):], report=True,
                                   reports=reports)


def _cloud_lanes_in(repo, now, max_age, main_ref=CLOUD_MAIN_REF):
    """{lane_id: {branch, report, reports, committed}} for the cloud lanes of the last day.

      branch     the session branch, as "claude/<name>" (fetch it as origin's refs/heads/<branch>)
      report     True once the branch added a file under cloud-reports/ outside origin/main,
                 or has no commit outside origin/main at all
      reports    the paths it added under cloud-reports/
      committed  the branch tip's committer time, epoch seconds

    Reads local refs only and never fetches. Three git processes (a fourth when a running lane
    has another branch named for it) whatever the number of
    branches: for-each-ref, one `cat-file --batch` for every brief, one `log` for every added
    file. When two branches name one lane (a relaunch), the newest branch wins. A session's own
    branch begins at its start branch's commit, so at equal times the start branch loses. Raises
    ScanError when git fails; it never returns {} for a failure.
    """
    now = time.time() if now is None else now
    refs = _cloud_git(["for-each-ref", "--format=%(objectname) %(committerdate:unix) %(refname)",
                       ORIGIN_PREFIX, main_ref], repo)
    recent, others, have_main = [], [], False
    for line in refs.splitlines():
        parts = line.split(" ", 2)
        if len(parts) != 3:
            continue
        sha, when, ref = parts
        if ref == main_ref:
            have_main = True
            continue
        try:
            when = int(when)
        except ValueError:
            continue
        if now - when > max_age:
            continue
        others.append((ref, when))
        if ref.startswith(CLOUD_REF_PREFIX):
            recent.append((ref, sha, when))
    if not recent:
        return {}

    batch = "".join("%s:%s\n" % (sha, CLOUD_BRIEF) for _, sha, _ in recent).encode()
    briefs = _parse_batch(_cloud_git(["cat-file", "--batch"], repo, stdin=batch))
    named = []
    for (ref, sha, when), brief in zip(recent, briefs):
        lane = lane_in_brief(brief) if brief is not None else None
        if lane:
            named.append((ref, lane, when, [x for x in _BATCH_LANE.findall(brief) if x != lane]))
    if not named:
        return {}

    # One log over every lane branch: the commits outside origin/main, each with the source ref
    # it was reached from (%S) and the files it added. --no-renames keeps a moved report an A.
    log = ["log", "--format=%x00%H%x09%S", "--name-only", "--no-renames", "--diff-filter=A"]
    log += [ref for ref, _, _, _ in named]
    if have_main:
        log += ["--not", main_ref]
    touched, added = set(), {}
    source = None
    for line in _cloud_git(log, repo).splitlines():
        if line.startswith("\x00"):
            source = line[1:].split("\t", 1)[-1].strip()
            touched.add(source)
        elif line.strip() and source:
            added.setdefault(source, []).append(line.strip())

    lanes = {}
    for ref, lane, when, inner in sorted(named, key=lambda n: n[0].startswith(CLOUD_START_REF)):
        filed = [p for p in added.get(ref, []) if _is_report(p)]
        for one in [lane] + inner:
            # for a lane of a batch: its own report, or the batch's summary, which is named for
            # the session or for the batch id; never the report of another lane of the batch
            siblings = {"%s%s.md" % (CLOUD_REPORT_DIR, x) for x in inner if x != one}
            reports = sorted(p for p in filed if p not in siblings
                             and not (_sub_report(p, one) and _sub_report(p, lane)))
            info = {"branch": ref[len("refs/remotes/origin/"):],
                    "report": bool(reports) or (have_main and ref not in touched),
                    "reports": reports, "committed": when}
            prev = lanes.get(one)
            if prev is None or when > prev["committed"]:
                lanes[one] = info
    if have_main:
        _lane_branch_reports(lanes, others, repo, main_ref)
    return lanes


def fetch_cloud_branch(branch, repo=None, timeout=CLOUD_FETCH_TIMEOUT, lane=None):
    """`git fetch origin <branch>` into its remote-tracking ref. True when it worked.
    """
    specs = ["+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch)]
    if lane:
        specs.append("+refs/heads/claude/*:refs/remotes/origin/claude/*")
    if lane and not branch.startswith(lane):
        specs.append("+refs/heads/%s*:refs/remotes/origin/%s*" % (lane, lane))
    try:
        _cloud_git(["fetch", "--quiet", "origin"] + specs, repo, timeout=timeout)
        return True
    except ScanError:
        return False


def fetch_cloud_all(repo=None, timeout=CLOUD_FETCH_TIMEOUT):
    """Fetch every origin/claude/* branch, for a --wait id no local ref names yet."""
    try:
        _cloud_git(["fetch", "--quiet", "origin",
                    "+refs/heads/claude/*:refs/remotes/origin/claude/*"], repo, timeout=timeout)
        return True
    except ScanError:
        return False


CLOUD_FETCH_TRIES = 5                  # --wait: polls in a row with a failed fetch before exit 5


def _cloud_at_start(absent):
    """cloud_lanes() as --wait starts, fresh for every id in `absent` that is a cloud lane.

    An id no local ref names may be a lane launched a moment ago whose branch was never fetched
    here, so every origin/claude/* branch is fetched once. Each cloud lane's own branch is then
    fetched, so a lane that already reported is not waited on. Failures leave what the local
    refs say: a lane they cannot place is reported as not running, as before.
    """
    try:
        cloud = cloud_lanes()
    except Exception:
        cloud = {}
    if any(l not in cloud for l in absent) and fetch_cloud_all():
        try:
            cloud = cloud_lanes()
            if any(l not in cloud for l in absent) and [r for r in _cloud_repos()
                                                        if fetch_cloud_all(r)]:
                cloud = cloud_lanes()
        except Exception:
            pass
    mine = [l for l in absent if l in cloud]
    if mine:
        for l in mine:
            fetch_cloud_branch(cloud[l]["branch"], cloud[l].get("repo"), lane=l)
        try:
            cloud = cloud_lanes()
        except Exception:
            pass
    return dict(cloud)                 # cmd_wait updates entries; never the caller's dict


def artifacts(lane, repo):
    """Worktrees and branches whose name mentions this lane."""
    key = lane.lower()
    wts = [ln.split()[0] for ln in git(["worktree", "list"], repo).splitlines()
           if key in ln.lower()]
    brs = [ln.strip().lstrip("* ") for ln in git(["branch", "-a"], repo).splitlines()
           if key in ln.lower()]
    return wts, brs


def newest_file_mtime(paths):
    newest = None
    for p in paths:
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = [d for d in dirnames if d not in ("node_modules", ".git")]
            for fn in filenames:
                try:
                    t = os.path.getmtime(os.path.join(dirpath, fn))
                except OSError:
                    continue
                if newest is None or t > newest:
                    newest = t
    return newest


LOG_DIR = os.environ.get("TEMP") or os.environ.get("TMP") or "/tmp"
REPORT_FLOOR_BYTES = 1500


def finished_lanes(live):
    """Lanes with a log on disk and no live process, newest first."""
    out = []
    try:
        names = os.listdir(LOG_DIR)
    except OSError:
        return out
    for name in names:
        if not name.endswith(".log"):
            continue
        lane = name[:-4]
        if not re.fullmatch(r"o\d+L\d+", lane) or lane in live:
            continue
        p = os.path.join(LOG_DIR, name)
        try:
            out.append((os.path.getmtime(p), lane, os.path.getsize(p)))
        except OSError:
            continue
    out.sort(reverse=True)
    return out


def lane_finished(lane):
    """(True, how it is known) when `lane` is recorded finished, else (False, why not).
    """
    want = lane.lower()
    log = next((r for r in finished_lanes(()) if r[1].lower() == want), None)
    reported = log is not None and log[2] >= REPORT_FLOOR_BYTES
    try:
        cloud = next((i for k, i in cloud_lanes().items() if k.lower() == want), None)
    except Exception as e:
        return False, "the cloud branches could not be read (%s)" % e
    if cloud and not cloud["report"]:
        return False, "its cloud session has added no report as of the last fetch"
    if not cloud and not reported:
        return False, ("its log is too short to be a report" if log else
                       "it has no report log and no cloud report here")
    try:
        live = running_lanes(strict=True, full=True)
    except Exception as e:
        return False, "the process list could not be read (%s)" % e
    if any(k.lower().split(".")[0] == want for k in live):
        return False, "it has a live process"
    return True, "its cloud report" if cloud else "its report log, with no live process"


def print_finished(live, now):
    rows = finished_lanes(live)
    if not rows:
        return
    print()
    print("FINISHED - a log on disk with no live process, newest first:")
    for mtime, lane, size in rows[:8]:
        t = datetime.datetime.fromtimestamp(mtime)
        age = (now - t).total_seconds() / 60
        state = "REPORTED" if size >= REPORT_FLOOR_BYTES else "NO REPORT - it may have died"
        print(f"  {lane:<10} {state:<28} {age:6.0f} min ago  {size:>8} bytes")
    print()
    print("  \u26d4 A finished lane is NOT a blocker. If a closing block still")
    print("     names one, the blocker is stale - read the report.")


def cloud_report_lines(lane, info):
    """Lines saying where a cloud lane's report is and how to read it."""
    out = ["%s   cloud   branch %s" % (lane, info["branch"])]
    for p in info.get("reports") or []:
        out.append("   report    %s   read it: %s show origin/%s:%s"
                   % (p, _git_at(info), info["branch"], p))
    if info.get("report") and not info.get("reports"):
        out.append("   report    none added; the branch has no commit outside origin/main "
                   "(merged)")
    return out


def print_cloud(now):
    """The CLOUD section of the plain listing: lanes running in cloud sessions."""
    try:
        cloud = cloud_lanes()
    except Exception as e:
        print()
        print("CLOUD - could not read the origin/claude/* refs: %s" % e)
        return
    if not cloud:
        return
    print()
    print("CLOUD - session branches under origin/claude/ from the last 24 hours, as of the")
    print("last fetch (a lane that finished since then still reads as running):")
    for lane in sorted(cloud, key=lambda k: -cloud[k]["committed"]):
        info = cloud[lane]
        age = (now - datetime.datetime.fromtimestamp(info["committed"])).total_seconds() / 60
        state = "REPORTED" if info["report"] else "running (no report yet)"
        print("  %-10s cloud  %-24s %-36s last commit %4.0f min ago"
              % (lane, state, info["branch"], age))
        for p in info["reports"]:
            print("             report  %s" % p)
    print()
    print("  Fetch first for a fresh answer:")
    print("     git fetch origin '+refs/heads/claude/*:refs/remotes/origin/claude/*'")


# ---------------------------------------------------------------------------
# --wait
# ---------------------------------------------------------------------------

def _names_lane(name, lane):
    return re.search(r"(?<![0-9A-Za-z])%s(?![0-9])" % re.escape(lane), name, re.I) is not None


def _p(path):
    """A path for display - one separator style, not the mix os.path.join makes."""
    return str(path).replace("\\", "/")


def _say(msg=""):
    print(msg, flush=True)


def watch_command(lanes):
    """The exact command to (re)arm a watcher for these lanes."""
    return "python %s --wait %s" % (WATCH_SCRIPT, ",".join(lanes))


def parse_wait_ids(values):
    """Lane ids from `--wait a,b c`, in order, de-duplicated. ValueError on a bad id."""
    ids = []
    for v in values:
        for part in re.split(r"[,\s]+", v.strip()):
            if not part:
                continue
            if not LANE_FULL.fullmatch(part):
                raise ValueError(part)
            if part not in ids:
                ids.append(part)
    return ids


def scan_with_retry(tries=3, delay=5.0):
    """running_lanes(strict, full), retried. Raises ScanError after the last try."""
    last = None
    for i in range(tries):
        try:
            return running_lanes(strict=True, full=True)
        except Exception as e:          # ScanError, or anything the parse threw
            last = e
            if i + 1 < tries:
                time.sleep(delay)
    raise ScanError(str(last))


def _age(t, now):
    mins = (now - t) / 60.0
    return "%.0f min ago" % mins if mins < 120 else "%.1f h ago" % (mins / 60.0)


def _worktrees(lane, repos):
    """[(path, branch_or_None, repo)] for worktrees whose path or branch names the lane."""
    out = []
    for repo in repos:
        path, branch = None, None
        for ln in git(["worktree", "list", "--porcelain"], repo).splitlines() + [""]:
            if ln.startswith("worktree "):
                path, branch = ln[len("worktree "):].strip(), None
            elif ln.startswith("branch "):
                branch = ln[len("branch "):].strip().replace("refs/heads/", "", 1)
            elif not ln.strip() and path:
                if _names_lane(os.path.basename(path.rstrip("/\\")), lane) or \
                        (branch and _names_lane(branch, lane)):
                    out.append((path, branch, repo))
                path, branch = None, None
    return out


def _branches(lane, repo):
    """[(name, pushed_state)] for branches naming the lane. autosave/* is skipped as noise."""
    refs = git(["for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin"],
               repo).split()
    local = [r[len("refs/heads/"):] for r in refs if r.startswith("refs/heads/")]
    remote = [r[len("refs/remotes/origin/"):] for r in refs
              if r.startswith("refs/remotes/origin/") and not r.endswith("/HEAD")]
    out = []
    for b in local:
        if b.startswith("autosave/") or not _names_lane(b, lane):
            continue
        if b not in remote:
            out.append((b, "NOT PUSHED - no origin/%s" % b))
            continue
        counts = git(["rev-list", "--left-right", "--count", "%s...origin/%s" % (b, b)],
                     repo).split()
        if len(counts) == 2 and counts == ["0", "0"]:
            out.append((b, "pushed - origin/%s matches" % b))
        elif len(counts) == 2:
            out.append((b, "local is %s ahead, %s behind origin/%s (as of the last fetch)"
                        % (counts[0], counts[1], b)))
        else:
            out.append((b, "pushed state unknown"))
    for b in remote:
        if b in local or b.startswith("autosave/") or not _names_lane(b, lane):
            continue
        out.append(("origin/" + b, "pushed - no local branch"))
    return out


def _newest_file(paths):
    """(mtime, path) of the newest file under these directories, or None."""
    best = None
    for p in paths:
        for dirpath, dirnames, filenames in os.walk(p):
            dirnames[:] = [d for d in dirnames
                           if d not in ("node_modules", ".git", "dist", "build", ".next")]
            for fn in filenames:
                fp = os.path.join(dirpath, fn)
                try:
                    t = os.path.getmtime(fp)
                except OSError:
                    continue
                if best is None or t > best[0]:
                    best = (t, fp)
    return best


def _workspace_files(lane, skip):
    """[(kind, mtime, path)] in the workspace, two levels deep, whose name names the lane.

    Two levels covers mailboxes/<lane>.md, <group-dir>/<lane>-REPORT.md and the
    root-level <LANE>-REPORT-*.md files lanes have written so far.
    """
    found = []

    def consider(path, parent):
        name = os.path.basename(path)
        if not _names_lane(name, lane) or os.path.normcase(os.path.abspath(path)) in skip:
            return
        if os.path.basename(parent).lower() == "mailboxes":
            kind = "mailbox"
        elif "report" in name.lower():
            kind = "report"
        elif name.upper().startswith("LANE-"):
            kind = "seed"
        elif os.path.isdir(path):
            kind = "dir"
        else:
            kind = "file"
        try:
            found.append((kind, os.path.getmtime(path), path))
        except OSError:
            pass

    try:
        top = os.listdir(WORKSPACE)
    except OSError:
        return found
    for n in top:
        if n.startswith(".") or n == "node_modules":
            continue
        p = os.path.join(WORKSPACE, n)
        consider(p, WORKSPACE)
        if os.path.isdir(p) and not _names_lane(n, lane):
            try:
                kids = os.listdir(p)
            except OSError:
                continue
            for k in kids:
                if not k.startswith("."):
                    consider(os.path.join(p, k), p)
    order = {"report": 0, "mailbox": 1, "file": 2, "seed": 3, "dir": 4}
    found.sort(key=lambda r: (order[r[0]], -r[1]))
    return found


def print_lane_report(lane, repos, first_seen=None):
    """Everything to read about a lane that is no longer running."""
    now = time.time()
    _say("%s" % lane)
    if first_seen:
        _say("   ran       first seen running at %s" % first_seen)
    log = os.path.join(LOG_DIR, lane + ".log")
    if os.path.isfile(log):
        size = os.path.getsize(log)
        state = "REPORTED" if size >= REPORT_FLOOR_BYTES else "NO REPORT - it may have died"
        _say("   log       %s  %d bytes  %s  (%s)"
             % (_p(log), size, state, _age(os.path.getmtime(log), now)))
    else:
        _say("   log       none at %s" % _p(log))

    wts = _worktrees(lane, repos)
    for path, branch, repo in wts:
        _say("   worktree  %s  (repo %s, branch %s)"
             % (_p(path), os.path.basename(repo.rstrip("/")), branch or "detached"))
    if not wts:
        _say("   worktree  none found in %s" % ", ".join(os.path.basename(r.rstrip("/"))
                                                       for r in repos))
    any_branch = False
    for repo in repos:
        for name, state in _branches(lane, repo):
            any_branch = True
            _say("   branch    %s  [%s]  %s" % (name, os.path.basename(repo.rstrip("/")), state))
    if not any_branch:
        _say("   branch    none found")

    nf = _newest_file([p for p, _, _ in wts if os.path.isdir(p)])
    if nf:
        _say("   newest    %s  (%s)" % (_p(nf[1]), _age(nf[0], now)))

    skip = {os.path.normcase(os.path.abspath(p)) for p, _, _ in wts}
    files = _workspace_files(lane, skip)
    for kind, mtime, path in files[:12]:
        _say("   %-9s %s  (%s)" % (kind, _p(path), _age(mtime, now)))
    if len(files) > 12:
        _say("   ... and %d more files naming %s in the workspace" % (len(files) - 12, lane))
    if not any(k in ("report", "mailbox") for k, _, _ in files):
        _say("   report    no report or mailbox file names %s - read the log above" % lane)
    _say()


def cmd_wait(args):
    try:
        ids = parse_wait_ids(args.wait)
    except ValueError as e:
        print("lane_status --wait: %r is not a lane id" % str(e),
              file=sys.stderr)
        return 2
    if not ids:
        print("lane_status --wait: no lane ids given", file=sys.stderr)
        return 2
    repos = [args.repo] if args.repo else [r for r in WAIT_REPOS if os.path.exists(r + "/.git")]
    poll = max(0.5, float(args.poll))
    retry_delay = min(5.0, poll)
    t0 = time.time()
    deadline = t0 + float(args.max_hours) * 3600.0

    def scan():
        return scan_with_retry(tries=3, delay=retry_delay)

    def scan_failed(e):
        _say("LANE WATCHER ERROR  %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        _say("Could not read the process list after 3 tries: %s" % e)
        _say("Nothing is watching %s now. Check them by hand:" % ", ".join(ids))
        _say("   python %s" % WATCH_SCRIPT)
        _say("then re-arm in the background:")
        _say("   " + watch_command(ids))
        return EXIT_SCAN_FAILED

    try:
        live = scan()
        absent = [l for l in ids if l not in live]
        if absent:
            # A lane launched a moment ago may not have its process up yet - look once more.
            time.sleep(min(3.0, poll))
            live = scan()
            absent = [l for l in ids if l not in live]
    except ScanError as e:
        return scan_failed(e)

    cloud = _cloud_at_start(absent) if absent else {}
    cloud_ids = [l for l in absent if l in cloud and not cloud[l]["report"]]
    absent = [l for l in absent if l not in cloud_ids]

    first_seen = {l: live[l]["started"] for l in ids if l in live}
    if absent:
        running = [l for l in ids if l in live or l in cloud_ids]
        _say("LANE NOT RUNNING  %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        _say("=" * 74)
        for l in absent:
            if l in cloud:
                _say("%s was NOT RUNNING when this wait started - its cloud session branch %s "
                     "already carries a report." % (l, cloud[l]["branch"]))
            else:
                _say("%s was NOT RUNNING when this wait started - no process carries "
                     "ORCHDOC_LANE=%s, and no origin/claude/ branch from the last day names it."
                     % (l, l))
        _say("It either finished before the watcher was armed or never launched. "
             "Nothing was waited on.")
        _say()
        for l in absent:
            if l in cloud:
                for ln in cloud_report_lines(l, cloud[l]):
                    _say(ln)
                _say()
            else:
                print_lane_report(l, repos)
        if running:
            _say("STILL RUNNING: %s" % ", ".join(running))
            _say("   arm the watcher for them, in the background:")
            _say("   " + watch_command(running))
            _say()
        _say("READ ITS REPORT before anything else.")
        return EXIT_NEVER_RUNNING

    _say("WATCHING %s - exits when any of them stops running (poll %gs, cap %g h)"
         % (", ".join(ids), poll, float(args.max_hours)))
    for l in cloud_ids:
        _say("   %s is a cloud lane: fetching %s every %gs until it adds a report under %s"
             % (l, cloud[l]["branch"], poll, CLOUD_REPORT_DIR))
    local_ids = [l for l in ids if l not in cloud_ids]
    fetch_fails = 0

    while True:
        time.sleep(max(0.0, min(poll, deadline - time.time())))
        gone, cloud_gone = [], []
        if local_ids:
            try:
                live = scan()
                gone = [l for l in local_ids if l not in live]
                if gone:
                    # Confirm before waking anyone: one missed row must not read as an ended lane.
                    time.sleep(min(3.0, poll))
                    live = scan()
                    gone = [l for l in gone if l not in live]
            except ScanError as e:
                return scan_failed(e)
        if cloud_ids:
            ok = [fetch_cloud_branch(cloud[l]["branch"], cloud[l].get("repo"), lane=l)
                  for l in cloud_ids]
            try:
                now_cloud = cloud_lanes()
            except Exception:
                now_cloud, ok = None, ok + [False]
            fetch_fails = 0 if all(ok) else fetch_fails + 1
            if now_cloud is not None:
                for l in cloud_ids:
                    if l not in now_cloud:      # aged out of the last day, or the ref is gone
                        cloud_gone.append(l)
                    elif now_cloud[l]["report"]:
                        cloud[l] = now_cloud[l]
                        cloud_gone.append(l)
                    elif now_cloud[l]["branch"] != cloud[l]["branch"]:
                        cloud[l] = now_cloud[l]
                        _say("   %s is now on %s" % (l, cloud[l]["branch"]))
            if not cloud_gone and fetch_fails >= CLOUD_FETCH_TRIES:
                _say("LANE WATCHER ERROR  %s"
                     % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                _say("Could not fetch the cloud session branch of %s in %d polls in a row."
                     % (", ".join(cloud_ids), fetch_fails))
                _say("Nothing is watching %s now. Check by hand:" % ", ".join(ids))
                for l in cloud_ids:
                    g = _git_at(cloud[l])
                    _say("   %s fetch origin %s && %s ls-tree --name-only origin/%s %s"
                         % (g, cloud[l]["branch"], g, cloud[l]["branch"], CLOUD_REPORT_DIR))
                _say("then re-arm in the background:")
                _say("   " + watch_command(ids))
                return EXIT_SCAN_FAILED

        if gone or cloud_gone:
            ended = gone + cloud_gone
            running = [l for l in ids if l not in ended]
            waited = (time.time() - t0) / 60.0
            _say()
            _say("LANE ENDED  %s   (watched %s for %.0f min)"
                 % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ", ".join(ids), waited))
            _say("=" * 74)
            if gone:
                _say("No process carries ORCHDOC_LANE=%s any more. Ended does not mean done - a"
                     % ", ".join(gone))
                _say("lane that died leaves a short log and no report. Here is what it left:")
                _say()
                for l in gone:
                    print_lane_report(l, repos, first_seen.get(l))
            for l in cloud_gone:
                if cloud[l]["report"]:
                    _say("%s's cloud session branch now carries a report:" % l)
                else:
                    _say("%s's cloud session branch %s is no longer among the origin/claude/ "
                         "branches of the last day, with no report on it." % (l, cloud[l]["branch"]))
                for ln in cloud_report_lines(l, cloud[l]):
                    _say(ln)
                _say()
            if running:
                _say("STILL RUNNING: %s" % ", ".join(running))
                _say("   re-arm the watcher for them, in the background:")
                _say("   " + watch_command(running))
                _say()
            _say("READ ITS REPORT before anything else.")
            return EXIT_ENDED

        if time.time() >= deadline:
            _say()
            _say("LANE WATCHER CAP  %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            _say("=" * 74)
            for l in ids:
                wts = _worktrees(l, repos)
                nf = _newest_file([p for p, _, _ in wts if os.path.isdir(p)])
                last = ("last wrote a file %s" % _age(nf[0], time.time())) if nf \
                    else "no worktree file to date it by"
                _say("%s still running after %g h - check whether it is stuck (%s)"
                     % (l, float(args.max_hours), last))
            _say()
            _say("If they are working, re-arm the watcher in the background:")
            _say("   " + watch_command(ids))
            return EXIT_MAX_HOURS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=None,
                    help="repo to look for lane worktrees/branches in (status view default: "
                         "the workspace; --wait default: the workspace and "
                         "each repo in $LANE_STATUS_REPOS)")
    ap.add_argument("--wait", nargs="+", metavar="LANE",
                    help="block until ANY of these lanes stops running, then print what it "
                         "left. Run it with run_in_background so its exit wakes the session.")
    ap.add_argument("--poll", type=float, default=20.0, help="--wait: seconds between scans")
    ap.add_argument("--max-hours", type=float, default=6.0,
                    help="--wait: give up after this long with every lane still running")
    args = ap.parse_args()

    if args.wait:
        return cmd_wait(args)
    args.repo = args.repo or DEFAULT_REPO

    lanes = running_lanes()
    now = datetime.datetime.now()

    print(f"LANE STATUS  {now:%Y-%m-%d %H:%M:%S}")
    print("=" * 74)
    if not lanes:
        print("No headless lane is running.")
        print()
        print("That is a real answer, not a failure to look: it reads the")
        print("ORCHDOC_LANE marker off live processes, which every lane launch")
        print("is required to carry.")
        print_finished(lanes, now)
        print_cloud(now)
        return

    for lane in sorted(lanes):
        info = lanes[lane]
        wts, brs = artifacts(lane, args.repo)
        print(f"\n{lane}   pid {info['pid']}   started {info['started'][:19]}")
        if wts:
            for w in wts:
                print(f"   worktree  {w}")
        else:
            print("   worktree  none yet")
        if brs:
            for b in brs:
                pushed = " (pushed)" if b.startswith("remotes/origin/") else ""
                print(f"   branch    {b}{pushed}")
        else:
            print("   branch    none yet")

        mt = newest_file_mtime(wts) if wts else None
        if mt:
            age = (now - datetime.datetime.fromtimestamp(mt)).total_seconds() / 60
            print(f"   last wrote a file {age:.0f} min ago")
        elif wts:
            print("   no files written yet")

    print_finished(lanes, now)
    print()
    print(f"{len(lanes)} lane(s) alive. None of them appear in the Claude Desktop")
    print("session list - a headless `claude -p` run has no session row.")
    print_cloud(now)


if __name__ == "__main__":
    sys.exit(main())
