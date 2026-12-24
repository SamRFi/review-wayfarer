"""Reads the code a review page shows, straight from git or disk, never retyped.

A review source is one of:
  {"type": "worktree", "base": "HEAD"}      uncommitted changes (staged, unstaged, untracked) vs base
  {"type": "commit", "commit": "<sha>"}     one commit
  {"type": "range", "base": "<a>", "head": "<b>"}
"""
import pathlib
import re
import subprocess

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)")


class GitError(RuntimeError):
    pass


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed in {repo}:\n{result.stderr.strip()}")
    return result.stdout


def parse_unified(text):
    """Turns unified diff text into display lines with old (o) and new (n) line numbers."""
    lines, old, new, started = [], 0, 0, False
    for raw in text.splitlines():
        match = HUNK.match(raw)
        if match:
            old, new, started = int(match.group(1)), int(match.group(2)), True
            lines.append({"t": "hunk", "s": raw})
            continue
        if raw.startswith("Binary files"):
            lines.append({"t": "hunk", "s": "Binary file changed; content not shown."})
            continue
        if not started or raw.startswith("\\"):
            continue
        kind, body = raw[:1], raw[1:]
        if kind == "+":
            lines.append({"t": "add", "n": new, "s": body}); new += 1
        elif kind == "-":
            lines.append({"t": "del", "o": old, "s": body}); old += 1
        else:
            lines.append({"t": "ctx", "o": old, "n": new, "s": body}); old += 1; new += 1
    return lines


def is_untracked(repo, path):
    return bool(git(repo, "ls-files", "--others", "--exclude-standard", "--", path).strip())


def read_disk(repo, path):
    return (pathlib.Path(repo) / path).read_text(encoding="utf-8", errors="replace").splitlines()


def diff_lines(repo, source, path, context=6):
    kind = source["type"]
    if kind == "commit":
        return parse_unified(git(repo, "show", "--format=", f"-U{context}", source["commit"], "--", path))
    if kind == "range":
        return parse_unified(git(repo, "diff", f"-U{context}", source["base"], source["head"], "--", path))
    if kind == "worktree":
        if is_untracked(repo, path):
            # git diff ignores untracked files, so a new file is shown as all-added
            body = read_disk(repo, path)
            return [{"t": "hunk", "s": f"@@ new untracked file, {len(body)} lines @@"}] + \
                   [{"t": "add", "n": i, "s": s} for i, s in enumerate(body, start=1)]
        return parse_unified(git(repo, "diff", f"-U{context}", source.get("base", "HEAD"), "--", path))
    raise ValueError(f"Unknown review source type: {kind!r}")


def file_version(repo, source, path, side):
    """A whole file as it is after ("new") or before ("old") the reviewed change; None when it doesn't exist."""
    kind = source["type"]
    if kind == "commit":
        rev = source["commit"] if side == "new" else source["commit"] + "^"
    elif kind == "range":
        rev = source["head"] if side == "new" else source["base"]
    else:
        rev = None if side == "new" else source.get("base", "HEAD")
    try:
        lines = read_disk(repo, path) if rev is None else git(repo, "show", f"{rev}:{path}").splitlines()
    except (GitError, OSError):
        return None
    if lines and lines[0].startswith("\ufeff"):
        lines[0] = lines[0][1:]
    return lines


def changed_files(repo, source):
    """Every file the source changes, so a review can't silently leave one out."""
    kind = source["type"]
    if kind == "commit":
        out = git(repo, "show", "--name-only", "--format=", source["commit"])
    elif kind == "range":
        out = git(repo, "diff", "--name-only", source["base"], source["head"])
    else:
        out = git(repo, "diff", "--name-only", source.get("base", "HEAD")) + \
              git(repo, "ls-files", "--others", "--exclude-standard")
    return sorted({line.strip() for line in out.splitlines() if line.strip()})


def search_words(repo, source, words, files):
    """(path, line number, text) of every line that contains one of these whole words, in the version under review."""
    where = {"commit": [source.get("commit")], "range": [source.get("head")]}.get(source["type"], ["--untracked"])
    # One pattern, because git tries separate ones one by one; through stdin, because it can outgrow a command line.
    options, revision = (where, []) if source["type"] == "worktree" else ([], where)
    result = subprocess.run(["git", "-C", repo, "grep", "-n", "-I", "-w", "-E", *options, "-f", "-", *revision, "--", files],
                            input="|".join(words), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode > 1:                             # 1 only means: nothing found
        raise GitError(f"git grep failed in {repo}:\n{result.stderr.strip()}")
    prefix = len(revision[0]) + 1 if revision else 0      # "<revision>:path:line:text"
    found = [line[prefix:].split(":", 2) for line in result.stdout.splitlines()]
    return [(path, int(number), text) for path, number, text in found]


def describe(source):
    kind = source["type"]
    if kind == "commit":
        return f"commit {source['commit'][:7]}"
    if kind == "range":
        return f"{source['base'][:7]}..{source['head'][:7]}"
    return f"uncommitted changes vs {source.get('base', 'HEAD')}"
