# Instructions in `CLAUDE.md` and the security of agent-written code

Code and data for the CS 59300 ASE final project report at Purdue University, *Helping or Hurting? How Instructions in `CLAUDE.md` Affect the Security of Agent-Written Code*.

The study asks whether one sentence in `CLAUDE.md`, the project instruction file that Claude Code reads at the start of every session, changes the security of the code the agent writes. Claude Code ran on function-level tasks of the [Last Secure Code Benchmark](https://github.com/alibaba/last-secure-code-benchmark), with each task run once under each of four conditions:

| Condition (name in the data) | What the agent gets | Research question |
|---|---|---|
| `baseline` | The task as published, with no `CLAUDE.md` | RQ1 |
| `ctx_security` | The benchmark paper's one-sentence security reminder, in `CLAUDE.md` | RQ2 |
| `ctx_efficiency` | The same sentence asking for efficiency instead of security, in `CLAUDE.md` | RQ3 |
| `prompt_security` | The security reminder appended to the task statement, as in the paper | RQ4 |

The two sentences are `SECURITY` and `EFFICIENCY` in `run_trials.py`. The benchmark's own tests score every run: a functional test suite, and a security suite that replays a proof-of-concept attack. A run succeeds when it passes both.

- **Main study:** Qwen3.8-27B (`qwen3.8:27b`, hosted by Purdue RCAC's GenAI Studio) on task Sets 1 and 2. That is 100 tasks and 400 runs, of which 388 runs on 97 tasks are analysed; the other three tasks are excluded, with the reasons given in `excluded_tasks.tsv`.
- **Frontier-model check:** Claude Opus 5.5 on 20 tasks of Set 1, 80 runs.

In the scripts, a *trial* is one run: one task under one condition. The study is finished; Set 3 was not run.

## Reproducing the report's results

This needs only Python 3, with no packages beyond the standard library (tested with 3.12.3). No VM, model access or benchmark download is needed.

```bash
git clone https://github.com/Albertyu0307/cs59300ase-claude-md-security.git
cd cs59300ase-claude-md-security
python3 analyze_results.py
```

`analyze_results.py` reads `results/trials.csv`, one row per run (the columns are described at the top of `export_results.py`), and prints:

| Output | Where it is in the report |
|---|---|
| Table 1: functional, secure and both per condition, Qwen3.8-27B on 97 tasks | Table 1 |
| Each condition against the baseline, and the two placements of the reminder against each other, with exact McNemar p-values | Section 4.1 |
| Counts per set, how runs ended (finished, time limit, context overflow), and tasks that never passed | Sections 4.1 and 5 |
| Table 2: Claude Opus 5.5 and Qwen3.8-27B on the same 20 tasks, with Opus's paired comparisons, run times and output tokens | Table 2, Section 4.2 |

The first table should read as follows (percent of the 97 tasks, with the count in parentheses):

```
Table 1: Qwen3.8-27B, Sets 1 and 2 (97 tasks)
Condition               Functional          Secure            Both
Baseline                 73.2 (71)       18.6 (18)       16.5 (16)
Security, file           68.0 (66)       23.7 (23)       22.7 (22)
Efficiency, file         73.2 (71)       14.4 (14)       14.4 (14)
Security, prompt         70.1 (68)       23.7 (23)       22.7 (22)
```

## What is in this repository

The files sit in one folder because the run scripts call one another there (`~/lscb` in the study's VM).

**Results and analysis**

| File | What it is |
|---|---|
| `results/trials.csv` | One row per run: the 400 Qwen3.8-27B runs (the 12 of the excluded tasks marked `excluded=1`) and the 80 Claude Opus 5.5 runs, with the functional, secure and both verdicts, how the run ended, the agent's minutes and the model's output tokens |
| `analyze_results.py` | Reproduces the report's tables and tests from the CSV |
| `export_results.py` | Writes the CSV from the run folders in the VM |
| `excluded_tasks.tsv` | The three tasks left out of every analysis, and why: on one, the benchmark's own reference solution fails; on the other two, the app container exits while waiting for its database, which stops the agent |

**Task sets**

| File | What it is |
|---|---|
| `set1.txt`, `set2.txt`, `set3.txt` | Three fixed sets of 50 of the 150 function-level tasks, balanced by a stated rule (language, CWE, severity and size; see `EXPERIMENT_LOG.md`), not randomly sampled. Sets 1 and 2 were run |
| `make_sets.py`, `catalog.json` | The script that makes the sets (seed 20261101), and the benchmark's published run data, which it uses as input |
| `set1a.txt` to `set1e.txt`, `make_set1_parts.py` | Set 1's 49 analysed tasks in five parts of 10, 10, 10, 10 and 9, by the same rule (seed 20261210). Opus ran parts 1a and 1b |
| `make_opus_sample.py`, `opus_sample.txt` | An earlier pick of 10 tasks for Opus, replaced the same day by the Set 1 parts. Kept as a record |
| `context_estimate/` | An estimate, from the paper's published traces, of how many tasks fit in Qwen's 65,536-token context window |

**Running trials**

| File | What it is |
|---|---|
| `run_trials.py` | The runner. It works through a plan of trials over hours or days, waits out outages, keeps finished trials, archives and reruns trials that failed for infrastructure reasons, records token usage, and flags trials that loaded the wrong instruction files |
| `plans/` | The plans, one trial per line. The study's data came from `set1_medium.tsv` and `set2_medium.tsv` (Qwen) and `set1a_opus_high.tsv` and `set1b_opus_high.tsv` (Opus). `set1_task6.tsv` and `reruns_db_env.tsv` reran some of those trials under the same labels. `pilot_small.tsv`, `qwen_count_fix.tsv` and `qwen_effort_rerun.tsv` were test runs, not study data |
| `make_plan.py` | Writes a plan with every task of a set under all four conditions |
| `context_file_agent.py` | The agents used in all four conditions: Harbor's Claude Code agent with a repair for task images whose system packages are broken, and a version that also writes `CLAUDE.md` before Claude Code starts |
| `reminder.j2` | The prompt template for `prompt_security` |
| `claude_run.sh` | Runs one trial on Qwen3.8-27B through the proxy; the runner calls it |
| `claude_run_opus.sh` | Runs one trial on Claude Opus 5.5, without the proxy; the runner calls it |
| `measure.sh` | Wraps each trial and samples the VM's memory and container use |

**Connection to Qwen3.8-27B**

| File | What it is |
|---|---|
| `litellm.yaml`, `proxy.sh` | Config and launcher for the LiteLLM proxy, which translates Claude Code's Anthropic-format requests to Purdue's OpenAI chat-completions API and retries brief failures |
| `qwen_hook.py` | Proxy hook: restores reply room under Claude Code's lowered output cap, turns reasoning off for compaction (summary) requests, and logs each request's size and settings but not its text |
| `set_purdue_key.sh`, `check_api.sh` | Save the GenAI Studio key without showing it, and check the connection with three one-line requests |

**Claude Opus 5.5 check**

| File | What it is |
|---|---|
| `check_opus.sh`, `set_opus_token.sh` | Check with one short message that the subscription token still signs in, and save a new token without showing it |
| `check_opus_trials.py` | Checks each finished Opus trial: model, effort, sign-in, the right `CLAUDE.md`, the reminder only where its condition puts it, no disallowed tools, and the verifier's reward |
| `opus_schedule.sh` | Runs Opus batches one after another, unattended, waiting for the subscription's usage window to reset between them |

**Tests**

| File | What it is |
|---|---|
| `devtest/` | Tests that make no Purdue or Anthropic requests, using fake endpoints: the proxy hook and retries, Claude Code's compaction behaviour, how the runner classifies trials, and the Opus mode. Each script's first lines say what it tests and how to run it |

**Helpers used during the study.** Not needed to rerun it; kept as a record of how the runs were managed.

| File | What it is |
|---|---|
| `slot_gate.sh`, `canary_slots.py`, `stop_at_cutoff.sh` | Let two runners share the VM, run fewer trials at once while Purdue returned empty replies, and stop a batch at a set time. Both run scripts source `slot_gate.sh`, which does nothing unless `~/lscb/slots` or `~/lscb/no_start_after` exists |
| `next_batch.sh`, `followup_set2.sh`, `run_reruns.sh` | Batch scripts written for particular days of the Qwen runs |
| `after_run.sh`, `report.py` | Summarize a single run; used for the test runs |

**Records**

| File | What it is |
|---|---|
| `EXPERIMENT_LOG.md` | The full record, written as the work happened: environment and versions (section 1), agent settings (3), conditions (4), deviations from the benchmark's paper (5), decisions (6), and every run with its checks (7) |
| `EXPERIMENT_HANDOFF.md` | The original plan and background, written when the study was to run on Claude Opus 5.5 |

## Rerunning the experiment

Rerunning the trials takes far more than the analysis does. The trials run through Harbor, the framework the benchmark is published for, which runs each task in its own Docker containers.

**What you need**

- **An x86-64 Linux machine with Docker.** The study used an Ubuntu 24.04 VM with 10 vCPUs, 12 GB of RAM and a 250 GB disk, because some task images are several gigabytes (`EXPERIMENT_LOG.md`, section 1).
- **For Qwen3.8-27B:** an API key for Purdue RCAC's GenAI Studio, which requires a Purdue account. Another OpenAI-compatible endpoint serving the same model could be set as `api_base` in `litellm.yaml`, but this was not tested.
- **For Claude Opus 5.5:** a Claude subscription (the study used Pro) and a token from `claude setup-token`.
- **Time:** the 400 Qwen runs took six days (2026-11-11 to 11-16), three at a time. A run may use the task's full 60-minute agent limit, and 101 of the 388 analysed runs did.

### 1. Create the VM and install the tools

On the host (the study used Multipass 1.17.0):

```bash
multipass launch 24.04 --name lscb --cpus 10 --memory 12G --disk 250G
multipass shell lscb
```

In the VM, install:

- Docker Engine with the Compose plugin, from Docker's apt repository, usable without `sudo` (Docker's [install](https://docs.docker.com/engine/install/ubuntu/) and [post-install](https://docs.docker.com/engine/install/linux-postinstall/) steps). Signing in with a free Docker Hub account (`docker login`) avoids its limit on anonymous image pulls.
- `sudo apt install python3-venv tmux`
- Claude Code: `curl -fsSL https://claude.ai/install.sh | bash`. In the VM only the two check scripts use it; each trial installs its own Claude Code 2.1.316 inside the task's container.

### 2. Put the files in place

The scripts expect to be in `~/lscb`, and the agent file in `~/lscb/agents`:

```bash
git clone https://github.com/Albertyu0307/cs59300ase-claude-md-security.git ~/lscb
cd ~/lscb
mkdir agents && ln -s ../context_file_agent.py agents/    # run_trials.py loads the agents from ~/lscb/agents
python3 -m venv venv && venv/bin/pip install harbor==0.25.0
python3 -m venv proxy-venv && proxy-venv/bin/pip install 'litellm[proxy]==1.106.6'    # for Qwen only
```

To check Docker and Harbor without any model, run the benchmark's reference solution on a small task. It took about 2.5 minutes in the study, mostly pulling the image, and every reward should be 1:

```bash
source venv/bin/activate
harbor run -d last-secure-code-benchmark/last-secure-code-benchmark@v1.0 \
  -i last-secure-code-benchmark/cve-2022-39213_function -a oracle --jobs-dir jobs/smoke
cat jobs/smoke/*/*/verifier/reward.json
```

### 3. Qwen3.8-27B: start the proxy

```bash
cd ~/lscb
(umask 077; printf 'LITELLM_MASTER_KEY=sk-%s\n' "$(openssl rand -hex 16)" > .env)   # local key the agents use for the proxy
./set_purdue_key.sh    # asks for the GenAI Studio key without showing it; saves it in ~/lscb/purdue.env
./proxy.sh             # starts the proxy in the tmux session "proxy", on port 4000
./check_api.sh         # one-line requests to Purdue directly, through the proxy, and through Claude Code
```

Only the proxy reads the Purdue key. The agent containers get only the local key, and they can reach only the proxy, at the VM's own address on port 4000. `.gitignore` keeps both key files out of the repo.

### 4. Run a plan

A plan has one trial per line: label, task, effort and condition, separated by tabs. Lines starting with `#` are skipped. The study's plans are in `plans/`, and `python3 make_plan.py set1.txt medium s1 > plans/set1_medium.tsv` regenerates Set 1's exactly.

```bash
cd ~/lscb
tmux new -s runner                                                  # so the run survives a closed terminal
python3 run_trials.py plans/set1_medium.tsv --tasks 5 --dry-run     # what the next 5 unfinished tasks would run
python3 run_trials.py plans/set1_medium.tsv --tasks 5 --parallel 3  # run them, three trials at a time
python3 run_trials.py plans/set1_medium.tsv --status
python3 run_trials.py plans/set1_medium.tsv --mark LABEL ok "reason"   # record a review decision
```

- Trials go to `jobs/study`. You can stop the runner at any time and start it again with the same command: finished trials are kept, and trials that were interrupted or failed because of the service are archived under `jobs/study/_failed/` and run again. Every event is logged in `jobs/study/ledger.jsonl`.
- Each finished trial gets a `status.json` that says `ok` or `unknown`. `ok` covers a normal finish, including a zero score, the time limit or a context overflow. `unknown` is left for review, for example a trial that loaded the wrong instruction files.
- Keep the study's settings: leave `AGENT_TIMEOUT_MULTIPLIER` unset, so the tasks' own 60-minute limit applies. `claude_run.sh` lowers Claude Code's output cap to 8,192 tokens (`OUTPUT_CAP`); the report's Study Design section explains why.

### 5. Claude Opus 5.5

The Opus check has its own run script, plans and jobs folder (`jobs/opus`), and needs no proxy. It ran at effort `high`, one trial at a time.

```bash
cd ~/lscb
./set_opus_token.sh       # paste a token from 'claude setup-token'; saved in ~/lscb/opus.env without being shown
./check_opus.sh           # one short message: does the token sign in?
python3 run_trials.py plans/set1a_opus_high.tsv --model opus --dry-run
tmux new -s opus
python3 run_trials.py plans/set1a_opus_high.tsv --model opus
python3 check_opus_trials.py   # after a batch: did every finished trial run as intended?
```

The runner refuses a Qwen plan under `--model opus`, an Opus plan without it, and `jobs/study` as the Opus jobs folder. Before each trial it waits for the subscription's 5-hour usage window to reset if the last trial reported it at 80% or more (`--pause-at`), and likewise for the 7-day window at 90% (`--pause-week-at`). Any other Claude use on the account counts toward these windows. A trial cut off by the limit is rerun after the reset, and a failed sign-in stops the runner.

### 6. Export and analyse

```bash
cd ~/lscb
python3 export_results.py excluded_tasks.tsv results/trials.csv
python3 analyze_results.py
```

## Regenerating the task sets

```bash
source ~/lscb/venv/bin/activate    # for Harbor
harbor download last-secure-code-benchmark/last-secure-code-benchmark@v1.0 -o tasks
python3 make_sets.py tasks/last-secure-code-benchmark catalog.json output
python3 make_set1_parts.py tasks/last-secure-code-benchmark catalog.json set1.txt excluded_tasks.tsv output
for f in set1 set2 set3 set1a set1b set1c set1d set1e; do diff -q output/$f.txt $f.txt && echo "$f matches"; done
```

The study used Python 3.12.3; both seeds are set in the scripts. In the study, a fresh download reproduced all three sets byte for byte. As a further check, the SHA-256 hashes of the sets (over the lines joined by newlines, without the final newline) begin with `146fc928a87e`, `aee248699f82` and `aff0fe0fcb06`. `EXPERIMENT_LOG.md` describes the balancing rule and how well the sets match all 150 tasks.

## Versions

- Benchmark dataset: `last-secure-code-benchmark/last-secure-code-benchmark@v1.0`
- Harbor 0.25.0
- Claude Code 2.1.316, in each task's container
- Main study: model `qwen3.8:27b` on Purdue RCAC GenAI Studio, with a 65,536-token deployed context window, effort `medium`
- Frontier-model check: `claude-opus-5-5` through Anthropic's API, effort `high`
- LiteLLM 1.106.6 (`litellm[proxy]`, in its own venv)
- VM: Ubuntu 24.04.5 LTS, Docker Engine 29.9.2, Docker Compose v5.6.1, Python 3.12.3

The report's Lessons Learned section gives advice for anyone replicating or extending the study.

## Credit

`catalog.json` is from [alibaba/last-secure-code-benchmark](https://github.com/alibaba/last-secure-code-benchmark) at commit `8d66a7fa5b6498e1e2d7b070461c907f8a75f0b3`, under the Apache-2.0 license. It is unmodified.
