#!/usr/bin/env python3
"""It reads; it cannot write.

<!-- subject: orchestration -->

<!-- route-tags: fresh-eyes sweep lane read-only wrapper git show log gh pr view route allowlist -->

    python <scripts>/sweep_read.py git [-C <repo>] show|log|ls-tree|merge-base|rev-parse ...
    python <scripts>/sweep_read.py git [-C <repo>] cat-file -p <object>
    python <scripts>/sweep_read.py gh pr view <n> --repo <owner>/<repo> --json <fields>
    python <scripts>/sweep_read.py route <terms...>
    python <scripts>/sweep_read.py selftest    (built-in cases; runs nothing)

    <scripts> is the folder that holds these scripts.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    from no_window import flags
except ImportError:  # a partial delivery must not take the tool down
    def flags(extra=0):
        return extra

WORKSPACE = HERE.parent.parent          # .shared/scripts -> .shared -> the workspace
GIT_SUBCOMMANDS = ("show", "log", "ls-tree", "merge-base", "rev-parse", "cat-file")
# Long options that write, run a program, or move git somewhere else. An argument naming any of
# them - in full, abbreviated, or with a suffix - is refused.
REFUSED_LONG = ("output", "exec-path", "git-dir", "work-tree", "ext-diff", "textconv",
                "config-env", "namespace", "super-prefix", "open-files-in-pager")
# Exact long options that happen to be a prefix of a refused one and are safe as themselves:
# `--text` (treat files as text) is not `--textconv`. git matches an exact name before an
# abbreviation, so these mean what they say.
SAFE_EXACT = ("text",)
GH_OWNER = "<your-github-user>"
GIT_TIMEOUT = 60
GH_TIMEOUT = 60
ROUTE_TIMEOUT = 180
OUTPUT_CAP = 400_000                    # bytes of a command's output passed back to the lane


class Refused(Exception):
    """A command this wrapper will not run, with the reason."""


# ------------------------------------------------------------------------------ repos

_REPOS = {}


def citable_repos():
    """Repo roots `-C` may name: orchdoc.citable_repos(), plus the workspace itself."""
    if "citable" not in _REPOS:
        found = [WORKSPACE]
        try:
            import orchdoc                           # heavy: only loaded when needed
            found += list(orchdoc.citable_repos())
        except Exception as ex:                      # noqa: BLE001 - the workspace still works
            _REPOS["citable_error"] = "%s: %s" % (type(ex).__name__, str(ex)[:160])
        if _distinct(found) < MIN_CITABLE:
            _REPOS["citable_short"] = _distinct(found)
            for r in _glob_repos(_main_checkout_root()):
                if not any(_same(r, f) for f in found):
                    found.append(r)
            if _distinct(found) < MIN_CITABLE:
                return found
        _REPOS["citable"] = found
    return _REPOS["citable"]


# When discovery fails, orchdoc still returns its roots (the calling tree and the main
# checkout) and any external repos the workspace names, so a failed call from a worktree gives
# a handful of distinct paths. A workspace whose discovery works has many more, because every
# repo and linked worktree under the main checkout counts. 20 sits between the two. A workspace
# with fewer than 20 in all still works: it walks the main checkout itself on every call
# instead of caching the list.
MIN_CITABLE = 20


def _distinct(paths):
    return len({os.path.normcase(str(p)) for p in paths})


def _main_checkout_root():
    """The checkout that holds the sibling repos: the main one, even when run from a worktree."""
    try:
        p = subprocess.run(["git", "-C", str(WORKSPACE), "rev-parse", "--git-common-dir"],
                           capture_output=True, text=True, timeout=15, creationflags=flags())
        common = (p.stdout or "").strip()
        if p.returncode == 0 and common:
            return (pathlib.Path(WORKSPACE) / common).resolve().parent
    except Exception:                                # noqa: BLE001
        pass
    return pathlib.Path(WORKSPACE)


def _glob_repos(root):
    """Repo roots one or two levels under `root`, skipping node_modules.
    """
    out = []
    try:
        kids = list(pathlib.Path(root).iterdir())
    except Exception:                                # noqa: BLE001
        return out
    for d in kids:
        try:
            if d.name == "node_modules" or not d.is_dir():
                continue
            if (d / ".git").exists():
                out.append(d)
            for g in d.glob("*/.git"):
                if "node_modules" not in g.parts:
                    out.append(g.parent)
        except Exception:                            # noqa: BLE001
            pass
    return out


def _same(a, b):
    try:
        return os.path.normcase(str(pathlib.Path(a).resolve())) == \
            os.path.normcase(str(pathlib.Path(b).resolve()))
    except OSError:
        return False


def github_name(repo):
    """`<your-github-user>/<name>` from a repo's origin remote, or None."""
    try:
        p = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"],
                           capture_output=True, text=True, timeout=15, creationflags=flags())
    except Exception:                                # noqa: BLE001
        return None
    m = re.search(r"github\.com[:/]+(%s)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$" % GH_OWNER,
                  (p.stdout or "").strip(), re.I)
    return "%s/%s" % (GH_OWNER, m.group(2)) if (p.returncode == 0 and m) else None


