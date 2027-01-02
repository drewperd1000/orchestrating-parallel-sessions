# orchdoc part "follow": lines moved unchanged from orchdoc.py, run there by _include("follow"); not importable alone.


def _republish_mirrors(landed):
    """After a landing that touched a mirrored tool or skill, write the copies from the ref.
    """
    try:
        import tool_drift
        watched = set(tool_drift.TOOLS)
    except Exception:
        return
    touched = [p for p in (landed or [])
               if Path(p).name in watched or Path(p).name == "SKILL.md"]
    if not touched:
        return
    print()
    print("  republishing %d mirrored file(s) from %s - the copy a session LOADS"
          % (len(touched), CANONICAL_REF))
    try:
        r = subprocess.run([sys.executable,
                            str(Path(__file__).resolve().parent / "tool_drift.py"),
                            "--sync", "--cache-only"],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=180, creationflags=flags())
        said = (r.stdout or "").splitlines()
        for l in said:
            if "sync: writes into" in l:
                print("   %s" % l.strip())
        tail = [l for l in said if "synced" in l or "still" in l]
        for l in tail[-3:]:
            print("   %s" % l.strip())
        if not tail:
            print("    (tool_drift reported no sync - the copies may already agree)")
    except Exception as e:
        print("    [warn] republish did not run (%s) - the landing STANDS; the mirrors are"
              % type(e).__name__)
        print("           where they were. Run `tool_drift.py --sync` when convenient.")


def non_markdown_doc_refusal(doc):
    """Why `commit --doc` must refuse `doc`, or None.
"""
    if Path(doc).suffix.lower() == ".md":
        return None
    return ("--doc must be a markdown OrchDoc (.md); %s is not. Override stamps are HTML "
            "comments and would break a code or data file. Land it with `--also %s` next to "
            "its OrchDoc, and put the attestation in the commit message."
            % (Path(doc).name, Path(doc).name))


EXIT_REJECTED = 3



#: Seconds `git checkout --detach` may take. A worktree far behind changes many files, and a
#: checkout killed part way leaves an index.lock and a half-moved tree, so this is generous.
FOLLOW_CHECKOUT_TIMEOUT = 600

FOLLOW_LOCK_TOUCH = 20


class _fl_keep_fresh:
    """Touch the lock file at `path` now and every FOLLOW_LOCK_TOUCH seconds until the block
    ends, so `_lock` in another command does not take this held lock for a crashed one."""

    def __init__(self, path):
        self.path, self.stop, self.thread = str(path), _threading.Event(), None

    def _touch(self):
        try:
            os.utime(self.path, None)
        except OSError:
            pass

    def _run(self):
        while not self.stop.wait(FOLLOW_LOCK_TOUCH):
            self._touch()

    def __enter__(self):
        self._touch()
        self.thread = _threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(timeout=5)
        return False


_FL_DROP_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
                "GIT_PREFIX")


def _fl_git(top, args, timeout=60, stdin=None):
    """git in `top`, pathspecs taken literally: (exit code, stdout, stderr) as UTF-8 text.
    `stdin` is bytes."""
    env = {k: v for k, v in os.environ.items() if k not in _FL_DROP_ENV}
    env["GIT_LITERAL_PATHSPECS"] = "1"
    p = subprocess.run(["git", "-C", str(top)] + list(args), input=stdin, env=env,
                       capture_output=True, timeout=timeout, creationflags=flags())
    return (p.returncode, p.stdout.decode("utf-8", "replace"),
            p.stderr.decode("utf-8", "replace").strip())


def _fl_norm(path):
    """`path` in the one form two spellings of a directory share: absolute, links resolved,
    and case and separators folded the way this OS folds them."""
    p = os.path.abspath(str(path))
    try:
        p = os.path.realpath(p)
    except (OSError, ValueError):
        pass
    return os.path.normcase(p)


def _fl_tracked_changes(top):
    """The repo paths `git status` shows changed, tracked files only (an untracked file is not
    counted), or None when git fails."""
    rc, out, _ = _fl_git(top, ["--no-optional-locks", "status", "--porcelain=v1", "-z", "--untracked-files=no"])
    if rc != 0:
        return None
    paths, fields, i = [], out.split("\0"), 0
    while i < len(fields):
        f = fields[i]
        i += 1
        if len(f) < 4:
            continue
        paths.append(f[3:])
        if "R" in f[:2] or "C" in f[:2]:
            # A rename or a copy carries the path it came from as the next field.
            if i < len(fields) and fields[i]:
                paths.append(fields[i])
            i += 1
    return paths


def _fl_err(err):
    """git's complaint in one line: its first two lines, since a line ending in ':' names the
    paths on the next one."""
    lines = [l.strip() for l in (err or "").splitlines() if l.strip()][:2]
    return (" ".join(lines) or "no reason given")[:200]


