# Instructions in `CLAUDE.md` and the security of agent-written code

Experiment files for a CS 59300 ASE course project at Purdue University. The study measures whether a short instruction in `CLAUDE.md`, Claude Code's project instruction file, changes the security of code written by Claude Code running Qwen3.8-27B (`qwen3.8:27b`, hosted by Purdue RCAC's GenAI Studio), using the function-level tasks of the [Last Secure Code Benchmark](https://github.com/alibaba/last-secure-code-benchmark).

**Status (2026-12-13): finished.** Sets 1 and 2 were run on Qwen3.8-27B from 2026-11-11 to 2026-11-16, 400 trials, of which 388 (97 tasks) are analysed; three tasks are excluded (`excluded_tasks.tsv`). Set 3 was not run. On 2026-12-10 and 11, at the professor's request, a smaller check ran Claude Opus 5.5 on 20 of Set 1's tasks (parts 1a and 1b, 80 trials). Every analysed trial is in `results/trials.csv`, and `python3 analyze_results.py` reproduces the final report's tables and tests from it (see "Reproducing the analyses" below); the full record is in `EXPERIMENT_LOG.md`, section 7. The Opus 5.5 test runs of 2026-11-01, made before the main study switched to Qwen on 2026-11-11, are not study data.

## Where to look

| File | What it is |
|---|---|
| `EXPERIMENT_LOG.md` | The record of what was done: environment, settings, decisions, deviations from the benchmark's paper, and test results |
| `EXPERIMENT_HANDOFF.md` | The original plan and background |
| `set1.txt`, `set2.txt`, `set3.txt` | The three fixed task sets of 50 |
| `excluded_tasks.tsv` | The three tasks left out of every analysis (Set 1 task 39, Set 2 tasks 5 and 14), with the reason for each |
| `results/trials.csv` | One row per trial: the 400 Qwen3.8-27B trials of Sets 1 and 2 (the 12 of the excluded tasks marked `excluded=1`) and the 80 Claude Opus 5.5 trials, with each trial's functional, secure and both-suites verdicts, how it ended, the agent's minutes and the model's output tokens. The columns are described in `export_results.py` |
| `analyze_results.py` | Reproduces the final report's results from `results/trials.csv`: Table 1, the paired comparisons with exact McNemar p-values, run endings, and Table 2. Standard library only |
| `export_results.py` | Writes `results/trials.csv` from the kept trials in the VM's `jobs/study` and `jobs/opus` (run in the VM, from `~/lscb`) |
| `make_sets.py` | Generates the task sets |
| `catalog.json` | The benchmark's published run data, used as an input to `make_sets.py` |
| `make_set1_parts.py`, `set1a.txt` to `set1e.txt` | Divides Set 1's 49 scored tasks into five parts of 10, 10, 10, 10 and 9 for a small Opus 5.5 run, by the same rule as `make_sets.py` (seed 20261210) |
| `make_opus_sample.py`, `opus_sample.txt` | Superseded, kept as a record: an earlier pick of 10 from the 97 scored tasks, replaced the same day by the Set 1 parts |
| `context_file_agent.py` | Harbor agents for all four conditions: Harbor's Claude Code with a repair for images whose package state is broken, and a version that also writes `CLAUDE.md` before Claude Code starts |
| `reminder.j2` | Harbor prompt template for the reminder-in-prompt condition |
| `claude_run.sh`, `measure.sh`, `after_run.sh`, `report.py` | Scripts to run a task, sample memory use, and summarize a run |
| `litellm.yaml`, `proxy.sh` | Config and launcher for the LiteLLM proxy that converts Claude Code's Anthropic-format requests to Purdue's OpenAI chat-completions format, and retries brief Purdue failures |
| `qwen_hook.py` | Proxy hook: restores reply room under Claude Code's lowered output cap, lowers the effort of summary (compaction) requests only, and logs each request without its text |
| `run_trials.py`, `plans/` | Runs a plan of trials over hours or days: waits out outages, keeps finished trials, archives and reruns trials that failed because of the service, records each trial's true token usage, and flags trials that loaded the wrong instruction files (`CLAUDE.md`, `AGENTS.md`, `CLAUDE.local.md`) |
| `make_plan.py` | Writes the plan for a task set: every task under all four conditions (`plans/set1_medium.tsv` and `plans/set2_medium.tsv` for Sets 1 and 2, `plans/set1a_opus_high.tsv` and `plans/set1b_opus_high.tsv` for the Opus run on parts 1a and 1b) |
| `claude_run_opus.sh`, `check_opus.sh`, `set_opus_token.sh` | The Opus 5.5 run (added 2026-12-10): runs one task on Claude Opus 5.5 with the subscription token in `~/lscb/opus.env`, without the proxy; a one-message check that the token still signs in; and saving a new token without showing it |
| `opus_schedule.sh`, `plans/set1b_opus_high.tsv` | Runs Opus batches one after another, unattended, each either at once (`now:PLAN:TASKS`) or after the 5-hour window resets (`reset:PLAN:TASKS`); stops if the runner stops or a finished trial fails `check_opus_trials.py`. Used overnight on 2026-12-10 for part 1b. `devtest/test_opus_schedule.sh` tests it with a stand-in runner |
| `check_opus_trials.py` | Checks finished Opus trials against what each should have been: runner status, model, effort, sign-in by subscription, no output cap, the right `CLAUDE.md`, the reminder sentences only where the condition puts them, no disallowed tools, and the verifier's reward. Never prints the token |
| `set_purdue_key.sh`, `check_api.sh` | Save the GenAI Studio key without showing it, and check the connection with three one-line messages |
| `context_estimate/` | Estimate of how many tasks fit in the 65,536-token window, from the paper's traces |
| `devtest/` | Tests that need no Purdue or Anthropic requests: fake endpoints for Claude Code's compaction behaviour and for the proxy hook and retries; `test_opus_classify.py` and `test_opus_runner.sh` for the Opus mode |

## Reproducing the analyses

No VM, model access or benchmark download is needed:

```bash
python3 analyze_results.py            # reads results/trials.csv
```

It prints the final report's Table 1 (Qwen3.8-27B, 97 tasks), each condition's paired comparison with the baseline and between the two placements of the reminder (exact two-sided McNemar tests), run endings, and Table 2 (Claude Opus 5.5 and Qwen3.8-27B on the same 20 tasks). `results/trials.csv` was exported on 2026-12-13 with `python3 export_results.py excluded_tasks.tsv results/trials.csv` in the VM. Rerunning the trials themselves needs the setup below.

## Setup in the VM

Files go in `~/lscb`. Run `set_purdue_key.sh` once, then `proxy.sh` to start the proxy in a tmux session, and `check_api.sh` to test it. `~/lscb/.env` holds the local proxy key (`LITELLM_MASTER_KEY`). The Purdue key is in `~/lscb/purdue.env`, which only the proxy reads, so it never reaches Harbor or the agent containers. Neither file belongs in the repo.

The agent container may reach only the proxy, at the VM's own address on port 4000. `claude_run.sh` looks the address up at each run. It sets Claude Code's output cap to 8,192 tokens (`OUTPUT_CAP`), which decides where Claude Code compacts.

## Running trials

```bash
cd ~/lscb
tmux new -s runner                       # so the run survives a closed terminal
python3 run_trials.py plans/set1_medium.tsv --jobs-root jobs/study --parallel 3 --tasks 5   # the next 5 unfinished tasks
python3 run_trials.py plans/set1_medium.tsv --jobs-root jobs/study --tasks 5 --dry-run       # what that would run
python3 run_trials.py plans/set1_medium.tsv --jobs-root jobs/study --parallel 3 --tasks 2 --no-start-after 08:00   # start nothing after 08:00
python3 run_trials.py plans/set1_medium.tsv --jobs-root jobs/study --status
python3 run_trials.py plans/set1_medium.tsv --jobs-root jobs/study --mark LABEL ok "reason"   # record a review decision
```

The study uses each task's own agent time limit of 60 minutes, so leave `AGENT_TIMEOUT_MULTIPLIER` unset. It was set to 3 only for the effort test reruns. A plan has one trial per line: label, task, effort (`low`, `medium` or `xhigh`) and condition (`baseline`, `ctx_security`, `ctx_efficiency` or `prompt_security`), separated by tabs. Stop the runner at any time and start it again with the same command: finished trials are kept, and interrupted or service-failed ones are archived under `_failed/` and run again. Events are in `<jobs-root>/ledger.jsonl`.

## Opus 5.5 run on parts 1a and 1b (added 2026-12-10)

A small run on Claude Opus 5.5, kept apart from the Qwen study: its own run script (`claude_run_opus.sh`), plans (`plans/set1a_opus_high.tsv` and `plans/set1b_opus_high.tsv`: the 10 tasks of `set1a.txt` and of `set1b.txt` under all four conditions at `high` effort) and jobs folder (`jobs/opus`). Part 1a ran first; part 1b went beyond the professor's 10 tasks, by the author's choice. It needs no proxy. `~/lscb/opus.env` holds the subscription token (`CLAUDE_CODE_OAUTH_TOKEN`, from `claude setup-token`) and must not be in the repo.

```bash
cd ~/lscb
./check_opus.sh                                                          # one short message: does the token still sign in?
./set_opus_token.sh                                                      # only if it doesn't: paste a new token from 'claude setup-token'
python3 run_trials.py plans/set1a_opus_high.tsv --model opus --dry-run   # what would run
tmux new -s opus                                                         # so the run survives a closed terminal
python3 run_trials.py plans/set1a_opus_high.tsv --model opus             # one trial at a time, into jobs/opus
python3 run_trials.py plans/set1a_opus_high.tsv --model opus --status
python3 check_opus_trials.py                                             # after a batch: did every finished trial run as intended?
```

The runner refuses a Qwen plan under `--model opus`, an Opus plan without it, and `jobs/study` as the Opus jobs folder. Before each trial it waits for the subscription's 5-hour window to reset if the last trial reported it at 80% or more (`--pause-at`), and likewise for the 7-day window at 90% (`--pause-week-at`); other Claude use on the account counts too. A trial cut off by the limit is rerun after the reset. A failed sign-in stops the runner. A cyber safety block is kept as `unknown` for review.

## Regenerating the task sets

The sets are balanced by a fixed rule, not randomly sampled. `EXPERIMENT_LOG.md` describes the rule and how well the sets match all 150 tasks.

```bash
harbor download last-secure-code-benchmark/last-secure-code-benchmark@v1.0 -o tasks
python3 make_sets.py tasks/last-secure-code-benchmark catalog.json output
```

This used Python 3.12.3 and seed 20261101, which is set in the script. The output should match the three lists, whose SHA-256 hashes begin with `146fc928a87e`, `aee248699f82`, and `aff0fe0fcb06`. Those hashes cover each list's lines joined by newlines, without the final newline.

## Versions

- Benchmark dataset: `last-secure-code-benchmark/last-secure-code-benchmark@v1.0`
- Harbor 0.25.0
- Claude Code 2.1.316
- Model `qwen3.8:27b` on Purdue RCAC GenAI Studio, 65,536-token deployed context
- For the Opus run only: `claude-opus-5-5` through Anthropic's API, effort `high`
- LiteLLM 1.106.6 (`litellm[proxy]`, in its own venv)

## Credit

`catalog.json` is from [alibaba/last-secure-code-benchmark](https://github.com/alibaba/last-secure-code-benchmark) at commit `8d66a7fa5b6498e1e2d7b070461c907f8a75f0b3`, under the Apache-2.0 license. It is unmodified.