def known_repos():
    """[(path, "<your-github-user>/<name>")] - every citable repo with a GitHub remote, worktrees left
    out. ONE list for the brief (which names them) and for `gh --repo` (which accepts them).
    """
    if "known" not in _REPOS:
        out, seen = [], set()
        for r in citable_repos():
            if ".worktrees" in pathlib.Path(r).parts or not (pathlib.Path(r) / ".git").is_dir():
                continue
            name = github_name(r)
            if name and name.lower() not in seen:
                seen.add(name.lower())
                out.append((pathlib.Path(r), name))
        if "citable" not in _REPOS:
            return out
        _REPOS["known"] = out
    return _REPOS["known"]


# ------------------------------------------------------------------------------ git

def _long_name(arg):
    return arg[2:].split("=", 1)[0].lower()


def check_git(args):
    """-> (repo, subcommand args). Raises Refused."""
    args = list(args)
    repo = WORKSPACE
    if args[:1] == ["-C"]:
        if len(args) < 2:
            raise Refused("-C needs a repo path")
        want = args[1]
        hit = [r for r in citable_repos() if _same(r, want)]
        if not hit:
            raise Refused("-C %s is not the workspace or a repo orchdoc.citable_repos() finds"
                          % want)
        repo, args = hit[0], args[2:]
    if not args:
        raise Refused("no git subcommand")
    sub, rest = args[0], args[1:]
    if sub not in GIT_SUBCOMMANDS:
        raise Refused("git %s is not allowed; only %s" % (sub, ", ".join(GIT_SUBCOMMANDS)))
    if sub == "cat-file" and (len(rest) != 2 or rest[0] != "-p" or rest[1].startswith("-")):
        raise Refused("only `git cat-file -p <object>` is allowed")
    for a in rest:
        low = a.lower()
        if low == "-c" or (low.startswith("-c") and not low.startswith("--")):
            raise Refused("%s is refused" % a)
        if low.startswith("--") and len(low) > 2:
            name = _long_name(a)
            if name in SAFE_EXACT:
                continue
            for bad in REFUSED_LONG:
                if name.startswith(bad) or bad.startswith(name):
                    raise Refused("%s is refused (it is, or abbreviates, --%s)" % (a, bad))
    return repo, [sub] + rest


def run_git(args):
    repo, cmd = check_git(args)
    env = dict(os.environ, GIT_PAGER="cat", PAGER="cat", GIT_TERMINAL_PROMPT="0",
               GIT_OPTIONAL_LOCKS="0")
    env.pop("GIT_EXTERNAL_DIFF", None)
    full = ["git", "--no-pager", "-c", "core.fsmonitor=false", "-C", str(repo)] + cmd
    return _run(full, env, GIT_TIMEOUT)


# ------------------------------------------------------------------------------ gh

def check_gh(args):
    """-> the gh argv. Raises Refused. Exactly `pr view <n> --repo <known> --json <fields>`."""
    args = list(args)
    if args[:2] != ["pr", "view"] or len(args) < 3 or not re.fullmatch(r"\d+", args[2]):
        raise Refused("only `gh pr view <number> --repo %s/<repo> --json <fields>`" % GH_OWNER)
    opts, i = {}, 3
    while i < len(args):
        a = args[i]
        if a in ("--repo", "-R", "--json") and i + 1 < len(args):
            opts["--repo" if a in ("--repo", "-R") else "--json"] = args[i + 1]
            i += 2
            continue
        raise Refused("gh option %s is not allowed" % a)
    names = set(n.lower() for _p, n in known_repos())
    repo = opts.get("--repo", "")
    if repo.lower() not in names:
        raise Refused("--repo %s is not a repo on this machine (%s)"
                      % (repo or "(missing)", ", ".join(sorted(names)) or "none found"))
    fields = opts.get("--json", "")
    if not re.fullmatch(r"[A-Za-z]+(?:,[A-Za-z]+)*", fields):
        raise Refused("--json needs a comma-separated list of field names")
    return ["gh", "pr", "view", args[2], "--repo", repo, "--json", fields]