def _fl_list(items, n=3):
    items = list(items)
    return ", ".join(items[:n]) + (" and %d more" % (len(items) - n) if len(items) > n else "")


def _fl_q(s):
    """`s` quoted for a printed command line when it holds a space or a shell character."""
    s = str(s)
    return '"%s"' % s if re.search(r"[\s&;|()<>'\"]", s) else s


def _fl_disk_is(top, p, blob):
    """True when the file at repo path `p` hashes, by that path so filters apply, to `blob`.
    False when it differs, is missing or cannot be read, or when `blob` is None."""
    if not blob:
        return False
    try:
        data = (Path(top) / p).read_bytes()
    except OSError:
        return False
    rc, out, _ = _fl_git(top, ["hash-object", "--path", p, "--stdin"], stdin=data)
    return rc == 0 and out.strip() == blob


def _fl_put_back(top, saved, staged):
    """Write each saved file back byte for byte where it differs or is gone, and stage again
    the paths that were staged. Never raises."""
    for p, data in saved.items():
        f = Path(top) / p
        try:
            if not f.is_file() or f.read_bytes() != data:
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(data)
        except OSError:
            pass
    if staged:
        try:
            _fl_git(top, ["add", "--"] + list(staged))
        except Exception:  # noqa: BLE001 - a put-back that half works still beats raising
            pass


def follow_landed(worktree, rel, landed_sha, main_checkout=None, also=(), ref=None):
    """After a landing, move the worktree that ran it to the landed commit, when that loses nothing.

    Never raises: the landing has happened, so an error prints one line and the commit's result
    stands. Returns "moved", "left" or "error", for tests.
    """
    try:
        return _follow_landed(worktree, rel, landed_sha, main_checkout, also,
                              ref or CANONICAL_REF)
    except Exception as e:  # noqa: BLE001 - nothing after LANDED may turn the landing into exit 1
        print("  worktree: not moved - this step stopped on %s: %s. The landing above stands."
              % (type(e).__name__, str(e)[:160]), flush=True)
        return "error"


