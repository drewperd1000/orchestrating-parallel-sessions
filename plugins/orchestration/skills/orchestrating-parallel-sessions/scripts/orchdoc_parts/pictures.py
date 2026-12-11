# orchdoc part "pictures": lines moved unchanged from orchdoc.py, run there by _include("pictures"); not importable alone.
PICTURES_HEAD_RE = re.compile(
    r"^\*\*(?:Pictures|Screenshots|Mock-?ups)\s*:?\s*\*\*\s*:?\s*(.*)$", re.I)
PICTURES_LINE_RE = re.compile(
    r'^!\[[^\]\n]*\]\([^)\s]+(?:\s+(?:"[^"\n]*"|&quot;(?:(?!&quot;).)*&quot;))?\)$')
PICTURE_TYPES = {".png", ".jpg", ".jpeg", ".gif", ".webp"}   # the Reader's raster list
AUDIO_EMBED_TYPES = {".mp3", ".wav", ".m4a", ".ogg"}
_PAGE_URL_RE = re.compile(r"\b(?!file:)[a-z][a-z0-9+.-]*://\S+", re.I)
_PAGE_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]|(?<![\w.:/\\])/)?[\w.@~+%-]+(?:[\\/][\w.@~+% -]*?[\w.@~+%-])*\.html?(?![\w.])", re.I)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
_IMG_SRC_RE = re.compile(r"""\bsrc\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_IMG_ALT_RE = re.compile(r"""\balt\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_PAGE_READ_CAP = 5 * 1024 * 1024


def pictures_blocks(text):
    """The **Pictures:** blocks in `text` that the Reader will fold, as (heading, [image lines]).

    Stricter than the Reader on purpose: the heading must START a paragraph and the images
    must END it, so anything accepted here is folded there.
    """
    lines = text.splitlines()
    found = []
    for i, ln in enumerate(lines):
        if not PICTURES_HEAD_RE.match(ln.strip()):
            continue
        if i and lines[i - 1].strip() and not lines[i - 1].lstrip().startswith("#"):
            continue                       # joined to the paragraph above: not folded
        imgs, j = [], i + 1
        while j < len(lines) and lines[j].strip():
            if not PICTURES_LINE_RE.match(lines[j].strip()):
                imgs = []
                break
            imgs.append(lines[j].strip())
            j += 1
        if imgs:
            found.append((ln.strip(), imgs))
    return found


def page_pictures(page):
    """The local pictures an HTML page shows, as [(alt, absolute Path)], in page order.
    """
    try:
        if page.stat().st_size > _PAGE_READ_CAP:
            return []
        text = page.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    import urllib.parse
    out, seen = [], set()
    for tag in _IMG_TAG_RE.findall(text):
        m = _IMG_SRC_RE.search(tag)
        src = (m.group(1) if m and m.group(1) is not None else (m.group(2) if m else "")) or ""
        src = src.strip()
        if not src or re.match(r"^(?:[a-z][a-z0-9+.-]*:|/)", src, re.I):
            continue                       # remote, data:, or rooted at a server
        src = urllib.parse.unquote(re.split(r"[?#]", src, 1)[0])
        try:
            p = (page.parent / src).resolve()
        except (OSError, ValueError):
            continue
        if p.suffix.lower() not in PICTURE_TYPES or not p.is_file() or p in seen:
            continue
        seen.add(p)
        a = _IMG_ALT_RE.search(tag)
        alt = ((a.group(1) if a.group(1) is not None else a.group(2)) if a else "") or ""
        out.append((" ".join(alt.split()), p))
    return out


_PIC_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]|(?<![\w.:/\\])/)?[\w.@~+%-]+(?:[\\/][\w.@~+% -]*?[\w.@~+%-])*\.(?:png|jpe?g|gif|webp)"
    r"(?![\w.])", re.I)
_SHOWN_RE = re.compile(r"!\[[^\]\n]*\]\(([^)\s]+)[^)\n]*\)")
_ROOTS_CACHE = []


