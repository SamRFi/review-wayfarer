"""Finds, by reading text only, where each name in a file comes from and where it goes.

It matches names; it does not compile. Links it isn't sure about carry "sure": False, so the page can say
"probably". One Index covers one version (now or before) of one file:

  csharp  methods, fields, locals and parameters, plus the SQL inside strings; follows values between them
  sql     tables, short names, columns and variables
  names   (JS, TS, Vue, Python, PowerShell) only where the same name appears
  other   no clickable names
"""
import bisect
import pathlib
import re

LANGUAGES = {".cs": "csharp", ".sql": "sql", ".js": "names", ".jsx": "names", ".ts": "names", ".tsx": "names",
             ".vue": "names", ".py": "names", ".ps1": "names", ".psm1": "names", ".cshtml": "names"}

IDENTIFIER = re.compile(r"[A-Za-z_][\w$]*")
CSHARP_WORDS = set("""abstract as async await base bool break byte case catch char checked class const continue decimal default delegate do
double else enum event explicit extern false finally fixed float for foreach goto if implicit in int interface internal is lock long
namespace new null object operator out override params private protected public readonly record ref return sbyte sealed short sizeof
static string struct switch this throw true try typeof uint ulong unchecked unsafe ushort using var virtual void volatile when where
while yield get set init nameof not and or with""".split())
SQL_WORDS = set("""ADD ALL ALTER AND ANY APPLY AS ASC BEGIN BETWEEN BIGINT BIT BY CASE CAST CATCH CHAR CLUSTERED COLLATE COLUMN COMMIT CONSTRAINT
CONVERT COUNT CREATE CROSS DATABASE_DEFAULT DATE DATETIME DATETIME2 DBO DECIMAL DECLARE DEFAULT DELETE DESC DISTINCT DROP ELSE END EXEC EXISTS
EXCEPT FETCH FOR FOREIGN FROM FULL GETDATE GO GROUP HAVING IDENTITY IF IN INCLUDE INDEX INNER INSERT INT INTERSECT INTO IS ISNULL JOIN KEY LEFT
LEN LIKE MAX MERGE MIN NEXT NOCOUNT NONCLUSTERED NOT NULL NUMERIC NVARCHAR OBJECT OFF OFFSET ON ONLY OPTION OR ORDER OUTER OUTPUT OVER PARTITION
PRIMARY PRINT PROCEDURE RAISERROR RECOMPILE REFERENCES RIGHT ROLLBACK ROWS ROW_NUMBER SELECT SET SUM SYSUTCDATETIME TABLE THEN THROW TOP TRAN
TRANSACTION TRY TRY_CAST TRY_CONVERT UNION UNIQUE UPDATE VALUE VALUES VARCHAR VIEW WHEN WHERE WITH XACT_ABORT""".split())
SCRIPT_WORDS = CSHARP_WORDS | set("""def elif except export extends from function import instanceof lambda let None of pass raise require self
super True False undefined Param param begin process end foreach div span template script style""".split())
# words that can stand right before a name without being its type: "return total", "await reader"
NOT_TYPES = {"return", "new", "await", "throw", "else", "in", "out", "is", "yield", "case", "goto", "not", "and", "or", "when", "where",
             "using", "const", "ref", "as"}
BLOCK_STARTERS = ("foreach", "await foreach", "if", "while", "for", "using (")
VALUES = ("variable", "parameter", "field", "constant")

STRING_START = re.compile(r'(\$@|@\$|\$|@)?"')
CHAR_LITERAL = re.compile(r"'(\\.[^']*|[^'\\])'")
TYPE = r"[A-Za-z_][\w.]*(?:<[^;(){}=]*>)?(?:\[\])?\??"
TYPED_LOCAL = re.compile(r"(?<![\w.])(" + TYPE + r")\s+([a-zA-Z_]\w*)\s*(?==(?!=)|;|\bin\b|(?<=\w)\s*\))")
NEXT_LOCAL = re.compile(r"\s*=[^;,()]*,\s*(\w+)\s*(?==)")                       # the b in: int a = 0, b = 0
SQL_NAME = re.compile(r"@?[A-Za-z_#][\w$]*")
SQL_TABLE = re.compile(r"\b(FROM|JOIN|INTO|UPDATE)\s+\[?([\w$#]+)\]?(?:\s+(?:AS\s+)?(\w+))?")
SQL_NOISE = re.compile(r"--[^\n]*|/\*.*?\*/|'[^'\n]*'", re.S)


