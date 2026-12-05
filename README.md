# Terminal-Bench tasks (Harbor format)

Original tasks for evaluating AI coding agents, written in the [Harbor](https://harborframework.com) task format used by Terminal-Bench 2.

## `hourly-latency-report` (medium, data-processing)

The agent must write `/app/report.py`, which turns rotated nginx-style access logs into an hourly UTC latency report (requests, unique clients, nearest-rank p95 in ms, 5xx count).

It looks routine. The traps are where agents take plausible shortcuts:

| Trap | Plausible-but-wrong shortcut |
|---|---|
| Rotations are partly gzipped (`access.log.2.gz`) | Reading only plain-text files |
| Decoy files (`access.log.bak`, `error.log`, `access.log.4.gz.tmp`) | Globbing `access.log*` |
| Mixed UTC offsets incl. `+0530`, `-0930`, `+0545` | Bucketing by local time, or applying the offset with the wrong sign |
| One rotation uses CRLF line endings | Leaving `\r` on the line so a whole file silently fails to parse |
| `rt=-` (not recorded) | Counting it as 0 ms in the percentile |
| Nearest-rank p95 | Floor instead of ceil, off-by-one index |
| Impossible timestamps (`30/Feb`, hour `24`) that still match a regex | Regex-only validation |
| An hour where no request has a response time | Crashing, or printing `0` instead of an empty field |

### Verifier design

- The agent's script runs on the visible logs **and** on 4 hidden log directories generated at verify time with different seeds, so hard-coded output can't pass.
- Output is compared byte for byte with an independent reference implementation; on failure the first differing line is reported.
- All values are integers (response times have exactly 3 decimals, converted with integer arithmetic), so there are no float-rounding false negatives.
- A checksum test confirms the agent did not modify `/app/logs`.

### Verifier quality check

`run_local.sh` runs the oracle (must pass) and 10 mutated solutions, one per shortcut above (each must fail):

```
PASS  oracle solution
CAUGHT ignores .gz rotations
CAUGHT reads decoy files too
CAUGHT buckets by local time
CAUGHT subtracts offset with wrong sign
CAUGHT counts rt=- as 0 ms in p95
CAUGHT p95 by floor instead of ceil
CAUGHT keeps CR on CRLF lines
CAUGHT accepts impossible dates
CAUGHT counts 4xx as errors
CAUGHT unique_ips counts requests
```

### Harbor results (Docker, local)

| Run | Result |
|---|---|
| `harbor run --agent oracle -k 5` | 5/5 trials, reward 1.0, 0 exceptions |
| `harbor run --agent nop` | reward 0.0 (an agent that does nothing fails) |


## TaskAudit: automatic task quality audit

`taskaudit/` is a small tool that audits any Harbor task the way a careful reviewer would: oracle on every one of N runs (flakiness), a no-op agent (must score 0), **mutants** (deliberately wrong solutions that must all score 0), plus structure and instruction checks. See [taskaudit/README.md](taskaudit/README.md).

| Task | Oracle | No-op | Wrong solutions caught | Score | Report |
|---|---|---|---|---|---|
| hourly-latency-report | 5/5 | 0.0 | 4/4 | 100 | [report](reports/hourly-latency-report.md) |
| demo-weak-checker (checker only verifies the header) | 3/3 | 0.0 | **0/4** | 40 (capped: critical) | [report](reports/demo-weak-checker.md) |

The demo shows why the mutant step matters: a weak checker still passes the oracle and still fails a no-op agent, so it looks fine to standard checks, yet it accepts every wrong solution.

### Layout

```
hourly-latency-report/
├── instruction.md
├── task.toml
├── environment/Dockerfile, logs/
├── solution/solve.sh
├── tests/test.sh, test_outputs.py, reference.py, gen_logs.py
└── run_local.sh
```

Run with Harbor: `harbor run -p hourly-latency-report --agent oracle`