def run_gh(args):
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_PAGER="cat", NO_COLOR="1")
    return _run(check_gh(args), env, GH_TIMEOUT)


# ------------------------------------------------------------------------------ route

def run_route(terms):
    if not terms:
        raise Refused("route needs search terms")
    # A child process, for the timeout; it calls route.cmd_ask directly (never route.main,
    # which is where `enrich` and `fixtures` are dispatched).
    return _run([sys.executable, str(pathlib.Path(__file__).resolve()), "--route-inner",
                 json.dumps(list(terms))], dict(os.environ), ROUTE_TIMEOUT)


def _route_inner(payload):
    import argparse
    import route
    route.USAGE_LOG = pathlib.Path(tempfile.gettempdir()) / "sweep-read-route-usage.jsonl"
    terms = [str(t) for t in json.loads(payload)]
    return route.cmd_ask(argparse.Namespace(terms=terms)) or 0


# ------------------------------------------------------------------------------ plumbing

def _run(cmd, env, timeout):
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, timeout=timeout,
                           creationflags=flags())
    except subprocess.TimeoutExpired:
        print("sweep_read: timed out after %ds" % timeout, file=sys.stderr)
        return 124
    except OSError as ex:
        print("sweep_read: could not run %s (%s)" % (cmd[0], ex), file=sys.stderr)
        return 127
    out = p.stdout or b""
    sys.stdout.buffer.write(out[:OUTPUT_CAP])
    if len(out) > OUTPUT_CAP:
        sys.stdout.write("\n[sweep_read: output cut at %d of %d bytes]\n" % (OUTPUT_CAP,
                                                                           len(out)))
    sys.stdout.flush()
    if p.stderr:
        sys.stderr.write(p.stderr.decode("utf-8", "replace")[:20000])
    return p.returncode


# ------------------------------------------------------------------------------ selftest