def language_of(path):
    return LANGUAGES.get(pathlib.PurePosixPath(path).suffix.lower(), "other")


def classify(text):
    """One letter per character: c = code, s = string, x = comment. Code inside the {holes} of $"…" counts as code."""
    out, i, n = bytearray(b"c" * len(text)), 0, len(text)
    holes = []                                            # open {holes}: [is the string verbatim, nested braces]

    def mark(start, end, letter):
        out[start:end] = letter * (end - start)

    def string(i, verbatim, interpolated):
        """Marks string content from i on; returns where the string ends or where a hole opens."""
        while i < n:
            ch, pair = text[i], text[i:i + 2]
            if ch == '"':
                if verbatim and pair == '""':
                    mark(i, i + 2, b"s"); i += 2; continue
                mark(i, i + 1, b"s")
                return i + 1
            if not verbatim and ch == "\\":
                mark(i, min(i + 2, n), b"s"); i += 2; continue
            if interpolated and pair in ("{{", "}}"):
                mark(i, i + 2, b"s"); i += 2; continue
            mark(i, i + 1, b"s")
            if interpolated and ch == "{":
                holes.append([verbatim, 0])
                return i + 1
            i += 1
        return i

    while i < n:
        pair, ch = text[i:i + 2], text[i]
        if pair == "//":
            end = text.find("\n", i); end = n if end < 0 else end
            mark(i, end, b"x"); i = end
        elif pair == "/*":
            end = text.find("*/", i); end = n if end < 0 else end + 2
            mark(i, end, b"x"); i = end
        elif opening := STRING_START.match(text, i):
            prefix = opening.group(1) or ""
            mark(i, opening.end(), b"s")
            i = string(opening.end(), "@" in prefix, "$" in prefix)
        elif ch == "'" and (literal := CHAR_LITERAL.match(text, i)):
            mark(i, literal.end(), b"s"); i = literal.end()
        elif holes and ch == "{":
            holes[-1][1] += 1; i += 1
        elif holes and ch == "}":
            if holes[-1][1]:
                holes[-1][1] -= 1; i += 1
            else:
                verbatim, _ = holes.pop()
                mark(i, i + 1, b"s"); i = string(i + 1, verbatim, True)
        else:
            i += 1
    return out.decode()


