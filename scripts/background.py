"""The background of every name on the page: what it is, where it comes from, where it goes, who calls it.

Calculated from the code, so it costs no writing. Only the plain-word sentences ("names" in content.json) are
written by hand. A source id ("A.n", "A.o") is one version of one file: n = now, o = before.
"""
import re

from code_index import Index, language_of
from diff_source import search_words

MOST_USES_KEPT = 14                                       # for names this page can't follow; the pop-up shows about this many


class Background:
    def __init__(self, repo, source, files, versions, names):
        """versions: source id -> the lines of that file version."""
        self.files, self.refs = files, []
        self.index = {src: Index(src, lines, self.refs, language_of(files[src.rpartition(".")[0]]["path"]), names)
                      for src, lines in versions.items()}
        self._name_the_file_that_makes_it()
        self._find_callers_in_the_repository(repo, source)
        self._add_plain_words(names)

    def _name_the_file_that_makes_it(self):
        """A name this file doesn't make may be a class, method or property of another file in the review."""
        makers = {}
        for number, ref in enumerate(self.refs):
            if ref["k"] in ("type", "method", "field", "constant"):
                makers.setdefault((ref["n"], ref["src"][-1]), []).append(number)
        for ref in self.refs:
            if ref["k"] == "unknown" and len(found := makers.get((ref["n"], ref["src"][-1]), [])) == 1:
                ref["made"] = found[0]

    def _find_callers_in_the_repository(self, repo, source):
        """For methods nobody calls inside their own file: lines elsewhere in the repository that call that name."""
        targets = {}                                      # method name -> [(ref, class name)]
        for ref in self.refs:
            if ref["k"] == "method" and "callers" not in ref and ref["src"].endswith(".n"):
                targets.setdefault(ref["n"], []).append((ref, self.index[ref["src"]].class_at(ref["d"])))
        classes = {cls for found in targets.values() for _, cls in found if cls}
        if not classes: return

        mentions = {}                                     # (path, class name) -> the lines that mention the class
        for path, _, text in search_words(repo, source, [f"I?{cls}" for cls in sorted(classes)], "*.cs"):
            for word in set(re.findall(r"\w+", text)):
                for cls in {word, word[1:] if word[0] == "I" else word} & classes:
                    mentions.setdefault((path, cls), []).append(text)
        calls = {}                                        # method name -> [(path, line, text)]
        for path, line, text in search_words(repo, source, sorted(targets), "*.cs"):
            for name in re.findall(r"\b(\w+) *\(", text):
                if name in targets: calls.setdefault(name, []).append((path, line, text))

        def on_this_class(call, name, cls):
            """new Sync(…).Run(), or sync.Run() in a file where a line that mentions Sync also mentions sync."""
            path, _, text = call
            receiver = re.search(rf"(\w+)\??\.{name}\b", text)
            return re.search(rf"\b{cls}\b", text) or \
                receiver and any(re.search(rf"\b{receiver.group(1)}\b", line) for line in mentions[path, cls])

        source_of = {f["path"]: f"{key}.n" for key, f in self.files.items()}
        for name, found in targets.items():
            for ref, cls in found:
                own_path = self.files[ref["src"].rpartition(".")[0]]["path"]
                near = [c for c in calls.get(name, []) if c[0] != own_path and (c[0], cls) in mentions]
                exact = [c for c in near if on_this_class(c, name, cls)]
                chosen = exact or near
                tests = [c for c in chosen if "test" in c[0].lower()]
                places = [[path.split("/")[-1], line, text.strip().startswith("//"), source_of.get(path)]
                          for path, line, text in chosen if (path, line, text) not in tests]
                ref["out"] = {"tests": len(tests), "places": places[:12], "sure": bool(exact)}

    def _add_plain_words(self, names):
        for ref in self.refs:
            words = names.get(ref["n"])
            if words: ref["w"] = [words] if isinstance(words, str) else [w for w in words if w]

    def path(self, src, a, b):
        return self.index[src].path(a, b)

    def class_at(self, src, line):
        return self.index[src].class_at(line)

    def names_on(self, src, line):
        """(column, length, ref id) of every clickable name on a line."""
        return self.index[src].tokens.get(line, [])

    def for_page(self, versions, changed, steps_of):
        """changed: {(src, line)}; steps_of: ref id -> steps that show it, best first."""
        for number, ref in enumerate(self.refs):
            if number in steps_of: ref["st"] = steps_of[number]
            if ref["k"] == "table": ref["to"] = [to for to in ref["to"] if self.refs[to[0]]["k"] == "column"]
            if ref["k"] in ("unknown", "name"): ref["uses"] = ref["uses"][:MOST_USES_KEPT]
            for empty in [k for k in ("from", "to", "uses") if not ref[k]]: del ref[empty]
            if ref["sure"]: del ref["sure"]

        changed_lines = {}
        for src, line in changed: changed_lines.setdefault(src, []).append(line)
        sources = {}
        for src, lines in versions.items():
            key, _, side = src.rpartition(".")
            index = self.index[src]
            sources[src] = {
                "key": key, "side": side, "path": self.files[key]["path"], "file": self.files[key]["path"].split("/")[-1],
                "context": self.files[key]["kind"] == "context", "lang": index.language, "lines": lines,
                "names": {line: [value for token in on_line for value in token] for line, on_line in index.tokens.items()},
                "methods": [[index.line(m["at"]), index.line(m["end"] or 0), m["ref"]] for m in index.methods],
                "changed": sorted(changed_lines.get(src, [])),
            }
        return {"sources": sources, "refs": self.refs}