def _follow_landed(worktree, rel, landed_sha, main_checkout, also, ref):
    rc, top, err = _fl_git(worktree, ["rev-parse", "--show-toplevel"])
    top = top.strip()
    if rc != 0 or not top:
        print("  worktree: not moved - %s is not in a git worktree (%s)."
              % (worktree, (err.splitlines() or ["git gave no reason"])[0][:120]))
        return "error"
    paths = list(dict.fromkeys([rel] + [p for p in (also or ()) if p]))
    _, full, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "%s^{commit}" % landed_sha])
    _, head, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "HEAD"])
    full, head = full.strip(), head.strip()
    if not full or not head:
        print("  worktree: not moved - git could not resolve %s here."
              % ("HEAD" if full else "the landed commit %s" % str(landed_sha)[:10]))
        return "error"
    rc, _, _ = _fl_git(top, ["merge-base", "--is-ancestor", full, ref])
    if rc != 0:
        print("  worktree: not moved - %s is %s %s here, and this step moves a worktree only to"
              " a commit that has landed." % (full[:10], "not on" if rc == 1
                                              else "could not be checked against", ref))
        return "left" if rc == 1 else "error"
    head_blob, landed_blob = {}, {}
    for p in paths:
        rc, b, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "HEAD:%s" % p])
        head_blob[p] = b.strip() if rc == 0 and b.strip() else None
        rc, b, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "%s:%s" % (full, p)])
        landed_blob[p] = b.strip() if rc == 0 and b.strip() else None
    old = [p for p in paths if head_blob[p]]
    new = [p for p in paths if not head_blob[p]]
    g = "git -C %s" % _fl_q(top)

    def by_hand(reason, before=(), branch=None):
        print("  worktree: left at %s - %s. By hand:" % (head[:10], reason), flush=True)
        cmds = list(before)
        differ = [p for p in paths if not _fl_disk_is(top, p, landed_blob.get(p))]
        if differ:
            cmds += ["%s diff %s -- %s" % (g, full[:10], _fl_q(p)) for p in differ]
            for c in dict.fromkeys(cmds):
                print("      %s" % c)
            print("      Nothing here restores %s or moves HEAD: its copy on disk is not the one"
                  " that landed. Land that difference with `orchdoc.py commit`, or save it, first."
                  % _fl_list(differ))
            return "left"
        if old:
            cmds.append("%s checkout -- %s" % (g, " ".join(_fl_q(p) for p in old)))
        if new:
            # Not in HEAD (a picture that landed with the doc): drop the copy, the checkout
            # writes it back from the landed commit.
            names = " ".join(_fl_q(p) for p in new)
            cmds.append("%s rm -q --cached --ignore-unmatch -- %s" % (g, names))
            cmds.append("%s clean -q -f -- %s" % (g, names))
        # --no-overwrite-ignore: by default both commands delete an ignored file in the way.
        cmds.append("%s %s %s" % (g, "merge --ff-only --no-overwrite-ignore" if branch
                                  else "checkout --no-overwrite-ignore --detach", full))
        for c in cmds:
            print("      %s" % c)
        return "left"

    # 2. Never the main checkout.
    rc, wl, _ = _fl_git(top, ["worktree", "list", "--porcelain"])
    first = next((l[len("worktree "):].strip() for l in wl.splitlines()
                  if l.startswith("worktree ")), "")
    if rc != 0 or not first:
        print("  worktree: left as it is - git could not list this repo's worktrees, so this step"
              " cannot tell whether %s is the main checkout." % top)
        return "left"
    mains = [first, Path.home() / "<your-workspace>" if main_checkout is None else main_checkout]
    if _fl_norm(top) in {_fl_norm(m) for m in mains}:
        print("  worktree: left as it is - %s is the main checkout, whose HEAD this step never"
              " moves (deliver.py keeps its files current)." % top)
        return "left"
    # 1. A detached HEAD only.
    rc, branch, _ = _fl_git(top, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    if rc == 0:
        return by_hand("HEAD is on branch %s, and this step moves only a detached HEAD"
                       % branch.strip(), branch=branch.strip())
    if rc != 1:
        print("  worktree: not moved - git could not tell whether HEAD is detached here.")
        return "error"
    # 3. A fast-forward only.
    rc, _, _ = _fl_git(top, ["merge-base", "--is-ancestor", head, full])
    if rc != 0:
        return by_hand("HEAD %s the landed commit's ancestor, and moving it could leave commits"
                       " on no branch; see them first" % ("is not" if rc == 1 else
                                                           "could not be checked as"),
                       before=["%s log --oneline %s..%s" % (g, full[:10], head[:10])])
    # 4. No tracked change but the landed paths.
    changed = _fl_tracked_changes(top)
    if changed is None:
        print("  worktree: not moved - `git status` failed here.")
        return "error"
    others = [c for c in changed if c not in paths]
    if others:
        return by_hand("other tracked files have changes too (%s), and this step moves only a"
                       " worktree whose one change is what it landed" % _fl_list(others))
    # From here on the doc is held under the lock `add` takes (`_lock`), so an `add` running in
    # this worktree cannot write between the check that the disk holds the landed bytes and the
    # restore, which would overwrite that write. `_lock` raises SystemExit when it times out,
    # and `except Exception` would not catch that.
    lock = _lock(Path(top) / rel)
    try:
        lock.__enter__()
    except SystemExit:
        return by_hand("%s is locked by another orchdoc command right now, and moving under it"
                       " could undo that command's write" % rel)
    try:
        with _fl_keep_fresh(lock.path):
            return _fl_locked_move(top, paths, head, full, head_blob, old, new, g, by_hand)
    finally:
        lock.__exit__(None, None, None)


def _fl_locked_move(top, paths, head, full, head_blob, old, new, g, by_hand):
    """Steps 5 and 6 of `follow_landed`, then the move and its check. Runs under the doc's lock."""
    # 5. Each landed path holds the landed bytes, and nothing else is staged for it.
    saved, staged = {}, []
    for p in paths:
        rc, lb, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "%s:%s" % (full, p)])
        lb = lb.strip()
        if rc != 0 or not lb:
            print("  worktree: not moved - the landed commit %s holds no %s." % (full[:10], p))
            return "error"
        try:
            data = (Path(top) / p).read_bytes()
        except OSError as e:
            return by_hand("%s could not be read here (%s)" % (p, type(e).__name__))
        rc, db, _ = _fl_git(top, ["hash-object", "--path", p, "--stdin"], stdin=data)
        if rc != 0 or db.strip() != lb:
            return by_hand("%s on disk differs from the copy just landed, and restoring it would"
                           " lose that difference; look at it first" % p,
                           before=["%s diff %s -- %s" % (g, full[:10], _fl_q(p))])
        rc, ls, _ = _fl_git(top, ["ls-files", "--stage", "-z", "--", p])
        ents = [e.split("\t", 1)[0].split() for e in ls.split("\0") if e.strip()]
        if rc != 0 or len(ents) > 1 or any(len(e) != 3 or e[2] != "0" for e in ents):
            return by_hand("%s is in a merge conflict" % p)
        ib = ents[0][1] if ents else None
        if ib not in (head_blob[p], lb):
            return by_hand("%s has staged changes that are neither HEAD's copy nor the landed one"
                           % p)
        if ib and ib != head_blob[p]:
            staged.append(p)
        saved[p] = data
    # 6. Nothing untracked where the landed commit adds a file.
    rc, added, _ = _fl_git(top, ["diff", "--name-only", "-z", "--no-renames", "--diff-filter=A",
                                 head, full])
    if rc != 0:
        print("  worktree: not moved - git could not list what the landed commit adds.")
        return "error"
    blockers = [a for a in added.split("\0") if a and a not in paths
                and os.path.lexists(os.path.join(top, a))]
    if blockers:
        return by_hand("files the landed commit adds are already here, untracked (%s), and the"
                       " checkout would refuse or overwrite them; move them away first"
                       % _fl_list(blockers))

    # The move: each landed path back to HEAD's copy, then HEAD to the landed commit.
    try:
        if old:
            rc, _, err = _fl_git(top, ["checkout", "HEAD", "--"] + old)
            if rc != 0:
                raise RuntimeError("`git checkout HEAD -- <landed paths>` failed: %s"
                                   % _fl_err(err))
        if new:
            _fl_git(top, ["rm", "-q", "--cached", "--ignore-unmatch", "--"] + new)
            for p in new:
                os.remove(os.path.join(top, p))
        rc, _, err = _fl_git(top, ["checkout", "--quiet", "--no-overwrite-ignore", "--detach",
                                   full], timeout=FOLLOW_CHECKOUT_TIMEOUT)
        if rc != 0:
            raise RuntimeError("`git checkout --detach %s` failed: %s" % (full[:10], _fl_err(err)))
    except Exception as e:  # noqa: BLE001 - the files go back before anything is reported
        _, now, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "HEAD"])
        if now.strip() != full:
            _fl_put_back(top, saved, staged)
            print("  worktree: not moved - %s. Each landed file is back on disk as it was, and"
                  " HEAD is %s." % (e, now.strip()[:10] or "unreadable"), flush=True)
            return "error"
    _, now, _ = _fl_git(top, ["rev-parse", "--verify", "--quiet", "HEAD"])
    left = _fl_tracked_changes(top)
    if now.strip() != full:
        print("  worktree: not moved - after the checkout HEAD is %s, not the landed commit %s."
              % (now.strip()[:10] or "unreadable", full[:10]))
        return "error"
    if left:
        print("  worktree: moved from %s to the landed commit %s, but `git status` still shows"
              " tracked changes: %s." % (head[:10], full[:10], _fl_list(left)))
        return "moved"
    print("  worktree: moved from %s to the landed commit %s; `git status` %s." % (
        head[:10], full[:10], "could not be read" if left is None
        else "shows no tracked change, so the next `add` here starts clean"), flush=True)
    return "moved"


