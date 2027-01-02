# orchdoc part "repo_ref": lines moved unchanged from orchdoc.py, run there by _include("repo_ref"); not importable alone.
REPO_SHA_RE = re.compile(r"`(?:([A-Za-z0-9][\w-]*)/)?([A-Za-z][\w.-]*)@([0-9a-f]{7,40})`")
GH_COMMIT_TIMEOUT = 15          # seconds for one lookup
GH_COMMIT_BUDGET = 40           # seconds for all lookups of one check; past it: "could not check"
DEPLOYMENT_ID_RE = re.compile(r"\bdeployment\s+(?:ids?\s+)?$", re.I)
_GH_COMMITS_MEM = {}


def is_deployment_id(line, start, tok):
    """True when the backticked token opening at `start` of `line` is labelled a deployment id."""
    return len(tok) == 8 and bool(DEPLOYMENT_ID_RE.search(line[:start]))


def repo_shas(line):
    """[(owner or "", repo, sha)] cited in `line`. `origin/main@sha` and `main@sha` name a branch,
    not a repo, and are not read."""
    return [(o or "", n, s) for o, n, s in REPO_SHA_RE.findall(line)
            if SHA_HAS_LETTER.search(s) and o.lower() not in ("origin", "upstream")
            and (o or n.lower() not in ("main", "master", "production", "staging", "head"))]


def _slug_of_origin(repo):
    """(owner, name) from the origin URL of the clone at `repo`, or None."""
    rc, out, _err = git(["remote", "get-url", "origin"], cwd=repo)
    m = re.search(r"[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", (out or "").strip()) if rc == 0 else None
    return (m.group(1), m.group(2)) if m else None


def _gh_commits_path():
    return _shared_state.state_dir() / "github-commits.json"


def _gh_commit_known(key):
    """True when an earlier lookup found this commit. Only finds are kept: a commit that was not
    there may have been pushed since."""
    if key in _GH_COMMITS_MEM:
        return True
    try:
        data = json.loads(_gh_commits_path().read_text(encoding="utf-8"))
        return isinstance(data, dict) and key in data
    except (OSError, ValueError):
        return False


def _gh_commit_keep(key, full):
    _GH_COMMITS_MEM[key] = full
    try:
        p = _gh_commits_path()
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        data[key] = full
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name("%s.%d.tmp" % (p.name, os.getpid()))
        tmp.write_text(json.dumps(data, indent=0, sort_keys=True), encoding="utf-8")
        os.replace(str(tmp), str(p))
    except OSError:
        pass


def _run_gh(args, timeout):
    """(exit code, stdout, stderr) of `gh`. A test replaces this; nothing else starts gh here."""
    try:
        r = subprocess.run(["gh"] + args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=flags())
        return r.returncode, r.stdout or "", r.stderr or ""
    except (OSError, subprocess.SubprocessError) as ex:
        return 1, "", "%s: %s" % (type(ex).__name__, str(ex)[:120])


def github_commit(owner, name, sha, timeout=GH_COMMIT_TIMEOUT):
    """("found" | "missing" | "unknown", reason): does GitHub's `owner/name` hold commit `sha`?
    "missing" only on GitHub's own answer for a sha it does not have (HTTP 422, "No commit found
    for SHA"). A 404 means this sign-in sees no such repo, so it is "unknown", like a timeout."""
    key = "%s/%s@%s" % (owner.lower(), name.lower(), sha)
    if _gh_commit_known(key):
        return "found", ""
    rc, out, err = _run_gh(["api", "repos/%s/%s/commits/%s" % (owner, name, sha), "--jq", ".sha"],
                           timeout)
    full = out.strip()
    if rc == 0 and re.fullmatch(r"[0-9a-f]{40,64}", full) and full.startswith(sha):
        _gh_commit_keep(key, full)
        return "found", ""
    said = " ".join((err + " " + out).split())
    if "No commit found for SHA" in said:
        return "missing", "GitHub: no commit %s in %s/%s" % (sha, owner, name)
    if "HTTP 404" in said:
        return "unknown", "GitHub shows this sign-in no repo %s/%s" % (owner, name)
    return "unknown", "gh could not answer for %s/%s (%s)" % (owner, name, said[:120] or "rc=%s" % rc)


def repo_ref_findings(cites):
    """Findings for [(line, owner or "", repo, sha)], one lookup per distinct citation."""
    if not cites:
        return []
    clones = {}
    for r in citable_repos():
        if (r / ".git").exists():
            clones.setdefault(r.name.lower(), []).append(r)
    home, answers, out = None, {}, []
    deadline = time.monotonic() + GH_COMMIT_BUDGET
    for line, owner, name, sha in cites:
        key = (owner.lower(), name.lower(), sha)
        if key not in answers:
            answer, slug = None, None
            for r in clones.get(name.lower(), [])[:3]:
                found = _slug_of_origin(r)
                if owner and (not found or found[0].lower() != owner.lower()):
                    continue                    # a folder of the same name, another owner's repo
                slug = slug or found
                rc, _o, _e = git(["cat-file", "-e", "%s^{commit}" % sha], cwd=r)
                if rc == 0:
                    answer = ("found", "")
                    break
            if answer is None:
                left = deadline - time.monotonic()
                if home is None:
                    home = _slug_of_origin(PROJECTS) or ("", "")
                who = owner or (slug or home)[0]
                if not who:
                    answer = ("unknown", "no GitHub owner is known for %s; write owner/%s@%s"
                              % (name, name, sha))
                elif left <= 1:
                    answer = ("unknown", "the time for GitHub lookups ran out")
                else:
                    answer = github_commit(who, (slug or ("", name))[1], sha,
                                           min(GH_COMMIT_TIMEOUT, left))
            answers[key] = answer
        state, why = answers[key]
        cite = "%s%s@%s" % (owner + "/" if owner else "", name, sha)
        if state == "missing":
            out.append(Finding(
                "E-DEADREPOREF", line,
                "cited commit `%s` is not in that repo, on this machine or on GitHub" % cite, why))
        elif state == "unknown":
            out.append(Finding(
                "W-REPOREF", line,
                "could not check the cited commit `%s` - NOT reported as dead" % cite, why))
    return out


def _selftest_repo_ref():
    """Selftest fixture for E-DEADREPOREF and W-REPOREF with a stand-in for gh: a commit GitHub
    holds is silent, one it says it does not have is dead, an unreachable GitHub is W-REPOREF."""
    global _run_gh, citable_repos
    saved = _run_gh, citable_repos
    full = "abcdefab" * 5

    def fake(args, _timeout):
        sha = args[1].rsplit("/", 1)[1]
        if full.startswith(sha):
            return 0, full + "\n", ""
        if sha.startswith("dead"):
            return 1, "", "gh: No commit found for SHA: %s (HTTP 422)" % sha
        return 1, "", "error connecting to api.github.com"
    try:
        _run_gh, citable_repos = fake, lambda: []
        _GH_COMMITS_MEM["own/app@" + full[:9]] = full    # known: nothing is written to disk
        got = [(f.code, f.line) for f in repo_ref_findings([
            (1, "own", "app", full[:9]), (2, "own", "app", "deadbeef1"), (3, "own", "app", "facadefee")])]
    finally:
        _run_gh, citable_repos = saved
        _GH_COMMITS_MEM.pop("own/app@" + full[:9], None)
    return got == [("E-DEADREPOREF", 2), ("W-REPOREF", 3)]
