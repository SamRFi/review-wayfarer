"""Checks the journeys of a review and attaches the exact code to every step.

Nothing here judges whether a story is good. It guards what a reader can't see for themselves: that a coloured
phrase really points at that code, and that no changed line is missing from the review.
"""
import hashlib
import json
import re

PHRASE = re.compile(r"\[\[(\w+)\|(.+?)\]\]")              # [[colour|phrase]]
SHARED_COLOURS = {"rule": "what the code does", "exception": "the exception"}   # the same in every review
OWN_SLOTS = ("one", "two", "three")
MOST_COLOURS_PER_STEP = 4
CARD_STATES = ("", "new", "hi", "flash", "out", "gone")
EVIDENCE = ("seen", "counted", "read", "unsure")
RISKS = ("warn", "gone")
DEFAULT_OPTIONS = [{"id": "accept", "label": "Accept"}, {"id": "change", "label": "Change something"},
                   {"id": "later", "label": "Decide later"}, {"id": "skip", "label": "Skip, I haven't looked"}]


def colours_of(content):
    own = content.get("colours", {})
    slots = dict(zip(own, OWN_SLOTS))
    return {**{c: {"name": name, "slot": slots.get(c, "one")} for c, name in own.items()},
            **{c: {"name": name, "slot": c} for c, name in SHARED_COLOURS.items()}}


