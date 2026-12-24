"""What a review page promises its reader. Runs on the worked example in tests/demo.

    python -m unittest discover -s ~/.claude/skills/review-wayfarer/tests
"""
import contextlib
import copy
import io
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.dont_write_bytecode = True

import build                                              # noqa: E402  (needs the path above)
from code_index import Index                              # noqa: E402

DEMO = json.loads((HERE / "demo/content.json").read_text(encoding="utf-8"))


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Demo", "-c", "user.email=demo@example.com",
                    "-c", "core.autocrlf=false", *args], check=True, capture_output=True)


class ReviewPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = pathlib.Path(tempfile.mkdtemp(prefix="review-wayfarer-"))
        cls.repo = cls.home / "repo"
        shutil.copytree(HERE / "demo/before", cls.repo)
        git(cls.repo, "init", "-q")
        git(cls.repo, "add", ".")
        git(cls.repo, "commit", "-q", "-m", "before")
        # plain copies: with the original timestamps git can take a changed file of the same size for unchanged
        shutil.copytree(HERE / "demo/after", cls.repo, dirs_exist_ok=True, copy_function=shutil.copyfile)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.home, ignore_errors=True)

    def setUp(self):
        self.content = copy.deepcopy(DEMO)
        self.content["repo"] = str(self.repo)
        self.folder = pathlib.Path(tempfile.mkdtemp(dir=self.home))

    def run_build(self, check=False):
        path = self.folder / "content.json"
        path.write_text(json.dumps(self.content), encoding="utf-8")
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.exit_code = build.build(path, check)
        return printed.getvalue()

    def page_data(self):
        page = (self.folder / "review.html").read_text(encoding="utf-8")
        return json.loads(page.split("const DATA = ", 1)[1].split(";\nconst {", 1)[0].replace("<\\/", "</"))

    def callers_of_total(self):
        method = next(r for r in self.page_data()["refs"] if (r["n"], r["k"], r["src"]) == ("CalculateTotalAsync", "method", "C.n"))
        self.assertEqual(method["out"]["tests"], 1)
        return [place[:2] for place in method["out"]["places"]]

    def step_keys(self):
        output = self.run_build()
        self.assertEqual(self.exit_code, 0, output)
        return [step["key"] for journey in self.page_data()["journeys"] for lane in journey["lanes"].values() for step in lane["steps"]]

    def change_calculator(self, change):
        """Changes the reviewed code for one test; the original comes back afterwards."""
        calculator = self.repo / "src/InvoiceCalculator.cs"
        original = calculator.read_bytes()
        self.addCleanup(calculator.write_bytes, original)
        calculator.write_bytes(change(original))

    def step(self, journey, lane, number):
        return self.content["journeys"][journey][lane]["steps"][number - 1]

    def assert_refused(self, because):
        output = self.run_build()
        self.assertIn(because, output)
        self.assertEqual(self.exit_code, 1)
        self.assertFalse((self.folder / "review.html").exists(), "a refused review must not leave a page behind")

    def test_a_complete_review_becomes_one_offline_page(self):
        output = self.run_build()
        self.assertEqual(self.exit_code, 0, output)
        page = (self.folder / "review.html").read_text(encoding="utf-8")
        self.assertIn("MidpointRounding.AwayFromZero", page)
        for outside in ("http://", "https://", "<link", "<img", "<script src", "@import", "fetch("):
            self.assertFalse(outside in page, f"the page must not load anything from outside: {outside}")

    def test_every_changed_line_must_be_told(self):
        self.step(0, "now", 1)["code"].pop()                                       # line 5, the new constant
        self.assert_refused("UNTOLD src/InvoiceCalculator.cs: n5")

    def test_a_small_thing_needs_a_reason(self):
        self.content["rest"] = [{"f": "V"}]
        self.assert_refused("say why")

    def test_a_fold_needs_a_reason(self):
        self.step(0, "now", 2)["code"][0]["fold"] = [[22, 23]]
        self.assert_refused("a fold is [first line, last line, reason]")

    def test_folded_lines_are_counted_apart_from_shown_ones(self):
        self.step(0, "now", 2)["code"][0]["fold"] = [[24, 25, "handing back the total"]]
        self.run_build()
        coverage = {c["path"]: c for c in self.page_data()["files"]}["src/InvoiceCalculator.cs"]
        self.assertEqual((coverage["shown"], coverage["folded"], coverage["small"]), (coverage["changed"] - 2, 2, 0))

    def test_a_changed_file_must_be_reviewed_or_declared(self):
        del self.content["files"]["V"], self.content["rest"]
        self.assert_refused("UNDECLARED CHANGE")
        self.content["unrelated"] = [{"pattern": "version.json", "reason": "Not part of this work"}]
        self.run_build()
        self.assertEqual(self.exit_code, 0)

    def test_a_coloured_phrase_must_point_at_code_that_exists(self):
        self.step(0, "now", 2)["code"][0]["links"][0][2] = "RoundTheLine(line)"
        self.assert_refused("line 20 does not contain")

    def test_a_coloured_phrase_without_code_is_refused(self):
        self.step(0, "now", 2)["story"] += " [[rule|Cents only]]."
        self.assert_refused("rule is coloured in the text but points at no code")

    def test_a_step_says_what_was_there_before(self):
        del self.step(0, "now", 1)["was"]
        self.assert_refused("'was' is missing")

    def test_a_step_can_only_use_cards_and_columns_of_its_journey(self):
        self.step(0, "now", 1)["stage"]["ghost"] = ["attic"]
        self.assert_refused("unknown card ghost")

    def test_a_what_if_starts_from_a_step_in_the_story(self):
        link = self.step(0, "now", 2)["risk"].pop("play")
        self.assert_refused("journey 2: no step in the story leads to this what-if")
        self.step(1, "now", 1)["risk"]["play"] = link                              # leading to itself doesn't help the reader
        self.assert_refused("journey 2: no step in the story leads to this what-if")

    def test_a_new_revision_says_what_became_different(self):
        self.content["journeys"][0]["rev"] = 3
        self.content["journeys"][0]["changes"] = {"3": "The printer now uses the same rule."}
        self.assert_refused("journey 1: say what became different in revision 2")
        self.content["journeys"][0]["changes"]["2"] = "Halves go up now."
        self.run_build()
        self.assertEqual(self.page_data()["journeys"][0]["changes"], {"2": "Halves go up now.", "3": "The printer now uses the same rule."})

    def test_a_described_change_always_reopens_the_decision(self):
        self.content["journeys"][0]["changes"] = {"2": "Halves go up now."}
        self.assert_refused("'changes' describes revision 2, but 'rev' is 1")

    def test_only_a_step_that_reads_differently_counts_as_changed(self):
        before = self.step_keys()
        self.assertEqual(len(set(before)), len(before))
        self.step(0, "now", 2)["story"] += " That is what the paper says too."
        after = self.step_keys()
        self.assertEqual([i for i, (old, new) in enumerate(zip(before, after)) if old != new], [3])

    def test_a_step_whose_code_only_moved_is_still_the_same_step(self):
        before = self.step_keys()
        self.change_calculator(lambda code: b"// one more line on top\n" + code)
        for journey in self.content["journeys"]:
            for step in journey["now"]["steps"]:
                for block in step["code"]:
                    if block["f"] != "C": continue
                    block["n"] = [line + 1 for line in block["n"]]
                    block["links"] = [[colour, line + 1, text] for colour, line, text in block.get("links", [])]
        self.content["rest"].append({"f": "C", "n": [1, 1], "why": "A comment."})
        self.assertEqual(self.step_keys(), before)

    def test_only_a_journey_with_choices_of_its_own_asks_for_judgement(self):
        self.run_build()
        self.assertEqual([j["choice"] for j in self.page_data()["journeys"]], [False, True])

    def test_check_tells_when_the_code_moved_on(self):
        self.run_build()
        self.assertIn("UP TO DATE", self.run_build(check=True))
        self.assertEqual(self.exit_code, 0)
        self.change_calculator(lambda code: code.replace(b"var total = 0m;", b"var total = 1m;"))
        self.assertIn("STALE", self.run_build(check=True))
        self.assertEqual(self.exit_code, 1)

    def test_a_commit_or_a_range_can_be_reviewed_too(self):
        committed = self.home / "committed"
        shutil.copytree(self.repo, committed)
        git(committed, "add", ".")
        git(committed, "commit", "-q", "-m", "after")
        self.content["repo"] = str(committed)
        for source in ({"type": "commit", "commit": "HEAD"}, {"type": "range", "base": "HEAD~1", "head": "HEAD"}):
            with self.subTest(source["type"]):
                self.content["source"] = source
                output = self.run_build()
                self.assertEqual(self.exit_code, 0, output)
                self.assertEqual(self.callers_of_total(), [["InvoicePrinter.cs", 19]])

    def test_a_review_in_the_old_format_keeps_its_page(self):
        page = self.folder / "review.html"
        page.write_text("the old page", encoding="utf-8")
        self.content["nodes"] = self.content.pop("journeys")
        self.assertIn("old map-and-lenses format", self.run_build())
        self.assertEqual(self.exit_code, 1)
        self.assertEqual(page.read_text(encoding="utf-8"), "the old page")

    def test_a_method_shows_who_starts_it_elsewhere_in_the_repository(self):
        self.run_build()
        self.assertEqual(self.callers_of_total(), [["InvoicePrinter.cs", 19]])


