#!/usr/bin/env python3
"""Where the workspace is, resolved instead of hardcoded - so these tools can SHIP.

<!-- subject: infrastructure -->

<!-- route-tags: workspace path portable shippable root memory scripts resolve hardcoded
     claude home secrets worktrees main checkout project slug cloud linux second machine -->

The workspace comes from, most specific first: `$CLAUDE_WORKSPACE`; `git rev-parse
--show-toplevel`; walking up from this file, which lives at `<workspace>/.shared/scripts/`.
The memory dir can be set the same way, with `$CLAUDE_MEMORY_DIR`.

Import and use; never re-derive:

    from workspace_paths import WS, MEM, SCRIPTS

  name            variable                  default
  WS              CLAUDE_WORKSPACE          the tree the caller is in
  MAIN_CHECKOUT   (follows WS)              the main checkout of WS's repo: the parent of
                                            `git rev-parse --git-common-dir`; WS itself when WS
                                            is not a worktree
  CLAUDE_HOME     CLAUDE_HOME, then         Path.home() / ".claude"
                  CLAUDE_CONFIG_DIR
  MEM             CLAUDE_MEMORY_DIR         CLAUDE_HOME / projects / <project_slug(MAIN_CHECKOUT)>
                                            / memory; when CLAUDE_WORKSPACE chose WS, the main
                                            checkout of the workspace holding this file instead
  SECRETS_DIR     CLAUDE_SECRETS_DIR        MAIN_CHECKOUT / .shared / secrets; for a caller in
                                            another known project, that project's own folder
  TOOLS_CHECKOUT  CLAUDE_WORKSPACE (its     the main checkout holding THIS FILE, wherever the
                  main checkout)            caller is
  TOOLS_MEM       CLAUDE_MEMORY_DIR         the memory folder of TOOLS_CHECKOUT
  OWNER_KEYS_DIR   CLAUDE_SECRETS_DIR        TOOLS_CHECKOUT / .shared / secrets
  WORKTREES_ROOT  CLAUDE_WORKTREES_ROOT     MAIN_CHECKOUT / .worktrees
  SCRIPTS         (follows WS)              WS / .shared / scripts

    from workspace_paths import MAIN_CHECKOUT, CLAUDE_HOME, SECRETS_DIR, WORKTREES_ROOT

WS OR MAIN_CHECKOUT? They differ only when the caller runs inside a worktree.
  - WS is the tree you are working in: the files a commit from here carries, the index a
    pre-commit guard reads, the docs and indexes you regenerate.
  - MAIN_CHECKOUT is what exists once per machine and only in the main checkout: gitignored
    folders such as `<your-secrets-folder>`, `.git/hooks`, the sibling product repos, the worktrees
    folder, and the name of the memory folder.

MAIN_CHECKOUT OR TOOLS_CHECKOUT? In a session of another project MAIN_CHECKOUT is that project's
folder. A tool that serves every project finds its own scripts and sources with TOOLS_CHECKOUT.

CLI:  workspace_paths.py          every name, and whether WS is a real workspace (exit 0 or 1)
      workspace_paths.py --json   every name as a JSON object (exit 0)
"""
import os
import pathlib
import subprocess
try:
    from no_window import flags
except ImportError:  # a partial delivery must not take the tool down
    def flags(extra=0):
        return extra

_HISTORICAL_WS = pathlib.Path.home() / "<your-workspace>"

ENV_WORKSPACE = "CLAUDE_WORKSPACE"
ENV_MEMORY = "CLAUDE_MEMORY_DIR"
ENV_HOME = "CLAUDE_HOME"
ENV_CONFIG = "CLAUDE_CONFIG_DIR"        # Claude Code's own variable for the same folder
ENV_SECRETS = "CLAUDE_SECRETS_DIR"
ENV_WORKTREES = "CLAUDE_WORKTREES_ROOT"

SLUG_MAX = 200                          # Claude Code's limit before it cuts and adds a hash

# toplevel -> git common dir, from the single `git rev-parse` call _from_git() makes, so the
# main checkout costs no second git process in the usual case.
_COMMON = {}
_OWN = {}                               # __file__ -> _own_checkout(): asked twice per import


def _key(p):
    return os.path.normcase(os.path.normpath(str(p)))


def _git_lines(args, cwd=None):
    """stdout lines of `git <args>` run in `cwd`; None when git fails, is missing or times out."""
    try:
        p = subprocess.run(["git"] + list(args), cwd=None if cwd is None else str(cwd),
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=10, creationflags=flags())
    except Exception:
        return None
    if p.returncode != 0:
        return None
    return [line.strip() for line in p.stdout.splitlines()]


