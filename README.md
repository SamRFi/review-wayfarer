# review-wayfarer

Review code changes made by an AI agent by walking through them, in a calm, local HTML page
instead of a long chat scroll. You're the wayfarer: one step at a time, at your own pace, with
side paths for what could go wrong and always a way back.

The agent turns a diff into a few short **journeys**. Each one answers a question, such
as "Why didn't the invoice add up?", by following one real example through the code. Cards
move from step to step, and next to every step stand the exact lines that do it. You decide
per journey and paste your decisions back into chat.

![A step of a journey: moving cards, plain words, and the code in matching colours](docs/story.png)

![Click any name in the code to see what it is and where it comes from](docs/name.png)

![Every changed file, before and after, with the step that tells each change](docs/files.png)

## Why

Reviewing an agent's work in chat tends to become either a wall of code or a summary you
have to take on trust. A story is easier to reason about, as long as it stays tied to the code:

- **Before and now.** The same example goes through the old and the new code, so you see
  what really became different.
- **Plain and precise.** Every step is told so a 12-year-old could follow it, with the
  exact statement underneath when there is more to say.
- **Colours tie words to code.** Hover a coloured phrase and the piece of code that does it
  lights up.
- **Click any name you forgot.** What it is, where it comes from, where it goes, who calls
  it. The build script works this out, so it costs no AI tokens.
- **Risks stand where they bite.** "What if…" journeys play out what could go wrong. Each one
  starts from the step where it could happen, and one click brings you back.
- **Your attention goes where it's needed.** The agent finds out itself what it can find out,
  and the page names the journeys that hold a real choice. The others still wait for your yes.
- **No second full walk.** When something changed after you decided, the page says what, and
  marks the steps that are new or different.
- **Honest evidence.** Every step says whether it was seen running, counted, only read in
  the code, or not checked.
- **Nothing is silently skipped.** The build refuses a page if a changed line isn't shown,
  folded with a reason, or listed as a small thing with a reason, or if a changed file is
  neither reviewed nor declared unrelated. `--check` tells you when the code changed after
  the page was built.
- **Nothing leaves your machine.** The page is a single offline HTML file. Code is read from
  your local git repository and never uploaded.

## How a review flows

1. The agent implements a change, writes the journeys in a `content.json`, and builds the page.
2. You open the page and walk through the journeys. The page remembers where you were in each.
3. Something unclear? Click the name, or choose **Ask in chat**: the page copies a question
   that tells the agent exactly where you are. The answer comes in chat; if the story was
   wrong or incomplete, the agent corrects the page too.
4. Decide per journey. If it holds a risk you haven't seen, the page points at it. **Copy
   decisions for chat** sends your decisions back to the agent, with how many steps you opened. After
   a requested change, the journeys it touches get a new revision and show "↺ Changed since you
   decided", with what became different.
5. Commit-ready means: `--check` is up to date, every journey is decided, and verification
   ran (or its limits were accepted).

## Requirements

- An agent that supports skills. Built for [Claude Code](https://claude.com/claude-code).
  `SKILL.md` follows the Agent Skills format, so other agents may work too, but
  that's untested.
- `git` and Python 3 on your PATH (tested with 3.13). The scripts use only the standard library.
- A modern browser.

## Install

Clone into your personal skills folder:

```bash
# macOS / Linux / Git Bash
git clone https://github.com/SamRFi/review-wayfarer.git ~/.claude/skills/review-wayfarer
```

```powershell
# Windows PowerShell
git clone https://github.com/SamRFi/review-wayfarer.git "$HOME\.claude\skills\review-wayfarer"
```

Claude Code picks it up automatically. Review pages are written to
`~/.claude/reviews/<repo>/<review-id>/`, outside your repositories.

## Suggested root instruction

The skill knows *how* to build a review. Your root instructions (for Claude Code:
`~/.claude/CLAUDE.md`) should say *when* to use it and what principles it serves.
A starting point to copy and adapt:

```markdown
## Human Review

After implementing a change, review it with the `review-wayfarer` skill: a local, offline HTML
page (never uploaded, never written into the repository) that tells the change as short
journeys: one real example moves through the code, before and now, next to the exact lines.

- **The page tells the story; chat answers questions and decides.** When I paste a question
  from the page, answer it in chat, short and in plain words. Correct the page and rebuild
  when its story turns out wrong or incomplete, and whenever code or a conclusion changes.
- **Trivial changes** (a few lines, no judgment call) get a short chat summary instead: what
  changed, how it was verified, and that the page was skipped.
- **Every step shows its evidence, and risks stand where they bite.** Never leave a risk,
  assumption or judgment call for me to find.
- **Accountability, not exhaustive reading.** Every changed line is shown, folded with a
  reason, or listed as a small thing with a reason. Unrelated working-tree changes are
  declared and left untouched. Never imply I read code I didn't open.
- **Decisions are explicit, one per journey.** Questions, silence or viewing code are not
  acceptance. Deferred and skipped are resolved with exceptions, never "accepted".
- **When I challenge something:** decide whether the intended contract changed or the
  implementation missed it, make the smallest safe correction, rerun affected verification,
  update the affected journeys (bumping their revision so earlier decisions reopen), and
  keep unaffected progress.

## Commit-Readiness

A change is commit-ready only when the review page's `--check` reports it up to date, every
journey is accepted, deferred or skipped (none reopened or pending), verification passed or
its limits were accepted, and risks and unrelated changes were surfaced. Never commit or push
unless I ask.
```

## Building by hand

The agent normally does this, but you can too:

```bash
python ~/.claude/skills/review-wayfarer/scripts/build.py path/to/content.json          # writes review.html next to it
python ~/.claude/skills/review-wayfarer/scripts/build.py path/to/content.json --check  # stale? gaps? builds nothing
```

The `content.json` format is described in
[`reference/content-format.md`](reference/content-format.md). A review can cover
uncommitted work (including untracked files), one commit, or a range.

## Known limits

- The page can't talk to the agent: questions and decisions travel by copy-paste, and
  corrections arrive by rebuild plus refresh. If the browser blocks clipboard access on
  `file://`, the page shows the text to copy by hand.
- Decisions are stored in the browser's localStorage for that page. Clearing site data
  loses them; the pasted decisions in chat are the durable record.
- The background behind a name comes from matching names, not from compiling, so it can miss
  or mix up things. Where it isn't sure, it says "Probably". C# and the SQL inside it are
  followed best. `.sql` files show tables and columns. JS/TS/Vue, Python and PowerShell only
  show where the same name appears.
- Reviews made before the journeys still open and can still be checked with `--check`, but
  can't be rebuilt.
- Renamed files appear under their new path only. Binary files are listed as changed but not
  shown.

## Repository layout

```
SKILL.md                     instructions the agent follows
reference/content-format.md  the content.json format
scripts/build.py             builds the page and checks whether it is still up to date
scripts/diff_source.py       reads diffs and files from git or disk
scripts/stories.py           checks the journeys, attaches their code, accounts for every changed line
scripts/background.py        works out the background behind the names in the code
scripts/code_index.py        finds the names in one file
scripts/template.html        the page itself (no external dependencies)
tests/                       the tests, and a small complete example in tests/demo
docs/                        screenshots of that example
```

Run the tests with `python -m unittest discover -s tests`.
