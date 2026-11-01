# Context-file instructions and the security of agent-written code

Experiment files for a CS 59300 ASE course project at Purdue University. The study measures whether a short instruction in a context file (`CLAUDE.md`) changes the security of code written by Claude Code, using the function-level tasks of the [Last Secure Code Benchmark](https://github.com/alibaba/last-secure-code-benchmark).

The study has not been run yet. Only pipeline test runs have been done, and they are not study data.

## Where to look

| File | What it is |
|---|---|
| `EXPERIMENT_LOG.md` | The record of what was done: environment, settings, decisions, deviations from the benchmark's paper, and test results |
| `EXPERIMENT_HANDOFF.md` | The original plan and background |
| `set1.txt`, `set2.txt`, `set3.txt` | The three fixed task sets of 50 |
| `make_sets.py` | Generates the task sets |
| `catalog.json` | The benchmark's published run data, used as an input to `make_sets.py` |
| `context_file_agent.py` | Harbor agent that writes `CLAUDE.md` before Claude Code starts |
| `reminder.j2` | Harbor prompt template for the reminder-in-prompt condition |
| `claude_run.sh`, `measure.sh`, `after_run.sh`, `report.py` | Scripts to run a task, sample memory use, and summarize a run |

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
- Model `claude-opus-5-5` at `xhigh` effort

## Credit

`catalog.json` is from [alibaba/last-secure-code-benchmark](https://github.com/alibaba/last-secure-code-benchmark) at commit `8d66a7fa5b6498e1e2d7b070461c907f8a75f0b3`, under the Apache-2.0 license. It is unmodified.
