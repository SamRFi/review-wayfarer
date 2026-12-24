# content.json format

One file per review, UTF-8. Texts may contain simple inline HTML (`<b>`, `<i>`, `<code>`); write a literal `<` as `&lt;`.
`tests/demo/content.json` is a complete small example, and the tests keep it working.

```jsonc
{
  "id": "2026-11-10-invoice-rounding",          // stable; also the browser storage key
  "title": "Invoice rounding",                   // 2 to 4 words
  "subject": "Round every invoice line, not just the total",
  "repo": "C:/Users/me/code/some-repo",          // absolute; forward slashes are fine
  "source": { "type": "worktree", "base": "HEAD" },
  //        { "type": "commit", "commit": "<sha>" }
  //        { "type": "range", "base": "<sha|ref>", "head": "<sha|ref>" }

  "files": {                                      // short keys (letters and digits), used by every range below
    "C": { "path": "src/InvoiceCalculator.cs" },
    "P": { "path": "src/InvoicePrinter.cs", "kind": "context" }     // unchanged code a step needs to show
  },
  "unrelated": [ { "pattern": "tmp/*", "reason": "Was already there" } ],   // changed, but not part of this review

  "colours": { "line": "an invoice line", "total": "the total" },   // at most 3; rule and exception always exist
  "names": { "amount": ["What the customer pays for one line.", "1.01"], "RoundLine": "Turns one line into whole cents." },

  "journeys": [ … ],

  "rest": [                                       // changed lines without behaviour
    { "f": "V", "why": "The version number went up." },                         // the whole file
    { "f": "C", "n": [1, 1], "o": [1, 2], "why": "One extra using." }           // or new and old lines
  ],
  "ship": [ { "h": "Old invoices are not recalculated", "t": "Only new prints use the new rounding." } ],
  "verification": "What actually ran, or that nothing ran and why.",
  "commands": [ "dotnet test --filter InvoiceCalculatorTests" ]
}
```

`context_lines` (default 6) sets how much unchanged code surrounds each change in the file view.

## A journey

```jsonc
{
  "id": "sum",                                    // stable: decisions are stored under it
  "title": "Why didn't the invoice add up?",      // the question it answers
  "intro": "A customer buys 3 screws of € 0.335, twice. We follow those two lines to the total.",
  "whatif": true,                                 // optional: listed under "What if…"
  "rev": 2,                                       // optional, default 1; raise it when code or meaning changes: reopens the decision
  "changes": { "2": "Exactly halfway now goes up, like on the printer." },     // one sentence for every revision after the first

  "cast": {                                       // the cards that move
    "l1": { "colour": "line", "what": "Line 1", "l1": "3 × 0.335", "l2": "is 1.005", "indent": true },
    "t":  { "colour": "total", "what": "Total", "l1": "0.00", "l2": "nothing added yet" }
  },
  "before": { "columns": [ … ], "steps": [ … ], "end": "<b>How it was:</b> …" },   // or a sentence: "There was no check before."
  "now":    { "columns": [ { "id": "round", "name": "Round one line", "real": "RoundLine" } ],
              "steps": [ … ], "end": "<b>How it ends:</b> …" },

  "question": "Is one cent on old invoices okay?",                 // optional; default "Happy with this part?"
  "options": [ { "id": "fine", "label": "Yes, that's fine", "hint": "Suggested. …" }, { "id": "later", "label": "Decide later" } ]
}
```

A journey with its own `options` is marked "Needs your judgement" in the page. Leave `options` out when there's no real
choice; the journey then gets accept, change, later and skip, and still waits for a yes.

After a new `rev`, someone who already decided sees the sentences from `changes` they haven't seen yet, and which steps
are new or different. The build works those steps out from what they say and from the text of their code, so code that
only moved to other lines doesn't count.

`indent` puts a card slightly to the right, for a part that belongs to the card above it. `real` is the method or table
behind a column.

## A step

```jsonc
{
  "title": "Round every line first",
  "story": "Now [[line|each line]] is [[rule|rounded to whole cents]] before anything is added.",
  "precise": "Exactly halfway goes up, away from zero.",                       // optional
  "evidence": ["read", "Read in the code. The test was not run."],             // seen | counted | read | unsure
  "test": { "f": "T", "n": [1, 14] },                                          // optional: behind "Show the test"
  "risk": { "lvl": "warn", "h": "The rule now lives in two places", "t": "…", "play": "old" },   // optional; play: the id of a what-if
                                                                               // lvl: warn, or gone for an old problem that disappears
  "code": [ { "f": "C", "n": [27, 31],
              "links": [ ["line", 30, "line.Quantity * line.UnitPrice"], ["rule", 30, "MidpointRounding.AwayFromZero"] ],
              "fold": [ [28, 29, "the start of the method"] ] } ],
  "nocode": "No code here. This happens at the bank.",                         // instead of code
  "was": { "f": "C", "o": [17, 22] },                                          // or a sentence: "New code. …"
  "also": [ { "f": "C", "n": [40, 60], "why": "the list of columns" } ],       // optional: belongs here, opens on a click
  "stage": { "l1": ["round", "flash", "1.01", "was 1.005"], "t": ["total"] }
}
```

- **Ranges** are inclusive. `"n": [a, b]` counts lines in the version now, `"o": [a, b]` in the version before. Steps in
  `before` normally show `o`; steps in `now` show `n`.
- **`links`**: `[colour, line, text]`. The text must be on that line, exactly. Every colour in the story or `precise` needs a
  link in the step's code, and the other way round. At most four colours per step.
- **`stage`**: `card: [column, state, first line, second line]`. List every card that is visible in this step; the last
  three are optional. States:

| State | Looks like | Meaning |
|---|---|---|
| `""` | normal | it's there |
| `new` | ring | it just appeared |
| `hi` | ring | this step is about it |
| `flash` | ring | its value just changed |
| `out` | dashed, empty | not used, left behind |
| `gone` | dashed, struck through | removed |

## What the build refuses

- a changed line that is not shown, folded or in `rest` (`UNTOLD`; empty lines don't count);
- a changed file that is neither in `files` nor in `unrelated` (`UNDECLARED CHANGE`);
- a link, range, card, column, colour, `play` or name that doesn't exist;
- a coloured phrase without code, or coloured code without a phrase;
- a step without evidence, without code or `nocode`, or, when there is an old version, without `was`;
- a `fold`, `also` or `rest` without a reason;
- a `rev` above 1 without a sentence in `changes` for every new revision, or the other way round;
- a what-if that no step in the story leads to (`play` in that step's `risk`).
