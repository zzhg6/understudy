---
name: spillover
description: Decide whether to hand a task to Gemini via the Antigravity CLI (agy), based on live Claude and agy quota, and run it. Use before starting any large, well-defined coding task, long-file reading, audio/video, bulk edit or code review.
allowed-tools: Bash(spillover:*)
---
1. `spillover route` prints your Claude 5h usage, the tier, what to delegate at that tier, and a model per kind. Don't delegate tasks you could finish in a few tool calls; the handoff costs more than it saves.
2. Write one self-contained brief (goal, files, constraints) and run it (Bash `run_in_background: true` in interactive sessions):
   `spillover run <kind> --dir <repo> --check "<test command>" "<brief>"`
   kinds: code, plan (long/multi-step), shell, longctx, bulk, review, media.
3. Tell the user one line: `→ agy <model>: <task>`.
4. The result JSON has `check.exit`, `changed` and `diffstat`. If the check passed, skim the diff of risky files only. If it failed, fix it yourself or re-delegate with the error. Exit 3: quota gate said no, do it yourself.
