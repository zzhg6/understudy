---
name: understudy
description: Decide whether to hand a task to Gemini via the Antigravity CLI (agy), based on live Claude and agy quota, and run it. Use before starting any medium or large coding task, long-file reading, audio/video, bulk edit or code review.
allowed-tools: Bash(understudy:*)
---
Size a task by what it would take you alone:
- S: up to 5 tool calls and about 2k output tokens. Handing it off costs more than it saves.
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
3. Tell the user one line: `→ agy <model>: <task>`. Keep working meanwhile.
4. The result JSON has `check.exit`, `changed` and `diffstat`. If the check passed, skim the diff of risky files only. If it failed, fix it or re-run with the error. Exit 3 means the quota gate said no: do it yourself.
