# spillover

Your Claude Code usage decides what gets handed to Gemini.

spillover is a Claude Code plugin for people who pay for both Claude and Google AI (Antigravity). Before a big task, Claude checks how much of its 5-hour limit you've used and how much Antigravity (`agy`) quota you have left. The more Claude you've burned, the more work spills over to Gemini. Claude still plans, and checks the result.

| Claude 5h used | Handed to agy |
|---|---|
| < 30% | large well-defined tasks, reading too big to grep, audio/video, second-opinion reviews |
| 30-50% | + medium tasks that have a test or other done-check |
| 50-75% | + any scoped coding and codebase search |
| > 75% | everything except decisions and final review |

When agy's Gemini pool drops under 20% for the 5-hour window, it switches to agy's Claude pool. When both are low, Claude does the work itself.

## Install

You need macOS, Claude Code, Python 3 and the [Antigravity CLI](https://antigravity.google/docs/cli-using) signed in.

```sh
claude plugin marketplace add zzhg6/spillover
claude plugin install spillover@spillover
```

Then, inside Claude Code, turn on the weekly model refresh:

```
! spillover schedule on
```

## Use

The skill tells Claude to run `spillover route` before large tasks, so normally you do nothing. You can also call it yourself:

```sh
spillover route              # claude5h=62% tier=2 | agy gemini5h=87% left | delegate: ... | pool=gemini ...
spillover run code --dir . --check "pytest -q" "Implement X in foo.py ..."
spillover status             # quotas, measured quota cost per model, last refresh
```

`run` calls `agy -p` headless and runs your check command. It prints one short JSON line with the changed files, diff stat, check result, tokens and quota used. The full output goes to `~/.spillover/runs/`.

## Default routing

| Kind | Model | Why |
|---|---|---|
| code, review, longctx | Gemini 4 Neon (high) | ties Carbon on intelligence indexes, ~2.5x faster, cheaper |
| plan | Orchestrator (Neon) | Neon plans and Helium executes, for long multi-step jobs |
| shell | Gemini 4 Carbon (high) | best Terminal-Bench score |
| bulk, media | Gemini Helium (medium) | fastest in our tests; xhigh costs as much as Neon |

The weekly refresh runs through launchd at low priority. It replaces models that disappear from `agy models`. When a new Gemini family shows up, it scores it on a graded coding task and switches the bulk slot only if the new model is as accurate, faster and cheaper. It skips the week if your Gemini 5-hour quota is under 50%.

## Results

Each task ran once through `claude -p` with Opus 5.5 as the main model, once alone and once with spillover (tier forced to 3). A hidden grader scored every run.

| Task | Claude alone | Claude + spillover | Gemini quota used |
|---|---|---|---|
| Interpreter with tests (large) | $0.47, 14.6k output tokens, 107s | $0.34, 3.5k output tokens, 400s | 2.9% of 5h |
| `parse_duration` with tests | $0.13, 16s | $0.15, 119s | 1.4% |
| Questions on a 6,000-line log | $0.15, 10s | $0.13, 73s | 0.8% |
| Rename across 15 files | $0.09, 5s | $0.11, 31s | 0.2% |

All eight runs passed every hidden check (26 of 26 on the interpreter). On the large task Claude spent 29% less and wrote 76% fewer tokens. It finished 4x later, but Claude can keep working while agy runs. On small tasks the handoff costs about as much as it saves, so the low tiers only hand off large work. Dollar figures are the API-equivalent cost that `claude -p` reports. Subscription limits also scale with tokens used.

## How it reads usage

- Claude: `GET api.anthropic.com/api/oauth/usage` with Claude Code's token from the macOS Keychain. ccstatusline and CodexBar read it the same way.
- agy: the same `retrieveUserQuotaSummary` call that `agy usage` makes, with agy's own token. When that token has expired, it runs `agy usage --json` once, which also refreshes it.
- Readings are cached for two to three minutes. A cached read takes 0.08s. A fresh read of both takes about 0.5s, against about 3s for `agy usage`. Nothing polls in the background.

## Caveats

- Both endpoints are undocumented and reuse the CLIs' own login tokens, which is a terms-of-service grey area. Set `SPILLOVER_OFFICIAL=1` to use only `agy usage`. Claude's usage is then unknown and spillover stays on the lowest tier.
- In headless mode agy runs shell commands without asking. Delegate inside a git repo so you can review and revert.
- Not affiliated with Anthropic or Google. MIT license.
