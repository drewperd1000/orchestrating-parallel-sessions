"""
orchdoc.py runs a part, `<its folder>/orchdoc_parts/<name>.py`, with a line `_include("<name>")`
at column 0 (step 0, orchdoc.py `_include`, `PARTS_DIR_NAME`, `_INCLUDE_RE`). A part is reached by
that call, not by an `import`, so a tool that finds a script's code files by walking import
statements does not see it, and an import that moves into a part drops out of what the tool
finds. Every such walker calls `included_parts()` and treats each part exactly like an imported
module: it lists the part and walks the part's own imports.
"""
import re
from pathlib import Path

#: {script file name: the folder beside it that holds its parts}.
PARTS_DIRS = {"orchdoc.py": "orchdoc_parts", "render_orchdoc_reader.py": "reader_parts"}
#: An `_include` call. It starts at column 0 (orchdoc.py's _INCLUDE_RE).
INCLUDE_RE = re.compile(r'^_include\("([A-Za-z0-9_]+)"\)', re.M)


def included_names(text):
    """The part names `text` includes, in include order."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    return INCLUDE_RE.findall(text)


def included_parts(path, text=None):
    """[Path] of each part the script at `path` includes, in include order: `<folder>/<parts
    dir>/<name>.py`, as `_include` resolves it. A part whose file is missing is still listed (a
    caller that needs the file checks is_file). Empty for a script with no parts folder in
    PARTS_DIRS. `text` is the script's source when the caller has already read it."""
    path = Path(path)
    folder = PARTS_DIRS.get(path.name)
    if not folder:
        return []
    if text is None:
        try:
            text = path.read_bytes()
        except OSError:
            return []
    return [path.parent / folder / (name + ".py") for name in included_names(text)]


def included_rel(rel, text):
    """included_parts() for a repo-relative posix path `rel` ("a/b/orchdoc.py"): the parts' own
    repo-relative posix paths."""
    folder = PARTS_DIRS.get(rel.rsplit("/", 1)[-1])
    if not folder:
        return []
    base = rel.rsplit("/", 1)[0] + "/" if "/" in rel else ""
    return ["%s%s/%s.py" % (base, folder, name) for name in included_names(text)]


class PartError(ValueError):
    """A part that cannot be put back: missing, without its exact header, or nested."""


def part_header(script_name, name):
    """The header line (bytes, with its newline) that starts the part `name` of `script_name`."""
    stem = script_name[:-3] if script_name.endswith(".py") else script_name
    return ('# %s part "%s": lines moved unchanged from %s, run there by _include("%s"); '
            "not importable alone.\n" % (stem, name, script_name, name)).encode("utf-8")


#: A whole line that is an `_include` call and nothing else (its newline is kept apart).
INCLUDE_LINE = re.compile(rb'_include\("([A-Za-z0-9_]+)"\)')


def split_lines(data):
    """Lines of the bytes `data`, each with its newline; split on "\n" only, never on U+2028 or
    U+2029 (orchdoc.py holds both, and str.splitlines would split there)."""
    parts = data.split(b"\n")
    out = [p + b"\n" for p in parts[:-1]]
    if parts[-1]:
        out.append(parts[-1])
    return out


def include_line_name(line):
    if line.endswith(b"\r\n"):
        line = line[:-2]
    elif line.endswith(b"\n"):
        line = line[:-1]
    m = INCLUDE_LINE.fullmatch(line)
    return m.group(1).decode("ascii") if m else None


def assembled_source(path, data=None):
    """The bytes of the script at `path` with every `_include("x")` line replaced by part x's
    lines, its header line dropped. A script with no parts folder in PARTS_DIRS, or no
    include line, comes back as it is. Raises PartError for a part that is missing, does not
    start with exactly part_header(), or holds an `_include` line of its own."""
    path = Path(path)
    if data is None:
        data = path.read_bytes()
    folder = PARTS_DIRS.get(path.name)
    if not folder:
        return data
    out = []
    for line in split_lines(data):
        name = include_line_name(line)
        if name is None:
            out.append(line)
            continue
        part = path.parent / folder / (name + ".py")
        try:
            raw = part.read_bytes()
        except OSError as ex:
            raise PartError("%s includes %s/%s.py, which cannot be read (%s)"
                            % (path.name, folder, name, type(ex).__name__))
        head = part_header(path.name, name)
        crlf_head = head[:-1] + b"\r\n"
        if raw.startswith(head):
            moved = raw[len(head):]
        elif raw.startswith(crlf_head):
            moved = raw[len(crlf_head):]
        else:
            raise PartError("%s/%s.py does not start with its header line %r"
                            % (folder, name, head.decode("utf-8").rstrip("\n")))
        if any(include_line_name(sub) for sub in split_lines(moved)):
            raise PartError("%s/%s.py holds an _include line of its own; a part is one level "
                            "deep" % (folder, name))
        out.append(moved)
    return b"".join(out)


def assembled_text(path):
    """assembled_source() decoded as UTF-8, for a check that reads the script's own text."""
    return assembled_source(path).decode("utf-8")
