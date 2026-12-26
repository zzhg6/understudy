# understudy

Your Claude Code usage decides what gets handed to Gemini.

understudy is a Claude Code plugin for people who pay for both Claude and Google AI (Antigravity). Before a task, Claude checks how much of its 5-hour limit you've used and how much Antigravity (`agy`) quota you have left. The more Claude you've burned, the more work goes to Gemini. Claude still plans, and checks the result.

Tasks are sized by what Claude would need to do them alone:

- S: up to 5 tool calls and about 2k output tokens. Never handed off, since the handoff costs more.
- M: 6-20 tool calls, or about 2-8k output tokens.
- L: more than that, or 3+ files / about 300+ new lines.

| Claude 5h used | Handed to agy |
|---|---|
| < 30% | L tasks, reading too big to grep, audio/video, second-opinion reviews |
| 30-50% | M and L tasks that have a test or other done-check |
| 50-75% | M and L tasks |
| > 75% | everything, S tasks included, except decisions and final review |

When agy's Gemini pool drops under 20% for the 5-hour window, understudy switches to agy's Claude pool. When both are low, Claude does the work itself.

Parallel runs reserve quota. Each run holds what it is expected to use, based on earlier runs of the same model and kind (10% for Gemini and 30% for the Claude pool until there are three). A run starts only if 20% of the 5-hour window would be left after all reservations. Otherwise it exits with code 3 and says why. This also applies when you name a model with `--model`.

## Install

You need macOS, Claude Code, Python 3 and the [Antigravity CLI](https://antigravity.google/docs/cli-using) signed in.

```sh
claude plugin marketplace add zzhg6/understudy
claude plugin install understudy@understudy
```

Then, inside Claude Code, turn on the daily model refresh:

```
! understudy schedule on
```

## Use

The skill tells Claude to run `understudy route` before medium and large tasks, so normally you do nothing. You can also call it yourself:

```sh
understudy route              # claude5h=62% tier=2 | agy gemini5h=87% left | delegate: ... | pool=gemini ...
understudy run code --size L --dir . --check "pytest -q" "Implement X in foo.py ..."
understudy status             # quotas, measured quota cost per model, last refresh
```

`run` calls `agy -p` headless and runs your check command. It prints one short JSON line with the changed files, diff stat, check result, tokens and quota used. The full output goes to `~/.understudy/runs/`. Answers of read-only kinds (review, longctx, media) are printed up to 25,000 characters, others up to 2,500.

- `ok` is false when agy fails or ends without an answer.
- `check` is `null` when there was no check. A check that cannot fail, such as `true`, counts as none. Reviews usually have none: read the answer.
- Without quota, `run` stops with exit 3. With `--wait 300` it queues instead: it looks once a minute, for up to 300 minutes, and starts when the quota is back or another run has given its share free.
- `quota_pp` is what the whole pool lost during the run. `quota_shared_with` says how many other runs overlapped and are included in it. `understudy status` splits such readings between the runs by tokens, so its averages are estimates (`~`).

## Kinds and default models

| Kind | What it's for | Gemini model |
|---|---|---|
| code | one scoped change with a done-check (feature, fix, tests) | Helium (high) |
| multistep | a long job with dependent steps (refactor, migration, port) | Orchestrator (Neon plans, Helium executes) |
| review | read-only second opinion on a diff or files | Helium (high) |
| longctx | read-only questions over files too big to grep | Helium (high) |
| bulk | mechanical edits across many files | Helium (medium) |
| media | audio, video or images to transcribe or summarize | Helium (medium) |

Defaults come from the speed test below. Neon ties Carbon on intelligence indexes and runs about 2.5x faster for less, so Neon does the planning inside Orchestrator for `multistep`. Every other kind runs on Helium.

A launchd job checks models once a day at low priority. It replaces models that disappear from `agy models`. When a new Gemini family shows up, it scores it on a graded coding task and switches the bulk slot only if the new model is as accurate, faster and cheaper. It skips the day if your Gemini 5-hour quota is under 50%.

## Does it save Claude usage?

We ran four coding tasks through Opus 5.5 (`claude -p`) twice: once alone, and once with understudy handing the work to Gemini. A hidden grader scored each run. Each task ran once per setup.

| Task | Claude alone (cost, time) | Claude + understudy (cost, time) | Gemini 5h quota used |
|---|---|---|---|
| Interpreter with tests (large) | $0.47, 14.6k output tokens, 107s | $0.34, 3.5k output tokens, 400s | 2.9% |
| `parse_duration` with tests | $0.13, 16s | $0.15, 119s | 1.4% |
| Questions on a 6,000-line log | $0.15, 10s | $0.13, 73s | 0.8% |
| Rename across 15 files | $0.09, 5s | $0.11, 31s | 0.2% |

All eight runs passed every hidden check (26 of 26 on the interpreter). On the large task Claude spent 29% less and wrote 76% fewer tokens. It finished 4x later, but Claude can keep working while agy runs. On small tasks the handoff costs about as much as it saves, which is why S tasks stay with Claude until its 5h use passes 75%. Dollar figures are the API-equivalent cost that `claude -p` reports. Subscription limits also scale with tokens used.

### Which agy model is fastest

That 400s run used Neon (high). We reran the interpreter task on agy alone with other models, same spec and grader:

| agy model | Time | Tokens | Gemini 5h quota used | Hidden checks |
|---|---|---|---|---|
| Neon (high) | 368s | 144k | 2.9% | all passed |
| Orchestrator (Neon) | 187s | 84k | 2.0% | all passed |
| Neon (medium) | 133s | 58k | 1.4% | all passed |
| Helium (high) | 82s | 93k | 1.0% | all passed |

Helium (high) finished faster than Claude did alone (107s) and used a third of the quota, so it is now the default for `code`, `review` and `longctx`. Each model ran once; the daily refresh keeps checking.

## How it reads usage

- Claude: `GET api.anthropic.com/api/oauth/usage` with Claude Code's token from the macOS Keychain. ccstatusline and CodexBar read it the same way.
- agy: the same `retrieveUserQuotaSummary` call that `agy usage` makes, with agy's own token. When that token has expired, it runs `agy usage --json` once, which also refreshes it.
- Readings are cached for two to three minutes. A cached read takes 0.08s. A fresh read of both takes about 0.5s, against about 3s for `agy usage`. Nothing polls in the background, except a `run --wait` that you started.

## Caveats

- Both endpoints are undocumented and reuse the CLIs' own login tokens, which is a terms-of-service grey area. Set `UNDERSTUDY_OFFICIAL=1` to use only `agy usage`. Claude's usage is then unknown and understudy stays on the lowest tier.
- In headless mode agy runs shell commands without asking. Delegate inside a git repo so you can review and revert.
- Not affiliated with Anthropic or Google. MIT license.
