# TaskAudit v0.1

Automatic quality audit for Harbor / Terminal-Bench tasks: the checks a careful reviewer does by hand, made repeatable.

A broken training or eval task is worse than no task: a checker that accepts wrong answers teaches the model the shortcut, and a flaky task adds noise to every run. TaskAudit catches these before a task ships.

## What it checks
| Check | Why it matters |
|---|---|
| Oracle passes on **every one of N runs** | Catches flaky tasks (timing, nondeterminism, network) |
| A **no-op agent scores 0** | Catches tasks that pass without doing anything |
| **Mutants** (deliberately wrong solutions) all score 0 | Catches checkers that accept plausible-but-wrong answers |
| Structure: required files, timeouts, CPU/memory limits, verifier writes a reward | Catches tasks that break in someone else's harness |
| Instruction: length, stated output location, vague wording | Catches ambiguous tasks that fail correct solutions |

Output: a 0-100 score plus a Markdown/JSON report (`reports/`).

## Run it
```bash
uv run --python 3.13 python taskaudit/taskaudit.py <task_dir> --runs 5 --mutants <dir_of_wrong_solve_scripts> --out reports/<name>
```
Needs Docker (or OrbStack) and Harbor (`uvx --from harbor harbor`). Each mutant is a `solve.sh` that implements one realistic mistake.

## Free audit
If you build RL environments or eval tasks, I'll audit 10 of your tasks for free and send the report. Contact via github.com/paulraju12.