def _from_git(cwd=None):
    """The toplevel of the repo `cwd` (default: the process's) is in, or None."""
    lines = _git_lines(["rev-parse", "--show-toplevel", "--git-common-dir"], cwd)
    if not lines or not lines[0]:
        return None
    top = pathlib.Path(lines[0])
    if len(lines) > 1 and lines[1]:
        common = pathlib.Path(lines[1])
        if not common.is_absolute():    # git prints it relative to the directory it ran in
            common = pathlib.Path(cwd if cwd is not None else os.getcwd()) / common
        _COMMON[_key(top)] = common
    return top


def _from_file():
    # <workspace>/.shared/scripts/workspace_paths.py -> up three
    here = pathlib.Path(__file__).resolve()
    if here.parent.name == "scripts" and here.parent.parent.name == ".shared":
        return here.parent.parent.parent
    return None


def _env_path(name):
    """The variable's value as a Path when it is set and not empty, else None."""
    value = os.environ.get(name, "").strip()
    return pathlib.Path(os.path.expanduser(value)) if value else None


def _ws_override():
    """`$CLAUDE_WORKSPACE` as a Path when it names a folder that exists, else None."""
    env = os.environ.get(ENV_WORKSPACE)
    return pathlib.Path(env) if env and pathlib.Path(env).exists() else None


def resolve_workspace(cwd=None):
    override = _ws_override()
    if override is not None:
        return override
    for cand in (_from_git(cwd), _from_file()):
        # A repo root only counts as THE workspace if it looks like it - otherwise a script
        # run from inside a nested product repo would claim that repo as the workspace and
        # then look for DEV-DOCS-INDEX.md in it. Wrong root is worse than no root: it makes
        # every subsequent read confidently answer about the wrong tree.
        if cand and ((cand / ".shared").is_dir() or (cand / "DEV-DOCS-INDEX.md").exists()):
            return cand
    return _HISTORICAL_WS


def _main_from_porcelain(path):
    """The main working tree from `git worktree list --porcelain`, for a repo whose git dir is
    not a `.git` folder inside its working tree. None for a bare repo or on failure."""
    lines = _git_lines(["worktree", "list", "--porcelain"], cwd=path)
    if not lines or not lines[0].startswith("worktree "):
        return None
    if len(lines) > 1 and lines[1] == "bare":
        return None
    return pathlib.Path(lines[0][len("worktree "):])