class Stories:
    """Reads the journeys once. Afterwards: problems, journeys (for the page), told and marks."""

    def __init__(self, content, files, versions, changed, background):
        self.content, self.files, self.versions = content, files, versions
        self.changed, self.background = changed, background
        self.colours = colours_of(content)
        self.problems = [f"files: {key} must be letters and digits only" for key in files if not re.fullmatch(r"\w+", key)]
        self.told = {}                                    # (src, line) of a changed line -> "shown", "folded" or "small"
        self.marks = {}                                   # "src:line" -> the step that tells it, or the reason it's small
        self.steps_of = {}                                # ref id -> {step: 2 when coloured there, 1 when made there}
        if len(content.get("colours", {})) > len(OWN_SLOTS):
            self.problems.append(f"colours: at most {len(OWN_SLOTS)} of your own, next to {' and '.join(SHARED_COLOURS)}")
        for taken in set(content.get("colours", {})) & set(SHARED_COLOURS):
            self.problems.append(f"colours: '{taken}' already exists in every review")
        self._check_names()
        self.ids = [j.get("id") for j in content["journeys"]]
        self.side_paths = set()                           # the what-ifs that a step in the story leads to
        self.journeys = [self._journey(j, number) for number, j in enumerate(content["journeys"], start=1)]
        self._check_side_paths()
        self.rest = [found[0] for r in content.get("rest", []) if (found := self._account_for(r, "rest", "small"))]

    # ---- the parts of a review -----------------------------------------------------------------
    def _check_names(self):
        everything = "\n".join("\n".join(lines) for lines in self.versions.values())
        for name in self.content.get("names", {}):
            if name not in everything: self.problems.append(f"names: {name} is in none of the files")

    def _journey(self, j, number):
        where = f"journey {number}"
        if not self._has(j, where, "id", "title", "intro", "cast", "before", "now"): return {}
        if self.ids.count(j["id"]) > 1: self.problems.append(f"{where}: id '{j['id']}' is used twice")
        for card_id, card in j["cast"].items():
            if self._has(card, f"{where} card {card_id}", "colour", "what", "l1", "l2"): self._known_colour(card["colour"], f"{where} card {card_id}")
        lanes = {}
        if isinstance(j["before"], dict): lanes["before"] = self._lane(j, "before", where)
        lanes["now"] = self._lane(j, "now", where)
        options = j.get("options", DEFAULT_OPTIONS)
        for option in options: self._has(option, f"{where} option", "id", "label")
        return {
            "id": j["id"], "num": str(number), "title": j["title"], "whatif": j.get("whatif", False), "intro": j["intro"],
            "choice": "options" in j,                     # options of its own: a real choice, so the page points it out
            "rev": j.get("rev", 1), "changes": self._changes(j, where),
            "lanes": lanes, "nobefore": j["before"] if isinstance(j["before"], str) else "",
            "cast": {card_id: {**card, "slot": self._slot(card.get("colour"))} for card_id, card in j["cast"].items()},
            "question": j.get("question", "Happy with this part?"), "options": options,
        }

    def _changes(self, j, where):
        """What became different in each revision, for someone who already decided and shouldn't have to search for it."""
        changes, revisions = j.get("changes", {}), [str(n) for n in range(2, j.get("rev", 1) + 1)]
        for n in revisions:
            if not changes.get(n): self.problems.append(f"{where}: say what became different in revision {n}, under 'changes'")
        for n in changes:
            if n not in revisions: self.problems.append(f"{where}: 'changes' describes revision {n}, but 'rev' is {j.get('rev', 1)}; "
                                                        "without the right 'rev' an earlier decision stays closed")
        return changes

    def _check_side_paths(self):
        """A what-if starts from the step where it could happen, so nobody has to find it in the list."""
        for number, j in enumerate(self.content["journeys"], start=1):
            if j.get("whatif") and j.get("id") not in self.side_paths:
                self.problems.append(f"journey {number}: no step in the story leads to this what-if; "
                                     f"add \"play\": \"{j.get('id')}\" to the risk of the step where it starts")

    def _lane(self, j, lane, where):
        where, body = f"{where} {lane}", j[lane]
        if not self._has(body, where, "columns", "steps", "end"): return {"columns": [], "steps": [], "end": ""}
        for column in body["columns"]: self._has(column, f"{where} column", "id", "name")
        if not body["steps"]: self.problems.append(f"{where}: no steps")
        steps = [self._step(j, lane, i, s, f"{where} step {i + 1}") for i, s in enumerate(body["steps"])]
        for step in steps:
            if step: step["key"] = self._key_of(step, lane, j["cast"], body["end"] if step is steps[-1] else "")
        return {"columns": body["columns"], "end": body["end"], "steps": steps}

    def _step(self, j, lane, i, s, where):
        if not self._has(s, where, "title", "story", "evidence", "stage"): return {}
        step_id = (j["id"], lane, i)
        in_text = {colour for colour, _ in PHRASE.findall(s["story"] + s.get("precise", ""))}
        for colour in in_text: self._known_colour(colour, where)
        if len(in_text) > MOST_COLOURS_PER_STEP:
            self.problems.append(f"{where}: more than {MOST_COLOURS_PER_STEP} colours; split the step")

        blocks = [self._block(b, where, in_text, step_id) for b in s.get("code", [])]
        blocks = [b for b in blocks if b]
        if not s.get("code") and not s.get("nocode"): self.problems.append(f"{where}: no code; add 'code', or say why in 'nocode'")
        if blocks:
            in_code = {colour for b in blocks for links in b["links"].values() for colour, _ in links}
            for colour in sorted(in_text - in_code): self.problems.append(f"{where}: {colour} is coloured in the text but points at no code")

        self._check_stage(j, lane, s["stage"], where)
        if s["evidence"][0] not in EVIDENCE: self.problems.append(f"{where}: evidence must be one of {', '.join(EVIDENCE)}")
        risk = s.get("risk")
        if risk and self._has(risk, f"{where} risk", "lvl", "h", "t"):
            if risk["lvl"] not in RISKS: self.problems.append(f"{where}: risk level must be one of {', '.join(RISKS)}")
            if risk.get("play") and risk["play"] not in self.ids: self.problems.append(f"{where}: risk plays unknown journey {risk['play']}")
            if risk.get("play") and not j.get("whatif"): self.side_paths.add(risk["play"])

        was = s.get("was")
        if isinstance(was, dict): was = self._block(was, f"{where} old code", in_text, step_id)
        elif lane == "now" and not was and isinstance(j["before"], dict) and any(b["changed"] for b in blocks):
            self.problems.append(f"{where}: 'was' is missing; show the old lines, or say there were none")
        test = self._block(s["test"], f"{where} test", in_text, step_id) if s.get("test") else None
        also = [found for a in s.get("also", []) for found in self._account_for(a, where, "folded", step_id)]
        return {"title": s["title"], "story": s["story"], "precise": s.get("precise", ""), "evidence": s["evidence"], "risk": risk,
                "code": blocks, "nocode": s.get("nocode", ""), "was": was, "test": test, "also": also, "stage": s["stage"]}

    def _key_of(self, step, lane, cast, end):
        """The same key for as long as the step reads the same, so the page knows which steps are new to the reader.

        Code counts by its text and not by its line numbers: a step whose code only moved is still the same step.
        """
        def reads(part):
            if not isinstance(part, dict): return part    # a sentence, or nothing
            if "file" in part:                            # all changes of a whole file
                return [part["why"]] + [self.versions[src][line - 1] for src, line in sorted(self.changed)
                                        if src.rpartition(".")[0] == part["file"]]
            first, lines = part["a"], self.versions[part["src"]][part["a"] - 1:part["b"]]
            return [lines, part.get("why"), [[a - first, z - first, why] for a, z, why in part.get("folds", [])],
                    [[line - first, linked] for line, linked in sorted(part.get("links", {}).items())]]

        says = {field: value for field, value in step.items() if field not in ("code", "was", "test", "also")}
        says["cards"] = [cast.get(card) for card in step["stage"]]
        code = [[reads(part) for part in step[field]] for field in ("code", "also")] + [reads(step["was"]), reads(step["test"])]
        return hashlib.sha256(json.dumps([lane, says, code, end], sort_keys=True).encode()).hexdigest()[:12]

    def _check_stage(self, j, lane, stage, where):
        columns = [c.get("id") for c in j[lane]["columns"]]
        for card, place in stage.items():
            if card not in j["cast"]: self.problems.append(f"{where}: unknown card {card}")
            if place[0] not in columns: self.problems.append(f"{where}: unknown column {place[0]}")
            if len(place) > 1 and place[1] not in CARD_STATES: self.problems.append(f"{where}: unknown card state {place[1]}")

    # ---- code ----------------------------------------------------------------------------------
    def _block(self, b, where, in_text, step_id):
        place = self._range(b, where)
        if not place: return None
        src, first, last = place
        folds = self._complete(b.get("fold", []), f"{where}: a fold is [first line, last line, reason]")
        links = {}
        for colour, line, text in self._complete(b.get("links", []), f"{where}: a link is [colour, line, text]"):
            self._known_colour(colour, where)
            if not first <= line <= last: self.problems.append(f"{where}: link line {line} is outside lines {first} to {last}")
            elif text not in self.versions[src][line - 1]: self.problems.append(f"{where}: line {line} does not contain {text!r}")
            else: links.setdefault(line, []).append([colour, text])
            if colour not in in_text: self.problems.append(f"{where}: {colour} is coloured in the code but no phrase uses it")
        for a, z, _ in folds:
            if not first <= a <= z <= last: self.problems.append(f"{where}: fold {a} to {z} is outside lines {first} to {last}")

        touches_change = False
        for line in range(first, last + 1):
            folded = any(a <= line <= z for a, z, _ in folds)
            touches_change |= self._tell(src, line, "folded" if folded else "shown", step_id)
            self._remember_names(src, line, links.get(line, []), step_id)
        return {"src": src, "a": first, "b": last, "links": links, "folds": folds, "changed": touches_change,
                "path": self.background.path(src, first, last), "cls": self.background.class_at(src, first)}

    def _range(self, spec, where):
        """The (source id, first line, last line) a spec points at; None, with a problem, when it isn't there."""
        side = "o" if "o" in spec else "n"
        src = f"{spec.get('f')}.{side}"
        if src not in self.versions or side not in spec:
            self.problems.append(f"{where}: points at nothing: {spec}")
            return None
        first, last = spec[side]
        if not 1 <= first <= last <= len(self.versions[src]):
            self.problems.append(f"{where}: lines {first} to {last} don't exist in {self.files[spec['f']]['path']}")
            return None
        return src, first, last

    def _account_for(self, spec, where, how, step_id=None):
        """Changed lines that aren't shown in the story itself: a step's 'also', or the review's 'rest'.

        A spec names new lines ("n"), old lines ("o"), both, or neither: then it's the whole file.
        """
        key, why = spec.get("f"), spec.get("why")
        if not why or key not in self.files:
            self.problems.append(f"{where}: say why for {spec}" if not why else f"{where}: unknown file {key}")
            return []
        sides = [side for side in ("n", "o") if side in spec]
        if not sides:
            for src, line in self.changed:
                if src.rpartition(".")[0] == key: self._tell(src, line, how, step_id, why)
            return [{"file": key, "why": why}]
        found = []
        for side in sides:
            place = self._range({"f": key, side: spec[side]}, where)
            if not place: continue
            src, first, last = place
            told = [line for line in range(first, last + 1) if self._tell(src, line, how, step_id, why)]
            if not told: self.problems.append(f"{where}: no changed line in {spec}")
            found.append({"src": src, "a": first, "b": last, "why": why})
        return found

    def _tell(self, src, line, how, step_id, why=None):
        """Notes that a line is accounted for; the clearest way wins. Returns whether the line is a changed one."""
        if (src, line) not in self.changed: return False
        best = ("small", "folded", "shown")
        if best.index(how) >= best.index(self.told.get((src, line), "small")): self.told[src, line] = how
        self.marks.setdefault(f"{src}:{line}", list(step_id) if step_id else why)
        return True

    def _remember_names(self, src, line, links, step_id):
        text = self.versions[src][line - 1]
        coloured = [(text.index(part), text.index(part) + len(part)) for _, part in links]
        for column, _, ref in self.background.names_on(src, line):
            strength = 2 if any(a <= column < b for a, b in coloured) else 1 if self.background.refs[ref].get("d") == line else 0
            if strength:
                steps = self.steps_of.setdefault(ref, {})
                steps[step_id] = max(steps.get(step_id, 0), strength)

    def best_steps(self, most=4):
        """ref id -> the steps to offer in its pop-up: where it's coloured first, then where it's made."""
        return {ref: [list(step) for step, _ in sorted(steps.items(), key=lambda item: -item[1])][:most]
                for ref, steps in self.steps_of.items()}

    # ---- small helpers -------------------------------------------------------------------------
    def _has(self, part, where, *needed):
        missing = [field for field in needed if field not in part]
        if missing: self.problems.append(f"{where}: missing {', '.join(missing)}")
        return not missing

    def _complete(self, parts, problem):
        """Only the parts that have all three values; the others are reported."""
        whole = [p for p in parts if len(p) == 3 and all(p)]
        if len(whole) < len(parts): self.problems.append(problem)
        return whole

    def _known_colour(self, colour, where):
        if colour not in self.colours: self.problems.append(f"{where}: unknown colour {colour}")

    def _slot(self, colour):
        return self.colours[colour]["slot"] if colour in self.colours else "one"

    def coverage(self):
        """Per reviewed file: how its changed lines are accounted for, and which ones nobody mentions. Empty lines don't count."""
        report = []
        for key, f in self.files.items():
            if f["kind"] == "context": continue
            mine = sorted((src, line) for src, line in self.changed
                          if src.rpartition(".")[0] == key and self.versions[src][line - 1].strip())
            count = lambda how: sum(self.told.get(place) == how for place in mine)
            report.append({"key": key, "path": f["path"], "changed": len(mine), "shown": count("shown"), "folded": count("folded"),
                           "small": count("small"), "missing": [f"{src[-1]}{line}" for src, line in mine if (src, line) not in self.told]})
        return report
