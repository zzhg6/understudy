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
   For review, longctx and media leave `--check` out, never pass `true`: the answer is the result, so read it.
3. Tell the user one line: `→ agy <model>: <task>`. Keep working meanwhile.
4. Review light. The result JSON has `check.exit`, `changed` and `diffstat`.
   - Check passed: trust it. Read only `diffstat` and `changed`. Open a file only if it touches auth, secrets, migrations, deletions or files outside the brief.
   - `ok` false: the job is not done, whatever the check says.
   - Check failed, or `check` is null on a job that edits files: read the diff, then fix it yourself or re-run with the error.
   - Exit 3: a quota or size gate said no. If the error says other runs reserved the quota, retry when one of them finishes. Otherwise do it yourself.