def _picture_roots(root=None):
    """Where a picture's path is taken relative to: this tree, then the shared checkout.

    The Reader serves the shared checkout, and a worktree has the same layout, so a picture
    saved in either gets the same relative path. Run from a worktree, a picture in the shared
    checkout is not "outside the workspace". Asked of git once per run.
    """
    if root is not None:
        return [Path(root).resolve()]
    if not _ROOTS_CACHE:
        roots = [Path(PROJECTS).resolve()]
        rc, common, _e = git(["rev-parse", "--path-format=absolute", "--git-common-dir"],
                             cwd=PROJECTS)
        if rc == 0 and common.strip():
            shared = Path(common.strip()).parent.resolve()
            if shared not in roots:
                roots.append(shared)
        _ROOTS_CACHE.extend(roots)
    return list(_ROOTS_CACHE)


def _local_file(raw, roots):
    """The existing file `raw` names: absolute as written, relative against each root."""
    import urllib.parse
    p = Path(urllib.parse.unquote(raw).replace("\\", "/"))
    for c in ([p] if p.is_absolute() else [r / p for r in roots]):
        try:
            c = c.resolve()
        except (OSError, ValueError):
            continue
        if c.is_file():
            return c
    return None


def _without_urls(text):
    return _PAGE_URL_RE.sub(" ", re.sub(r"file:///?", "", text, flags=re.I))


def picture_pages(text, root=None):
    """Each local HTML page `text` names that shows local pictures: [(as written, Path, pics)].
    """
    roots = _picture_roots(root)
    out, seen = [], set()
    for m in _PAGE_PATH_RE.finditer(_without_urls(text)):
        p = _local_file(m.group(0), roots)
        if p is None or p in seen:
            continue
        seen.add(p)
        pics = page_pictures(p)
        if pics:
            out.append((m.group(0), p, pics))
    return out


def pictures_not_shown(text, root=None):
    """Local picture files `text` names by path but never shows as an image: [(as written, Path)].

    A path counts as shown when the same file is the target of a `![alt](path)` anywhere in
    `text`, folded or not.
    """
    roots = _picture_roots(root)
    shown = set()
    for m in _SHOWN_RE.finditer(text):
        p = _local_file(m.group(1), roots)
        if p is not None:
            shown.add(p)
    out, seen = [], set()
    for m in _PIC_PATH_RE.finditer(_without_urls(_SHOWN_RE.sub(" ", text))):
        p = _local_file(m.group(0), roots)
        if p is None or p in shown or p in seen:
            continue
        seen.add(p)
        out.append((m.group(0), p))
    return out


def pictures_block_for(pics, what="", root=None):
    """The **Pictures:** block for [(alt, Path)], plus a line for each picture it cannot hold."""
    roots = _picture_roots(root)
    lines, left = ["**Pictures:** %s" % (what or "<say what they show>")], []
    for alt, p in pics:
        rel = None
        for r in roots:
            try:
                rel = p.resolve().relative_to(r).as_posix()
                break
            except ValueError:
                continue
        if rel is None:
            left.append("outside the workspace, so the Reader cannot show it: %s" % p)
            continue
        if re.search(r"[\s()]", rel):
            left.append("the path has a space or bracket, so the image line cannot hold it: %s"
                        % rel)
            continue
        alt = alt or re.sub(r"[-_]+", " ", p.stem)
        lines.append("![%s](%s)" % (alt.replace("]", ")").replace("[", "("), rel))
    return (lines if len(lines) > 1 else []), left


def cmd_pictures(args):
    """Print the **Pictures:** block for a page of pictures, or for a folder of them."""
    raw = args.path.replace("\\", "/")
    target = Path(raw)
    if not target.is_absolute():
        target = Path(raw) if Path(raw).exists() else Path(PROJECTS) / raw
    target = target.resolve()
    if target.is_dir():
        pics = [("", p) for p in sorted(target.iterdir())
                if p.is_file() and p.suffix.lower() in PICTURE_TYPES]
    elif target.is_file():
        pics = page_pictures(target)
    else:
        print("[REFUSE] no page or folder at %s" % target, file=sys.stderr)
        return 2
    if not pics:
        print("[REFUSE] %s holds no pictures the Reader can show (png, jpg, gif, webp, next to "
              "the page)" % target, file=sys.stderr)
        return 2
    block, left = pictures_block_for(pics, args.what)
    if block:
        print("\n".join(block))
    for why in left:
        print("[NOT IN THE BLOCK] %s" % why, file=sys.stderr)
    if left:
        print("  Copy those pictures into a folder of your own in the workspace (for example "
              "your-folder/<lane>-shots/), with no spaces in the names, and run "
              "this again.", file=sys.stderr)
    return 0 if block else 2