def _read_first_line(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.readline().strip()
    except OSError:
        return None


def _common_from_files(path):
    """
    Walks up from `path` to the first `.git`, as git does. A `.git` FOLDER is the common dir.
    A `.git` FILE holds `gitdir: <git dir>` (absolute, or relative to the folder holding the
    file); a worktree's git dir holds a `commondir` file naming the common dir (relative to the
    git dir, usually `../..`). A git dir with no `commondir` (a submodule's) is its own common
    dir. None when no `.git` is found or a file cannot be read.
    """
    here = pathlib.Path(os.path.abspath(str(path)))
    for folder in [here] + list(here.parents):
        dotgit = folder / ".git"
        if dotgit.is_dir():
            return dotgit
        if not dotgit.is_file():
            continue
        line = _read_first_line(dotgit) or ""
        if not line.startswith("gitdir:"):
            return None
        gitdir = pathlib.Path(line[len("gitdir:"):].strip())
        if not gitdir.is_absolute():
            gitdir = folder / gitdir
        if not gitdir.is_dir():
            return None
        rel = _read_first_line(gitdir / "commondir")
        if not rel:
            return gitdir
        common = pathlib.Path(rel)
        return common if common.is_absolute() else gitdir / common
    return None


def main_checkout(path=None):
    """The main checkout of the repo that holds `path` (default: the workspace WS resolves to).

    The parent of `git rev-parse --git-common-dir`, so a worktree answers with the checkout it
    was made from. When git cannot answer (missing, timed out, refused), the same common dir is
    read from the `.git` and `commondir` files instead. `path` itself when it is not in a git
    repo or is not a directory.
    """
    path = pathlib.Path(path) if path is not None else resolve_workspace()
    if (path / ".git").is_dir():        # a main working tree: no git process needed
        return path
    common = _COMMON.get(_key(path))
    if common is None and path.is_dir():
        lines = _git_lines(["rev-parse", "--git-common-dir"], cwd=path)
        if lines and lines[0]:
            common = pathlib.Path(lines[0])
            if not common.is_absolute():
                common = path / common
            _COMMON[_key(path)] = common    # a second ask for this path starts no git process
        else:
            # Before this, a worktree counted as its own main checkout here, and MEM and
            # WORKTREES_ROOT followed it into the worktree.
            common = _common_from_files(path)
    if common is None:
        return path
    common = pathlib.Path(os.path.normpath(str(common)))
    if common.name.lower() == ".git":
        return common.parent
    return _main_from_porcelain(path) or path


def checkout_of(path):
    """The main checkout (a Path) of the workspace that holds `path`, found with NO git process.

    For a hook: pass `__file__`. The work is done by checkout_lookup.checkout_of, which imports
    only `os`, so a hook can call that directly and skip this module's import cost (a git
    process and pathlib, subprocess and ctypes). A path in no workspace gives
    `<home>/<your-workspace>`.
    """
    from checkout_lookup import checkout_of as _lookup
    return pathlib.Path(_lookup(path))


def resolve_main_checkout(cwd=None):
    """main_checkout() of the workspace that a caller running in `cwd` resolves to."""
    return main_checkout(resolve_workspace(cwd))


def resolve_claude_home():
    """`$CLAUDE_HOME`, else `$CLAUDE_CONFIG_DIR`, else `<home>/.claude`."""
    return (_env_path(ENV_HOME) or _env_path(ENV_CONFIG)
            or pathlib.Path.home() / ".claude")


def _java_hash(text):
    """JavaScript's `h = (h << 5) - h + charCodeAt(i) | 0` over the UTF-16 code units."""
    data = text.encode("utf-16-le", "surrogatepass")
    h = 0
    for i in range(0, len(data), 2):
        h = (h * 31 + (data[i] | (data[i + 1] << 8))) & 0xFFFFFFFF
    return h - 0x100000000 if h >= 0x80000000 else h


def _base36(n):
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        n, r = divmod(n, 36)
        out = digits[r] + out
        if not n:
            return out


def project_slug(path):
    """The folder name Claude Code gives the project at `path` under `<CLAUDE_HOME>/projects`.

    Pass the path as Claude Code sees it (a Windows path on Windows, a POSIX path on Linux);
    it is used exactly as given. Each character that is not an ASCII letter or digit becomes `-`.
    """
    text = os.fspath(path)
    slug = "".join(ch if ("a" <= ch <= "z" or "A" <= ch <= "Z" or "0" <= ch <= "9")
                   else ("--" if ord(ch) > 0xFFFF else "-") for ch in text)
    if len(slug) <= SLUG_MAX:
        return slug
    return "%s-%s" % (slug[:SLUG_MAX], _base36(abs(_java_hash(text))))


def memory_dir_for(project, claude_home=None):
    """`<claude_home>/projects/<project_slug(project)>/memory`; claude_home defaults to
    resolve_claude_home()."""
    home = pathlib.Path(claude_home) if claude_home is not None else resolve_claude_home()
    return home / "projects" / project_slug(project) / "memory"


_HISTORICAL_MEM = memory_dir_for(_HISTORICAL_WS, pathlib.Path.home() / ".claude")


def _memory_project(main):
    """The checkout whose slug names MEM: `main`, the main checkout of WS, unless
    `$CLAUDE_WORKSPACE` chose WS."""
    if _ws_override() is None:
        return main
    return main_checkout(_from_file() or _HISTORICAL_WS)


def _memory(main, home):
    env = os.environ.get(ENV_MEMORY)
    if env and pathlib.Path(env).exists():
        return pathlib.Path(env)
    return memory_dir_for(_memory_project(main), home)


def resolve_memory(cwd=None):
    """`$CLAUDE_MEMORY_DIR` when that folder exists, else the main checkout's memory folder
    (never moved by `$CLAUDE_WORKSPACE` alone)."""
    return _memory(resolve_main_checkout(cwd), resolve_claude_home())


def _own_checkout():
    """The main checkout of the workspace that holds THIS FILE, wherever the caller is. The answer
    of checkout_of(__file__), without importing checkout_lookup and with no git process."""
    if __file__ not in _OWN:
        _OWN[__file__] = _find_own_checkout()
    return _OWN[__file__]


def _find_own_checkout():
    top = _from_file()
    if top is None:
        return _HISTORICAL_WS
    common = _common_from_files(top) if (top / ".git").is_file() else None
    if common is not None:
        common = pathlib.Path(os.path.normpath(str(common)))
        if common.name.lower() == ".git":
            return common.parent
    return top


def resolve_tools_checkout():
    """`$CLAUDE_WORKSPACE`'s main checkout when it is set, else the one that holds this file."""
    override = _ws_override()
    return main_checkout(override) if override is not None else _own_checkout()


def _plainly_own(here, own):
    """Is `here` inside `own` with no sign of another project between them? It saves reading the
    project list (and loading json) on almost every import. A project kept inside `own` shows
    itself by its config file or its `-root` folder; a worktree of `own` carries `own`'s config."""
    d, own = os.path.realpath(here), _key(os.path.realpath(str(own)))
    while True:
        if _key(d) == own:
            return True
        if d.lower().endswith("-root"):
            return False
        if os.path.isfile(os.path.join(d, ".claude-project.json")):
            common = (_common_from_files(d) if os.path.isfile(os.path.join(d, ".git")) else None)
            if common is None or _key(common) != os.path.join(own, ".git"):
                return False
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


def _root_beside(path, config_name):
    """The session folder of a `<name>-root/<name>` layout that holds `path`, or None. For when
    the project list cannot be read: a scratch folder beside the session holds no config."""
    here = pathlib.Path(os.path.realpath(str(path)))
    for d in [here] + list(here.parents):
        if d.name.lower().endswith("-root"):
            session = d / d.name[:-len("-root")]
            if (session / config_name).is_file():
                return session
    return None


def other_project_root(cwd=None):
    """The session folder of the known project that holds `cwd` (default: the process's), when
    that is not the project these scripts live in; None otherwise. Starts no git process and
    never raises: this module is imported by hooks."""
    try:
        here = cwd if cwd is not None else os.getcwd()
        own = _own_checkout()
        if _plainly_own(here, own):
            return None
        import project_config
        project = project_config.project_for(here)
        root = (project["session_root"] if project
                else _root_beside(here, project_config.CONFIG_NAME))
        if not root or _key(root) == _key(own):
            return None
        return pathlib.Path(root)
    except Exception:                   # a partial delivery, or a current directory that is gone
        return None


def _secrets(main, cwd=None):
    chosen = _env_path(ENV_SECRETS)
    if chosen is not None:
        return chosen
    if _ws_override() is None or _key(main) == _key(_own_checkout()):
        main = other_project_root(cwd) or main
    return main / ".shared" / "secrets"


def resolve_secrets_dir(cwd=None):
    """Where the secrets folder is. A PATH ONLY: nothing here opens, lists or reads it."""
    return _secrets(resolve_main_checkout(cwd), cwd)


def resolve_owner_keys_dir():
    """Where the keys of the tools that serve every project are. A PATH ONLY, as above."""
    chosen = _env_path(ENV_SECRETS)
    if chosen is not None:
        return chosen
    return resolve_tools_checkout() / ".shared" / "secrets"


def _worktrees(main):
    return _env_path(ENV_WORKTREES) or main / ".worktrees"


def resolve_worktrees_root(cwd=None):
    """Where new worktrees go: `$CLAUDE_WORKTREES_ROOT`, else `<main checkout>/.worktrees`."""
    return _worktrees(resolve_main_checkout(cwd))


WS = resolve_workspace()
MAIN_CHECKOUT = main_checkout(WS)
CLAUDE_HOME = resolve_claude_home()
MEM = _memory(MAIN_CHECKOUT, CLAUDE_HOME)
SCRIPTS = WS / ".shared" / "scripts"
SECRETS_DIR = _secrets(MAIN_CHECKOUT)
TOOLS_CHECKOUT = resolve_tools_checkout()
TOOLS_MEM = _memory(TOOLS_CHECKOUT, CLAUDE_HOME)
OWNER_KEYS_DIR = resolve_owner_keys_dir()
WORKTREES_ROOT = _worktrees(MAIN_CHECKOUT)

NAMES = ("WS", "MAIN_CHECKOUT", "CLAUDE_HOME", "MEM", "SCRIPTS", "SECRETS_DIR", "OWNER_KEYS_DIR",
         "TOOLS_CHECKOUT", "TOOLS_MEM", "WORKTREES_ROOT")
ENV_NAMES = (ENV_WORKSPACE, ENV_MEMORY, ENV_HOME, ENV_CONFIG, ENV_SECRETS, ENV_WORKTREES)


if __name__ == "__main__":
    import json
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if sys.argv[1:] == ["--json"]:
        print(json.dumps({n: str(globals()[n]) for n in NAMES}, indent=1))
        sys.exit(0)
    print("workspace paths")
    for n in NAMES:
        p = globals()[n]
        # SECRETS_DIR and OWNER_KEYS_DIR: whether the path exists says nothing about what is in it
        print("  %-14s = %s   (exists=%s)" % (n, p, p.exists()))
    print()
    for v in ENV_NAMES:
        print("  env %-21s = %s" % (v, os.environ.get(v, "(unset)")))
    ok = WS.exists() and (WS / ".shared").is_dir()
    print("\n  [%s] resolved to a real workspace" % ("OK " if ok else "FAIL"))
    sys.exit(0 if ok else 1)
