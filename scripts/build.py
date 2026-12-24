"""Builds a self-contained, offline review page from a content.json.

    python build.py <path/to/content.json>           build review.html next to it
    python build.py <path/to/content.json> --check   build nothing; report whether the page is stale

Refuses (exit 1) when the review would silently miss or misstate something:
  - a changed line that no step tells, folds or lists with a reason
  - a changed file that is neither reviewed nor listed as unrelated
  - a coloured phrase that points at code that isn't there
  - a step that uses a card, column, colour or line that doesn't exist
  - a journey with a new revision that doesn't say what became different
--check also reports STALE when the code changed after the page was built.
"""
import argparse
import datetime
import fnmatch
import hashlib
import json
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from background import Background
from diff_source import changed_files, describe, diff_lines, file_version
from stories import Stories

SCRIPTS = pathlib.Path(__file__).parent
GIT_AT_ONCE = 8                                           # every file needs a few git calls; one by one is slow for big reviews


def load_files(content):
    def load(spec):
        kind = spec.get("kind", "diff")
        lines = diff_lines(content["repo"], content["source"], spec["path"], content.get("context_lines", 6)) if kind == "diff" else []
        return {"path": spec["path"], "kind": kind, "lines": lines}

    with ThreadPoolExecutor(GIT_AT_ONCE) as pool:
        return dict(zip(content["files"], pool.map(load, content["files"].values())))


def load_versions(content, files):
    """Source id ("A.n" now, "A.o" before) -> all lines of that version. Context files only have a now."""
    wanted = [(f"{key}.{side}", f["path"], version) for key, f in files.items() for side, version in (("n", "new"), ("o", "old"))
              if not (side == "o" and f["kind"] == "context")]
    with ThreadPoolExecutor(GIT_AT_ONCE) as pool:
        found = pool.map(lambda w: file_version(content["repo"], content["source"], w[1], w[2]), wanted)
        return {src: lines for (src, _, _), lines in zip(wanted, found) if lines is not None}


def changed_lines(files):
    """{(source id, line)}: added lines by their new number, removed lines by their old one."""
    return {(f"{key}.n", l["n"]) if l["t"] == "add" else (f"{key}.o", l["o"])
            for key, f in files.items() for l in f["lines"] if l["t"] in ("add", "del")}


def fingerprint(source, files):
    reviewed = {k: f["lines"] for k, f in files.items() if f["kind"] == "diff"}
    raw = json.dumps({"source": source, "files": reviewed}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def undeclared_changes(content):
    reviewed = {f["path"] for f in content["files"].values() if f.get("kind", "diff") == "diff"}
    patterns = [u["pattern"] for u in content.get("unrelated", [])]
    return [p for p in changed_files(content["repo"], content["source"])
            if p not in reviewed and not any(fnmatch.fnmatch(p, pattern) for pattern in patterns)]


def freshness(out_path, current):
    """What --check says about the page itself: (message when fine, problem when not)."""
    built = re.search(r'"fingerprint": "([0-9a-f]+)"', out_path.read_text(encoding="utf-8")) if out_path.exists() else None
    if not built: return None, "NOT BUILT: no review.html yet"
    if built.group(1) != current:
        return None, "STALE: the code changed after the page was built. Update the affected journeys, bump their 'rev', say what became different, rebuild."
    return "UP TO DATE: the page matches the current code.", None


def old_format(content, out_path, check):
    """Reviews from before the journeys (a map with nodes and lenses): their page still opens and can be checked."""
    if not check:
        print("NOT WRITTEN: this review uses the old map-and-lenses format. Its page still opens; to change it, write it as journeys.")
        return 1
    fine, problem = freshness(out_path, fingerprint(content["source"], load_files(content)))
    print(fine or problem)
    print("  Old format: only the freshness of the page was checked.")
    return 0 if fine else 1


def ranges(names):
    """["n4", "n5", "n9"] -> "n4-5, n9", so a long list of missing lines stays readable."""
    out = []
    for name in names:
        side, number = name[0], int(name[1:])
        if out and out[-1][0] == side and out[-1][2] == number - 1: out[-1][2] = number
        else: out.append([side, number, number])
    return ", ".join(f"{side}{a}" if a == b else f"{side}{a}-{b}" for side, a, b in out)


def build(content_path, check):
    content_path = pathlib.Path(content_path).resolve()
    content = json.loads(content_path.read_text(encoding="utf-8"))
    out_path = content_path.with_name("review.html")
    if "nodes" in content: return old_format(content, out_path, check)

    files = load_files(content)
    versions, changed = load_versions(content, files), changed_lines(files)
    background = Background(content["repo"], content["source"], files, versions, content.get("names", {}))
    stories = Stories(content, files, versions, changed, background)
    current = fingerprint(content["source"], files)

    coverage = stories.coverage()
    problems = list(stories.problems)
    problems += [f'UNTOLD {c["path"]}: {ranges(c["missing"])}' for c in coverage if c["missing"]]
    problems += [f"UNDECLARED CHANGE (review it or list it under 'unrelated'): {p}" for p in undeclared_changes(content)]

    if check:
        fine, problem = freshness(out_path, current)
        if fine: print(fine)
        else: problems.append(problem)
    elif problems:
        print(f"NOT WRITTEN: {out_path.name} keeps its previous version until the problems below are fixed.")
    else:
        for f, c in zip([f for f in files.values() if f["kind"] == "diff"], coverage): c["lines"] = f["lines"]
        data = {
            "meta": {"id": content["id"], "title": content["title"], "subject": content.get("subject", ""),
                     "source": describe(content["source"]), "fingerprint": current,
                     "built": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")},
            "colours": stories.colours, "journeys": stories.journeys, "rest": stories.rest, "marks": stories.marks,
            "files": coverage, "unrelated": content.get("unrelated", []), "ship": content.get("ship", []),
            "verification": content.get("verification", ""), "commands": content.get("commands", []),
            **background.for_page(versions, changed, stories.best_steps()),
        }
        payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
        template = (SCRIPTS / "template.html").read_text(encoding="utf-8")
        out_path.write_text(template.replace("__TITLE__", content["title"]).replace("__DATA__", payload), encoding="utf-8")
        print(f"written: {out_path}")

    print(f"  {'changed':>7} {'shown':>6} {'folded':>6} {'small':>6}")
    for c in coverage: print(f'  {c["changed"]:7} {c["shown"]:6} {c["folded"]:6} {c["small"]:6}  {c["path"]}')
    for p in problems: print("-", p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Build or check a local code review page.")
    parser.add_argument("content")
    parser.add_argument("--check", action="store_true", help="report staleness and gaps without writing")
    args = parser.parse_args()
    sys.exit(build(args.content, args.check))