def selftest():
    """`sweep_read.py selftest`: the wrapper's refusals and passes on built-in cases. Exit 0 when
    every case holds; otherwise each case that did not, then "selftest FAILED", and exit 1.

    It runs no git, gh or route process and reads no repo. `-C` and `--repo` are checked against
    a fixture repo set in place of the cached repo lists, which are put back afterwards; and
    `_run` is replaced while it runs, so a check that wrongly passes a command fails the
    selftest instead of running the command."""
    import contextlib
    import io
    global _run
    base = pathlib.Path(tempfile.gettempdir()) / "sweep-read-selftest"
    repo, other = base / "repo", base / "other"
    name = "%s/example-repo" % GH_OWNER
    bad, count, ran = [], [0], []

    def refuses(label, fn, args):
        count[0] += 1
        try:
            got = fn(args)
        except Refused:
            return
        bad.append("not refused: %s -> %r" % (label, got))

    def passes(label, fn, args, want):
        count[0] += 1
        try:
            got = fn(args)
        except Refused as ex:
            bad.append("refused: %s (%s)" % (label, ex))
            return
        if got != want:
            bad.append("%s: got %r, wanted %r" % (label, got, want))

    def no_run(cmd, env, timeout):
        ran.append(cmd)
        return 0

    saved_repos, real_run = dict(_REPOS), _run
    _REPOS.clear()
    _REPOS.update(citable=[WORKSPACE, repo], known=[(repo, name)])
    _run = no_run
    try:
        for args in (["log", "-1", "--oneline"], ["show", "--text", "HEAD"],
                     ["cat-file", "-p", "HEAD"], ["merge-base", "--is-ancestor", "HEAD", "HEAD"],
                     ["ls-tree", "HEAD", "--", "docs"]):
            passes("git " + " ".join(args), check_git, args, (WORKSPACE, args))
        passes("git -C <a citable repo>", check_git, ["-C", str(repo), "rev-parse", "HEAD"],
               (repo, ["rev-parse", "HEAD"]))
        for label, args in (
                ("--output writes a file", ["log", "-1", "--output=x.py"]),
                ("--outp= abbreviates --output", ["log", "-1", "--outp=x.py"]),
                ("--output as two words", ["log", "-1", "--output", "x.py"]),
                ("-c sets config", ["log", "-1", "-c"]),
                ("-c joined to its value", ["log", "-1", "-ccore.pager=x"]),
                ("--exec-path", ["log", "--exec-path=x"]),
                ("--git-dir", ["log", "--git-dir=x"]),
                ("--work-tree", ["log", "--work-tree=x"]),
                ("--ext abbreviates --ext-diff", ["log", "-1", "--ext"]),
                ("--textconv", ["show", "HEAD", "--textconv"]),
                ("commit", ["commit", "-m", "x"]),
                ("push", ["push"]),
                ("a global option before the subcommand", ["--git-dir=x", "log"]),
                ("cat-file without -p", ["cat-file", "--batch"]),
                ("cat-file -p with an option", ["cat-file", "-p", "--batch"]),
                ("cat-file -p with two objects", ["cat-file", "-p", "HEAD", "HEAD"]),
                ("-C with no path", ["-C"]),
                ("-C a folder that is not citable", ["-C", str(other), "log"]),
                ("no subcommand", [])):
            refuses("git " + label, check_git, args)

        want = ["gh", "pr", "view", "12", "--repo", name, "--json", "title,state"]
        passes("gh pr view --repo --json", check_gh,
               ["pr", "view", "12", "--repo", name, "--json", "title,state"], want)
        passes("gh pr view -R --json", check_gh,
               ["pr", "view", "12", "-R", name, "--json", "title,state"], want)
        for label, args in (
                ("--web", ["pr", "view", "12", "--repo", name, "--web"]),
                ("no --json", ["pr", "view", "12", "--repo", name]),
                ("a repo not on this machine",
                 ["pr", "view", "12", "--repo", "someone/else", "--json", "title"]),
                ("a PR that is not a number", ["pr", "view", "main", "--repo", name, "--json", "title"]),
                ("pr merge", ["pr", "merge", "12", "--repo", name]),
                ("api", ["api", "repos/%s/pulls" % name]),
                ("an extra option",
                 ["pr", "view", "12", "--repo", name, "--json", "title", "--comments"]),
                ("--json that is not field names",
                 ["pr", "view", "12", "--repo", name, "--json", "title;rm"])):
            refuses("gh " + label, check_gh, args)
        refuses("route with no terms", run_route, [])

        # The whole command, as a lane types it: each is refused with exit 2 and runs nothing.
        for args in (["curl", "http://example.invalid"], [], ["route"], ["git", "push"],
                     ["git", "log", "--output=x.py"], ["gh", "api", "repos"]):
            count[0] += 1
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = main(args)
            if code != 2 or "refused" not in err.getvalue():
                bad.append("main(%r): exit %r, %r" % (args, code, err.getvalue()[:80]))
    except Exception as ex:      # noqa: BLE001 - a crash is a failed case, reported as one
        bad.append("the cases stopped: %s: %s" % (type(ex).__name__, ex))
    finally:
        _run = real_run
        _REPOS.clear()
        _REPOS.update(saved_repos)
    count[0] += 1
    if ran:
        bad.append("a command was passed to run: %r" % ran)
    for line in bad:
        print("  [FAIL] %s" % line)
    if bad:
        print("sweep_read selftest FAILED: %d of %d case(s)" % (len(bad), count[0]))
        return 1
    print("sweep_read selftest passed: %d case(s), nothing run" % count[0])
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--route-inner"] and len(argv) == 2:
        return _route_inner(argv[1])
    if argv == ["selftest"]:
        return selftest()
    tool, rest = (argv[0], argv[1:]) if argv else ("", [])
    try:
        if tool == "git":
            return run_git(rest)
        if tool == "gh":
            return run_gh(rest)
        if tool == "route":
            return run_route(rest)
        raise Refused("the first word must be git, gh or route")
    except Refused as ex:
        print("sweep_read: refused - %s" % ex, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
