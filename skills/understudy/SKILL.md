---
name: understudy
description: Decide whether to hand a task to Gemini via the Antigravity CLI (agy), based on live Claude and agy quota, and run it. Use before starting any medium or large coding task, long-file reading, audio/video, bulk edit or code review.
allowed-tools: Bash(understudy:*)
---
Size a task by what it would take you alone:
- S: up to 5 tool calls and about 2k output tokens. Keep it unless your 5h use is over 75% (`run --size S` refuses below that).
- M: 6-20 tool calls, or about 2-8k output tokens.
- L: more than that, or 3+ files / about 300+ new lines.

Kinds:
- code: one scoped change with a done-check (feature, fix, tests).
- multistep: a long job with dependent steps (refactor, migration, port). Neon plans, Helium executes.
- review: read-only second opinion on a diff or files.
- longctx: read-only questions over files too big to grep.
- bulk: mechanical edits across many files (renames, codemods, boilerplate).
- media: audio, video or images to transcribe or summarize.

1. `understudy route` prints your Claude 5h usage, the tier and what to hand off at that tier.
2. If the task qualifies, write one self-contained brief (goal, exact files, constraints) and run it (Bash `run_in_background: true` in interactive sessions):
   `understudy run <kind> --size <S|M|L> --dir <repo> --check "<test command>" "<brief>"`
   For review, longctx and media leave `--check` out, never pass `true`: the answer is the result, and it comes back in the JSON.
   One diff or one question per job. Split a wide review by part: every step re-reads all that was read before it, so a step in a wide job costs more (measured: 1.7x at over 50 tool calls against under 25). The same goes for Claude subagents.
   If the job must go to agy, add `--wait 300` to a background command: it queues until the quota is there (up to 300 minutes). Never in the foreground, where the Bash timeout kills it. Do not poll the quota yourself.
   Need several jobs before you can go on? Start them in one background command that ends with `wait`, so you are woken once.
3. Tell the user one line: `→ agy <model>: <task>`. Keep working meanwhile.
4. Review light. The result JSON has `check.exit`, `changed` and `diffstat`.
   - Check passed: trust it. Read only `diffstat` and `changed`. Open a file only if it touches auth, secrets, migrations, deletions or files outside the brief.
   - `ok` false: the job is not done, whatever the check says.
   - Check failed, or `check` is null on a job that edits files: read the diff, then fix it yourself or re-run with the error.
   - After a review: work from its findings and open only the lines they name. Do not read the whole diff again.
   - Exit 3: a quota or size gate said no. If the error says other runs reserved the quota, retry when one of them finishes. Otherwise do it yourself.