class NamesInCode(unittest.TestCase):
    def index(self, code, language="csharp"):
        self.refs = []
        return Index("A.n", code.strip("\n").split("\n"), self.refs, language)

    def named(self, name, kind=None):
        return next(r for r in self.refs if r["n"] == name and kind in (None, r["k"]))

    def goes_to(self, name, kind=None):
        return [(self.refs[to]["n"], how) for to, _, how in self.named(name, kind)["to"]]

    def test_a_value_is_followed_through_a_call_and_back(self):
        self.index("""
class Shop {
    void Sell() { var price = 5; var paid = Pay(price); }
    int Pay(int amount) { var left = amount; return left; }
}""")
        self.assertEqual(self.goes_to("price"), [("amount", "passed to")])
        self.assertIn(("paid", "handed back as"), self.goes_to("left"))
        self.assertEqual([self.refs[c]["n"] for c, _ in self.named("Pay")["callers"]], ["Sell"])

    def test_a_value_is_followed_into_and_out_of_a_query(self):
        self.index('''
class Orders {
    void Read(int company) {
        var sql = @"
            SELECT MAX(o.Created) AS Newest
            FROM Orders o
            WHERE o.Company = @Company";
        command.Parameters.AddWithValue("@Company", company);
        var newest = reader["Newest"];
    }
}''')
        self.assertEqual(self.goes_to("company", "parameter"), [("@Company", "fills")])
        self.assertEqual(self.goes_to("Newest"), [("newest", "read into")])

    def test_every_class_in_a_file_is_read(self):
        index = self.index("record Small(int A);\nclass First { void One() { } }\nclass Second { void Two() { } }")
        self.assertEqual([m["name"] for m in index.methods], ["One", "Two"])
        self.assertEqual(index.class_at(3), "Second")

    def test_a_name_that_is_made_twice_is_not_shown_as_certain(self):
        self.index("class A {\n void M() { if (x) { var n = 1; } else { var n = 2; } }\n}")
        self.assertFalse(self.named("n")["sure"])

    def test_words_in_strings_and_comments_are_not_code(self):
        index = self.index('class A {\n void M() { var n = "total"; } // total\n}')
        self.assertNotIn("total", [r["n"] for r in self.refs])
        self.assertEqual(index.line(0), 1)

    def test_a_sql_file_shows_tables_and_columns(self):
        self.index("UPDATE o SET o.Total = 0\nFROM Orders o\nWHERE o.Id = @Id -- Orders", "sql")
        self.assertEqual((self.named("Orders")["k"], self.named("Total")["k"], self.named("@Id")["k"]), ("table", "column", "variable"))


if __name__ == "__main__":
    unittest.main()
