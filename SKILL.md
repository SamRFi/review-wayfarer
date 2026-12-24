---
name: review-wayfarer
description: Review a code change with the user through a local, offline HTML page that tells the change as short stories (journeys) - moving cards, plain words, the exact code before and now, risks and decisions. Use after implementing a non-trivial change, when the user asks to review a commit, branch or uncommitted work, and whenever the user pastes text that starts with "Review <id> ·" (a question from the page) or "Review <id>: decisions".
---

# Review wayfarer

The user understands a change best as a story: one real example travels through the code, step by step, and every
step shows the lines that do it. The page holds the story; chat is for questions and decisions. Nothing is
uploaded: the page and its data stay on this machine.

## When to use it

- **Use the page** for any change with behaviour, judgement, risk, or more than ~20 changed lines.
- **Chat only** for trivial changes (a few lines, no judgement call): a short summary of what changed and how it was
  verified, and that the page was skipped.
- Unsure? Use the page. A small change is simply one journey with one or two steps.

## Where things live

- Tools: `~/.claude/skills/review-wayfarer/scripts/` (`build.py` is the only one you run).
- Reviews: `~/.claude/reviews/<repo-folder-name>/<id>/content.json` → `review.html` next to it.
  `<id>` is short and stable, e.g. `2026-11-10-invoice-rounding`.
- Format: `reference/content-format.md`. A complete small example: `tests/demo/content.json`.
- Never write review files into the repository. Never commit them.

## Workflow

1. **Inspect the whole task-related diff yourself first.** Separate it from unrelated working-tree changes; those go
   under `unrelated` with a reason and are never touched.
2. **Find the journeys** (see below), then write `content.json`. For a large review, generate it with a short script in
   the scratchpad; that saves a lot of typing.
3. **Build:** `python ~/.claude/skills/review-wayfarer/scripts/build.py <content.json>`. It must exit 0. It refuses a
   changed line nobody tells, a coloured phrase that points at code that isn't there, and an undeclared changed file.
   Fix the content, never the check.
4. **Do your own homework before handing over** (see below), and rebuild with what you found.
5. **Hand over in chat, briefly:** the page path, what the change does in one or two sentences, which journeys need the
   user's judgement, and what verification actually ran (exact commands for what didn't). Don't retell the page.
6. **Respond to what comes back** (see *What the user pastes*).
7. **Before calling it commit-ready**, run `build.py <content.json> --check`. It must say `UP TO DATE`, no problems.

## Your own homework

The user gets choices, not chores. Before handing over, go through every `unsure`, every risk that says "not checked" and
every option, and ask: could I find this out myself?

- **Yes:** do it now. Read the other repository, run the test, follow the message to whoever receives it. Then tell the
  answer in the step, with its evidence.
- **Yes, but it needs permission or access** (a database, a server, a login): ask for exactly that in chat, as one clear
  question. Until then the step stays `unsure` and says what is missing.
- **No, nobody can know this now:** say so in the step, and what each choice means if it turns out one way or the other.

"First check whether…" is therefore never an option in the page. Never hide what you couldn't find out.

## Finding the journeys

- **A journey answers one question a curious reader would ask**, in the order things happen: "Which orders do we look
  at?", "Did anything change?". Usually one to six. The title is that question.