def _git_would_store_cr(data, rel):
    """
    True when the bytes still hold a CR once every CRLF is a LF (git never removes a lone CR),
    or when the hash `git hash-object --path rel` gives the bytes differs from the hash of the
    bytes with every CRLF turned into LF. They are equal only where git converts the line ends
    on the way in (core.autocrlf=true, or a `text` or `eol` attribute for `rel`), as on a
    default Git for Windows install, where a checkout or pull writes a doc back with CRLF.
    Any git failure counts as True, so a doc is refused rather than let through on a guess.
    """
    import subprocess as _sp
    lf = data.replace(b"\r\n", b"\n")
    if b"\r" in lf or not rel:
        return True

    def _hash(args, blob):
        try:
            p = _sp.run(["git", "-C", str(PROJECTS), "hash-object", "--stdin"] + args,
                        input=blob, capture_output=True, timeout=60, creationflags=flags())
        except (OSError, _sp.SubprocessError):
            return None
        out = p.stdout.decode("ascii", "replace").strip()
        return out if p.returncode == 0 and out else None

    filtered = _hash(["--path", rel], data)
    plain = _hash(["--no-filters"], lf)
    return filtered is None or plain is None or filtered != plain


def _carriage_return_refusal(doc, rel=None, data=None):
    raw = data
    if raw is None:
        try:
            raw = pathlib.Path(doc).read_bytes()
        except OSError:
            return ""
    pos = raw.find(b"\r")
    if pos < 0:
        return ""
    if rel and not _git_would_store_cr(raw, rel):
        return ""
    line_no = raw.count(b"\n", 0, pos) + 1
    return ("%s holds a carriage-return byte (Windows line endings); the first is on line %d. "
            "Landing it would rewrite every line.\n"
            "Convert it back, then run commit again:\n"
            "  python -c \"import pathlib; p=pathlib.Path(r'%s'); "
            "p.write_bytes(p.read_bytes().replace(b'\\r\\n', b'\\n').replace(b'\\r', b'\\n'))\""
            % (pathlib.Path(doc).name, line_no, str(doc)))