class Index:
    """refs is one list shared by every file of a review; a name's id is its position in that list."""

    def __init__(self, src, lines, refs, language="csharp", keep=()):
        self.src, self.lines, self.refs, self.language = src, lines, refs, language
        self.text = "\n".join(lines) + "\n"
        self.starts = [0]                                 # position of the first character of each line
        for line in lines:
            self.starts.append(self.starts[-1] + len(line) + 1)
        self.kind = classify(self.text) if language == "csharp" else ("s" if language == "sql" else "x") * len(self.text)
        # the code alone: strings and comments blanked, so positions stay the same
        self.code = "".join(c if k == "c" or c == "\n" else " " for c, k in zip(self.text, self.kind))
        self.ids = {}                                     # what a name is, e.g. ("field", "BatchSize") -> ref id
        self.classes = []                                 # [name, start, end]; a file can hold several
        self.methods, self.calls = [], []
        self.locals = {}                                  # (method, name) -> [(position, ref id)]
        self.sql_strings = []                             # (start, end, method) of each string that is SQL
        self.short_names, self.result_columns = {}, {}    # (method, name) -> ref id
        self.param_fills = {}                             # ref id of an @param -> position of the string that fills it
        self.tokens = {}                                  # line -> [(column, length, ref id)]
        if language == "names":
            self._index_repeated_names(set(keep))
        elif language in ("csharp", "sql"):
            self._find_members()
            self._find_locals()
            self._find_sql()
            self._find_calls()
            self._find_tokens()
            self._follow_values()

    def line(self, position):
        return bisect.bisect_right(self.starts, position)

    def ref(self, key, **info):
        if key not in self.ids:
            self.ids[key] = len(self.refs)
            self.refs.append({"src": self.src, "uses": [], "from": [], "to": [], "sure": True, **info})
        return self.ids[key]

    def method_ref(self, method):
        return self.methods[method]["ref"] if method is not None else None

    # ---- methods, fields and types -------------------------------------------------------------
    def _find_members(self):
        """Walks the braces once. Text between two members is a "head": it names a method, field or type."""
        depth, start, member_depth, code = 0, 0, None, self.code

        def open_method():
            return self.methods and self.methods[-1]["end"] is None

        for i, ch in enumerate(code):
            if ch == "{":
                head = code[start:i]
                top = member_depth is None and re.search(r"\b(?:class|record|struct|interface)\s+(?:class\s+|struct\s+)?(\w+)", head)
                if top:
                    member_depth = depth + 1
                    self.classes.append([top.group(1), start, len(code)])
                elif member_depth is not None and depth == member_depth:
                    self._read_head(head, start, i)
                depth += 1
                if member_depth is None or depth <= member_depth:
                    start = i + 1
            elif ch == "}":
                depth -= 1
                if member_depth is not None and depth == member_depth:
                    if open_method(): self.methods[-1]["end"] = i
                    start = i + 1
                elif member_depth is not None and depth == member_depth - 1:   # the class itself ends; another may follow
                    self.classes[-1][2] = i
                    member_depth, start = None, i + 1
            elif ch == ";":
                if member_depth is not None and depth == member_depth:
                    if open_method(): self.methods[-1]["end"] = i
                    else: self._read_head(code[start:i], start, i, body=False)
                    start = i + 1
                elif member_depth is None:
                    start = i + 1
            elif code[i:i + 2] == "=>" and member_depth is not None and depth == member_depth and "(" in code[start:i] and not open_method():
                self._read_head(code[start:i], start, i)

    def _read_head(self, head, start, end, body=True):
        head = re.sub(r"\[[^\]]*\]", lambda m: " " * len(m.group()), head)     # attributes and array brackets don't matter here
        declared_type = re.search(r"\b(?:class|record|struct|enum|interface)\s+(\w+)", head)
        if declared_type:
            position, name = start + declared_type.start(1), declared_type.group(1)
            ref = self.ref(("type", name), n=name, k="type", d=self.line(position))
            if body:
                self.methods.append({"name": name, "start": start, "end": None, "ref": ref, "params": [], "type": True, "at": position})
            return

        equals = head.find("=")
        method = self._method_name(head)
        if method and (equals < 0 or method.start() < equals):
            position, name = start + method.start(1), method.group(1)
            ref = self.ref(("method", name), n=name, k="method", d=self.line(position))
            if self.refs[ref].get("a"): self.refs[ref]["sure"] = False          # the same method name twice
            if body:
                params = self._parameters(start + method.end())
                self.methods.append({"name": name, "start": start, "end": None, "ref": ref, "params": params, "at": position})
            return

        field = re.search(r"(\w+)\s*$", head[:equals] if equals >= 0 else head)
        if field and field.group(1) not in CSHARP_WORDS and len(head.split()) > 1:
            self.ref(("field", field.group(1)), n=field.group(1), k="constant" if " const " in head else "field",
                     d=self.line(start + field.start(1)))

    @staticmethod
    def _method_name(head):
        """The first name directly followed by "(" that isn't itself inside brackets, so tuple return types don't confuse it."""
        for m in re.finditer(r"\b(\w+)\s*(?:<[\w, ]+>)?\s*\(", head):
            before = head[:m.start()]
            if before.count("(") == before.count(")") and m.group(1) not in CSHARP_WORDS:
                return m
        return None

    def _parameters(self, start):
        params = []
        for a, b in self._split_arguments(start, self._closing_bracket(start - 1)):
            piece = self.code[a:b]
            name = re.search(r"(\w+)\s*(?:=[^=].*)?$", piece.strip(), re.S)
            if name:
                before_default = piece.find("=") if "=" in piece else b - a
                params.append((name.group(1), a + piece.rfind(name.group(1), 0, before_default)))
        return params

    def _closing_bracket(self, i):
        depth = 0
        for j in range(i, len(self.code)):
            if self.code[j] in "([{": depth += 1
            elif self.code[j] in ")]}":
                depth -= 1
                if depth == 0: return j
        return len(self.code)

    def _split_arguments(self, a, b):
        """Splits on the commas between arguments, not on commas inside brackets or generics."""
        parts, depth, start = [], 0, a
        for j in range(a, b):
            ch = self.code[j]
            if ch in "([{": depth += 1
            elif ch in ")]}": depth -= 1
            elif ch == "<" and re.match(r"<[\w\s,?.\[\]<>()]*>", self.code[j:b]): depth += 1
            elif ch == ">" and depth > 0 and self.code[j - 1] != "=": depth -= 1
            elif ch == "," and depth == 0:
                parts.append((start, j)); start = j + 1
        if self.text[start:b].strip(): parts.append((start, b))
        return parts

    def method_at(self, position):
        for i, m in enumerate(self.methods):
            if m["start"] <= position <= (m["end"] if m["end"] is not None else len(self.text)): return i
        return None

    # ---- locals and parameters -----------------------------------------------------------------
    def _find_locals(self):
        for number, m in enumerate(self.methods):
            ref = self.refs[m["ref"]]
            ref.update(a=self.line(m["at"]), b=self.line(m["end"] or 0))
            doc = self._comment_above(self.line(m["at"]))
            if doc: ref["doc"] = doc
            if m.get("type"): continue

            for name, position in m["params"]: self._declare(number, name, position, "parameter")
            start = self.code.index("{", m["at"]) if "{" in self.code[m["at"]:m["end"]] else m["at"]
            body = self.code[start:m["end"]]
            for x in TYPED_LOCAL.finditer(body):
                if x.group(1).split("<")[0] in NOT_TYPES or x.group(2) in CSHARP_WORDS: continue
                self._declare(number, x.group(2), start + x.start(2), "variable")
                following = NEXT_LOCAL.match(body, x.end(2))
                while following:
                    self._declare(number, following.group(1), start + following.start(1), "variable")
                    following = NEXT_LOCAL.match(body, following.end(1))
            for x in re.finditer(r"\bvar\s*\(([^)]*)\)\s*=", body):                 # var (a, b) = …
                for name in re.finditer(r"\w+", x.group(1)):
                    self._declare(number, name.group(), start + x.start(1) + name.start(), "variable")
            for x in re.finditer(r"\bout\s+(?:var|[\w<>?]+)\s+(\w+)", body):
                self._declare(number, x.group(1), start + x.start(1), "variable")
            for x in re.finditer(r"(?<![\w.)\]])(\w+)\s*=>", body):
                if x.group(1) != "_": self._declare(number, x.group(1), start + x.start(1), "short-lived name")

    def _declare(self, method, name, position, kind):
        same_name = self.locals.setdefault((method, name), [])
        if any(p == position for p, _ in same_name): return
        ref = self.ref(("local", method, name, position), n=name, k=kind, d=self.line(position), m=self.method_ref(method))
        same_name.append((position, ref)); same_name.sort()
        if len(same_name) > 1:
            for _, r in same_name: self.refs[r]["sure"] = False

    def _comment_above(self, line):
        found, i = [], line - 1
        while i >= 1 and (text := self.lines[i - 1].strip()) and text.startswith(("//", "[")):
            if text.startswith("//"): found.insert(0, text.lstrip("/ "))
            i -= 1
        return re.sub(r"\s+", " ", re.sub(r"</?\w+[^>]*>", " ", " ".join(found))).strip()

    # ---- SQL: inside strings, or a whole .sql file ---------------------------------------------
    def _find_sql(self):
        if self.language == "sql":
            self.sql_strings = [(0, len(self.text), None)]
        else:
            for m in re.finditer(r"s+", self.kind):
                if self._looks_like_sql(self.text[m.start():m.end()]):
                    self.sql_strings.append((m.start(), m.end(), self.method_at(m.start())))

        for start, end, method in self.sql_strings:
            sql, method_ref = self.text[start:end], self.method_ref(method)
            tables = [x for x in SQL_TABLE.finditer(sql) if x.group(2).upper() not in SQL_WORDS]
            short = {x.group(3).lower() for x in tables if x.group(3) and x.group(3).upper() not in SQL_WORDS}
            for x in tables:
                keyword, name, short_name = x.groups()
                if keyword == "UPDATE" and name.lower() in short: continue        # UPDATE source … FROM #Orders source
                table = self.ref(("table", name.lower()), n=name, k="temporary table" if name[0] == "#" else "table",
                                 d=self.line(start + x.start(2)))
                if short_name and short_name.upper() not in SQL_WORDS:
                    alias = self.ref(("alias", method, short_name.lower()), n=short_name, k="short name for a table",
                                     d=self.line(start + x.start(3)), m=method_ref)
                    self.short_names[method, short_name.lower()] = table
                    self._link(table, alias, start + x.start(3), "short name for")
            for x in re.finditer(r"\bAS\s+\[?(\w+)\]?\s*(?=,|\n|FROM)", sql, re.I):
                if x.group(1).upper() in SQL_WORDS: continue
                name = x.group(1).lower()
                self.result_columns[method, name] = self.ref(("made", method, name), n=x.group(1), k="result column",
                                                             d=self.line(start + x.start(1)), m=method_ref)

    @staticmethod
    def _looks_like_sql(text):
        several_lines = "\n" in text and re.search(r"\b(SELECT|FROM|WHERE|JOIN|UPDATE|INSERT|DELETE|AND)\b", text)
        return several_lines or re.search(r"\b(SELECT|UPDATE|INSERT INTO|DELETE FROM)\b.*\b(FROM|SET|WHERE)\b", text)

    def _sql_around(self, position):
        return next((s for s in self.sql_strings if s[0] <= position < s[1]), None)

    # ---- which name is this? -------------------------------------------------------------------
    def resolve(self, position, name):
        """The ref id for the code name at this position; None when this file doesn't say where it's made."""
        if self.code[position - 1] == "." and not self.code[:position].endswith(("this.", "..")):
            return None                                   # a member of something else
        method = self.method_at(position)
        declared = self.locals.get((method, name)) if method is not None else None
        if declared:
            earlier = [ref for p, ref in declared if p <= position]
            return earlier[-1] if earlier else declared[0][1]
        for kind in ("method", "field", "type"):
            if (kind, name) in self.ids: return self.ids[kind, name]
        return None

    # ---- calls to methods of this file ---------------------------------------------------------
    def _find_calls(self):
        names = {m["name"] for m in self.methods if not m.get("type")}
        if not names: return
        declared_at = {m["at"] for m in self.methods}
        longest_first = "|".join(sorted(map(re.escape, names), key=len, reverse=True))
        for x in re.finditer(r"(?<![\w.])(" + longest_first + r")\s*\(", self.code):
            if x.start(1) in declared_at or self.code[:x.start()].rstrip().endswith("new"): continue
            caller = self.method_at(x.start())
            if caller is None: continue
            close = self._closing_bracket(x.end() - 1)
            self.calls.append({"by": caller, "to": next(m for m in self.methods if m["name"] == x.group(1)),
                               "pos": x.start(1), "close": close, "args": self._split_arguments(x.end(), close)})

    def _statement(self, position):
        """Start and end of the statement around a position; the brackets of for/foreach/if belong to it."""
        start, depth = position, 0
        while start > 0:
            ch = self.code[start - 1]
            if ch in ")]": depth += 1
            elif ch in "([": depth -= 1
            elif ch in ";{}" and depth <= 0: break
            start -= 1
        end, depth = start, 0                             # from the start again, so brackets around the position are counted
        while end < len(self.code):
            ch = self.code[end]
            if ch in "([{": depth += 1
            elif ch in ")]}": depth -= 1
            elif ch == ";" and depth <= 0: break
            if ch == "{" and depth == 1 and self.code[start:end].lstrip().startswith(BLOCK_STARTERS): break
            end += 1
        return start, end

    def _receivers(self, call):
        """Names that get what the call returns: var x = await F(…) or foreach (var x in F(…))."""
        start, _ = self._statement(call["pos"])
        before = self.code[start:call["pos"]]
        if not (re.search(r"=(?![=>])", before) or re.search(r"\bin\b", before)): return []
        return [ref for (method, _), declared in self.locals.items() if method == call["by"]
                for position, ref in declared if start <= position < call["pos"]]

    # ---- every name on every line --------------------------------------------------------------
    def _put(self, position, length, ref):
        line = self.line(position)
        self.tokens.setdefault(line, []).append((position - self.starts[line - 1], length, ref))
        if line not in self.refs[ref]["uses"]: self.refs[ref]["uses"].append(line)

    def _find_tokens(self):
        for x in IDENTIFIER.finditer(self.code):
            name = x.group()
            if name in CSHARP_WORDS or name == "_": continue
            ref = self.resolve(x.start(), name)
            if ref is None: ref = self.ref(("unknown", name), n=name, k="unknown", d=self.line(x.start()), sure=False)
            self._put(x.start(), len(name), ref)
        for x in re.finditer(r"s+", self.kind):
            if self._sql_around(x.start()): self._find_sql_tokens(x.start(), x.end())
            else: self._find_quoted_name(x.start(), self.text[x.start():x.end()])
        for on_line in self.tokens.values(): on_line.sort()
        for ref in self.refs:
            if ref["src"] == self.src: ref["uses"] = sorted(line for line in ref["uses"] if line != ref.get("d"))

    def _query_parameter(self, method, name, position):
        kind = "variable" if self.language == "sql" else "value handed to the query"
        return self.ref(("sqlparam", method, name.lower()), n=name, k=kind, d=self.line(position), m=self.method_ref(method))

    def _find_quoted_name(self, position, text):
        """A string that is just a name: "@ChangedSince" fills a query, reader["Total"] reads a result column."""
        quoted = re.fullmatch(r'"(@?\w+)"', text)
        if not quoted: return
        name, method = quoted.group(1), self.method_at(position)
        if name[0] == "@":
            ref = self._query_parameter(method, name, position)
            self.refs[ref]["d"] = self.line(position)
            self.param_fills.setdefault(ref, position)
        else:
            ref = self.result_columns.get((method, name.lower()), self.ids.get(("column", name.lower())))
        if ref is not None: self._put(position + 1, len(name), ref)

    def _find_sql_tokens(self, start, end):
        sql, method = self.text[start:end], self.method_at(start)
        for x in SQL_NAME.finditer(SQL_NOISE.sub(lambda noise: " " * len(noise.group()), sql)):
            name, low, position = x.group(), x.group().lower(), start + x.start()
            after_dot = sql[x.start() - 1] == "."
            if name.upper() in SQL_WORDS or name == "@": continue
            made_here = self.result_columns.get((method, low))
            if name[0] == "@": ref = self._query_parameter(method, name, position)
            elif ("table", low) in self.ids and not after_dot: ref = self.ids["table", low]
            elif (method, low) in self.short_names: ref = self.ids["alias", method, low]
            elif made_here is not None and not after_dot and self.line(position) == self.refs[made_here]["d"]: ref = made_here
            else:
                ref = self.ref(("column", low), n=name, k="column", d=self.line(position))
                owner = re.search(r"(\w+)\.$", sql[:x.start()])
                if owner and (method, owner.group(1).lower()) in self.short_names:
                    self._link(self.short_names[method, owner.group(1).lower()], ref, position, "column of")
            self._put(position, len(name), ref)

    def _index_repeated_names(self, keep):
        """For languages this file doesn't follow: names that appear more than once, or that the review explains."""
        found = [x for x in IDENTIFIER.finditer(self.text) if x.group() not in SCRIPT_WORDS and len(x.group()) > 1]
        times = {}
        for x in found: times[x.group()] = times.get(x.group(), 0) + 1
        for x in found:
            if times[x.group()] > 1 or x.group() in keep:
                self._put(x.start(), len(x.group()), self.ref(("name", x.group()), n=x.group(), k="name", d=self.line(x.start())))
        for ref in self.refs:
            if ref["src"] == self.src: ref["uses"] = [line for line in ref["uses"] if line != ref["d"]]

    # ---- how a value travels -------------------------------------------------------------------
    def _link(self, a, b, position, how):
        """a goes to b. Kept once per pair."""
        if a == b or any(to[0] == b for to in self.refs[a]["to"]): return
        self.refs[a]["to"].append([b, self.line(position), how])
        self.refs[b]["from"].append([a, self.line(position), how])

    def _names_between(self, a, b, skip=()):
        found = []
        for x in IDENTIFIER.finditer(self.code, a, b):
            if x.group() in CSHARP_WORDS or any(s <= x.start() < e for s, e in skip): continue
            ref = self.resolve(x.start(), x.group())
            if ref is not None and ref not in [r for r, _ in found]: found.append((ref, x.start()))
        return found

    def _follow_values(self):
        for call in self.calls: self._follow_call(call)
        for (method, name), declared in self.locals.items():
            for position, ref in declared:
                if self.refs[ref]["k"] == "variable": self._follow_assignment(method, name, position, ref)
        for ref, position in self.param_fills.items(): self._follow_fill(ref, position)
        for x in re.finditer(r"\breturn\b", self.code): self._follow_return(x)

    def _follow_call(self, call):
        caller, target = self.methods[call["by"]]["ref"], call["to"]
        line, number = self.line(call["pos"]), self.methods.index(target)
        callers = self.refs[target["ref"]].setdefault("callers", [])
        if [caller, line] not in callers: callers.append([caller, line])
        called = self.refs[caller].setdefault("calls", [])
        if target["ref"] not in [c[0] for c in called]: called.append([target["ref"], line])

        order = [name for name, _ in target["params"]]
        params = {name: self.locals[number, name][0][1] for name in order if (number, name) in self.locals}
        for i, (a, b) in enumerate(call["args"]):
            named = re.match(r"\s*(\w+)\s*:(?!:)", self.code[a:b])                  # fullSync: true
            name = named.group(1) if named else (order[i] if i < len(order) else None)
            if name not in params: continue
            for ref, position in self._names_between(a + (named.end() if named else 0), b)[:2]:
                if self.refs[ref]["k"] in VALUES: self._link(ref, params[name], position, "passed to")
        for receiver in self._receivers(call): self._link(target["ref"], receiver, call["pos"], "result kept in")

    def _follow_assignment(self, method, name, position, ref):
        start, end = self._statement(position)
        equals = re.compile(r"\s*(?:=(?!=)|\bin\b|\)\s*=)").match(self.code, position + len(name))
        if not equals: return
        inside_calls = [(c["pos"] + len(c["to"]["name"]), c["close"]) for c in self.calls if start <= c["pos"] < end]
        if re.compile(r"[^;,()]*,\s*\w+\s*=(?!=)").match(self.code, equals.end()):    # int a = 0, b = 0: stop at the comma
            end = equals.end() + self.code[equals.end():end].index(",")
        for source, at in self._names_between(equals.end(), end, inside_calls)[:6]:
            column = re.compile(r'\["(\w+)"\]').match(self.text, at + len(self.refs[source]["n"]))
            if column and (method, column.group(1).lower()) in self.result_columns: continue    # the column is the better answer
            if source != ref and self.refs[source]["k"] not in ("short-lived name", "type"):
                self._link(source, ref, at, "result kept in" if self.refs[source]["k"] == "method" else "used to make")
        for x in re.finditer(r'\["(\w+)"\]', self.text[equals.end():end]):
            column = self.result_columns.get((method, x.group(1).lower()))
            if column is not None: self._link(column, ref, equals.end() + x.start(), "read into")

    def _follow_fill(self, ref, position):
        """command.Parameters.AddWithValue("@Name", value) or ….Add("@Name", …).Value = value"""
        _, end = self._statement(position)
        rest = self.code[position:end]
        comma = re.compile(r'"@\w+"\s*,').match(self.text, position)
        if "=" in rest and ".Value" in rest.split("=")[0]: start = self.code.find("=", position, end) + 1
        else: start = comma.end() if comma else position
        for source, at in self._names_between(start, end)[:2]: self._link(source, ref, at, "fills")

    def _follow_return(self, found):
        method = self.method_at(found.start())
        if method is None: return
        _, end = self._statement(found.start())
        # "return x" hands x back; "return x.Plus(y)" only uses it
        how = "handed back as" if re.fullmatch(r"\s*\w+\s*", self.code[found.end():end]) else "handed back via"
        for ref, position in self._names_between(found.end(), end)[:4]:
            if self.refs[ref]["k"] not in VALUES: continue
            for call in self.calls:
                if call["to"] is self.methods[method]:
                    for receiver in self._receivers(call): self._link(ref, receiver, position, how)

    # ---- for the page --------------------------------------------------------------------------
    def class_at(self, line):
        position = self.starts[line - 1]
        return next((name for name, a, b in self.classes if a <= position <= b), None)

    def path(self, a, b):
        """Who calls the method around lines a to b, outermost first; None outside any method."""
        def overlap(m):
            return min(b, self.line(m["end"] or 0)) - max(a, self.line(m["at"])) + 1

        best = max(self.methods, default=None, key=lambda m: max(0, overlap(m)))
        if best is None or overlap(best) < 1: return None
        chain, seen = [best["ref"]], set()
        while chain[0] not in seen:
            seen.add(chain[0])
            callers = []
            for ref, _ in self.refs[chain[0]].get("callers", []):
                if ref not in callers and ref != chain[0]: callers.append(ref)
            if len(callers) != 1: return {"up": len(callers), "chain": chain}
            chain.insert(0, callers[0])
        return {"up": 0, "chain": chain}