- **It follows one real example** through the code: named things with real-looking values ("order 1042, one line
  changed"). Choose an example that shows the interesting case. Use real things, not an invented world.
- **One companion for the whole road.** Choose one main example and let it travel through every journey of the story,
  under the same name and with the same values, so the reader never has to learn it again. Others join only where they
  show something it can't. If it really can't come along, say so in the `intro`.
- **Before and now follow the same example**, so the difference is visible. If there was no old version, `before` is
  one sentence saying so.
- **What-if journeys** (`"whatif": true`) play out a material risk or a consequence: what if this fails halfway, what
  if someone deletes a line. Each one starts from the step where it could happen: that step's risk links to it (`play`).
  Every real risk is visible in the step where it bites; none is only mentioned in chat.
- **Every file is covered**, also when the change is only configuration: show what the setting does to the example.

## Writing a step

- **One idea per step**, in the order the code runs. Three to six steps per version is comfortable.
- **`story`: for a clever 12-year-old who has never coded.** Short sentences, everyday words, concrete values. Say what
  happens and why it matters. Friendly, never cute or talking down.
- **`precise`: one or two exact sentences** for the reader who wants the real term, the exception or the number. It adds
  something; it doesn't repeat the story. Leave it out when there's nothing to add.
- **Colours tie words to code.** Mark two to four phrases, `[[line|each line]]`, and point each at the exact piece of
  code that does it. `rule` (what the code does) and `exception` (when it goes differently) mean the same in every
  review; name up to three things of your own. Pick a phrase whose code really shows it.
- **`evidence` says what was actually observed:** `seen` (ran, and the result was seen), `counted` (measured or
  calculated), `read` (only read in the code), `unsure` (an assumption, or not checked). Never upgrade `read` to `seen`
  because it seems obvious. Attach the test when there is one.
- **The stage** lists every card in every step: where it is, and what happened to it. Change a card's text when its
  value changes.
- **`was`** shows the old lines next to the new ones, or says there were none.

## Every changed line has a place

A line is *shown* in a step, *folded* with a reason (`fold` inside a snippet, `also` under it), or a *small thing* in
`rest` with a reason. The build prints the numbers and the page shows them.

- Show the lines that decide something. Fold column lists, plumbing and the start of a method.
- `rest` is for changes without behaviour: a version number, documentation, a moved helper. Anything that can change what
  the program does belongs in a step.
- Never let the numbers suggest the user read folded code.

## Names

`names` gives plain words for the names a newcomer trips over: `"anchorDate": ["The date the sync counts back from.",
"6 May"]` (the second part is its value in the story, optional). Ten to forty is plenty. Everything else in the pop-up,
where a name comes from, where it goes, who calls it, is calculated; don't write that by hand.

It is name matching, not compiling. C# and the SQL inside it are followed; `.sql` files show tables and columns; JS, TS,
Vue, Python and PowerShell only show where the same name appears.

## Decisions

Each journey ends with a question. The default options are accept, change, later and skip. For a real judgement call,
write your own `options`, and usually your own `question`: the consequence of each option in `hint`, your suggestion first
and marked as such.

**Your own options are the signal.** The page marks those journeys with "Needs your judgement" and names them at the top
of the list, so attention goes where it's needed. Give a journey its own options only when reasonable people could choose
differently. A journey without the mark is not accepted by itself: it waits for the user's yes like any other.

## What the user pastes

- **`Review <id> · journey 1, step 4 · About …`** is a question about a name or a line. Answer in chat: plain words
  first, then precisely, short. If the answer shows that the story is wrong or leaves out something others would trip
  over, correct the page as well and rebuild.
- **`Review <id>: decisions (diff <fingerprint>)`** followed by one line per journey, with how many steps were opened:
  - Run `--check` first. If it's stale, say so before anything else.
  - Accepted: acknowledge briefly. "Decide later" and "Skip" are resolved with an exception, never "accepted".
  - A change is requested: diagnose, make the smallest safe change, verify. Then update the journeys it touches and
    **increment their `rev`**, which reopens those decisions in the page, and say in `changes` what became different, in
    one plain sentence. The page finds the steps that read differently by itself; the others stay walked. Rebuild and
    `--check`.
  - "Opened 4 of 9 steps" says how far they walked, not how well. Never hold it against a decision and never ask them to
    open the rest; the page itself points at a risk they haven't seen. Never say they reviewed what they didn't open.
  - A note with a question: answer it in chat; put it in the page if it changes the story.
- Text about a *lens* or a *node* comes from an old page; answer that in chat.

Changed code or a changed conclusion always goes into the page, not only into chat.

## Commit-readiness

Report these separately: implementation complete · page built and `--check` up to date · automated verification run (or
exactly what wasn't and why) · every journey decided (none reopened) · remaining risks and unrelated changes. Only when
all hold is the change commit-ready. Suggest a commit message then. Never commit, push or open a PR unless asked.

## Known limits

- The page can't reach Claude: questions and decisions travel by copy and paste, answers by rebuild and F5.
- Decisions and your place in the story are kept in the browser for that page; clearing site data loses them. The pasted
  decisions are the durable record.
- Reviews from before the journeys (a map with nodes and lenses) still open, and `--check` still tells whether they are
  stale. They can't be rebuilt; to change one, write it as journeys.
- Renamed files appear under their new path. Binary files are listed as changed but not shown.
- Changing the tools? Run `python -m unittest discover -s ~/.claude/skills/review-wayfarer/tests`.
