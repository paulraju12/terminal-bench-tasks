"""TaskAudit: automatic quality audit for Harbor / Terminal-Bench tasks.

Checks a task the way a reviewer would, but repeatably:
  1. structure     - required files exist, task.toml has timeouts/resources, verifier writes a reward
  2. instruction   - length, a stated output location, vague wording
  3. oracle        - reference solution passes on every one of N runs (flakiness)
  4. no-op         - an agent that does nothing must score 0
  5. mutants       - deliberately wrong solutions must all score 0 (does the checker catch shortcuts?)

Usage:
  python taskaudit.py <task_dir> [--runs 5] [--mutants <dir of mutant solve.sh files>] [--out report]
Requires Docker (or OrbStack) and Harbor (uvx --from harbor harbor).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

HARBOR = ["uvx", "--from", "harbor", "harbor"]
VAGUE = ["appropriate", "as needed", "etc", "something like", "reasonable", "properly", "if possible", "and so on"]


def harbor_run(task: Path, agent: str, attempts: int, jobs_dir: Path) -> dict:
    name = f"{agent}-{int(time.time() * 1000)}"
    cmd = HARBOR + ["run", "-p", str(task), "--agent", agent, "-k", str(attempts), "-n", "3",
                    "-q", "-y", "-o", str(jobs_dir), "--job-name", name]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    elapsed = time.time() - t0
    res_file = jobs_dir / name / "result.json"
    if not res_file.exists():
        return {"ok": False, "error": (proc.stderr or proc.stdout)[-800:], "seconds": round(elapsed)}
    stats = json.loads(res_file.read_text())["stats"]
    rewards, errors = [], stats.get("n_errored_trials", 0)
    for ev in stats["evals"].values():
        for reward, trials in ev.get("reward_stats", {}).get("reward", {}).items():
            rewards += [float(reward)] * len(trials)
    return {"ok": True, "rewards": rewards, "errors": errors, "seconds": round(elapsed)}


def check_structure(task: Path) -> list[dict]:
    out = []
    def add(name, ok, detail=""):
        out.append({"check": name, "pass": bool(ok), "detail": detail})
    for f in ["instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh", "tests/test.sh"]:
        add(f"has {f}", (task / f).exists())
    if (task / "task.toml").exists():
        cfg = tomllib.loads((task / "task.toml").read_text())
        add("agent timeout set", "timeout_sec" in cfg.get("agent", {}), str(cfg.get("agent", {}).get("timeout_sec")))
        add("verifier timeout set", "timeout_sec" in cfg.get("verifier", {}), str(cfg.get("verifier", {}).get("timeout_sec")))
        env = cfg.get("environment", {})
        add("cpu/memory limits set", "cpus" in env and "memory_mb" in env, f"cpus={env.get('cpus')} memory_mb={env.get('memory_mb')}")
    if (task / "tests/test.sh").exists():
        t = (task / "tests/test.sh").read_text()
        add("verifier writes reward", "/logs/verifier/reward" in t)
    return out


def check_instruction(task: Path) -> list[dict]:
    p = task / "instruction.md"
    if not p.exists():
        return []
    text = p.read_text()
    words = len(text.split())
    vague = [w for w in VAGUE if re.search(rf"\b{re.escape(w)}\b", text, re.I)]
    paths = re.findall(r"/(?:app|tmp|home|root|data|workspace)[\w/.\-]*", text)
    return [
        {"check": "instruction length", "pass": 20 <= words <= 1500, "detail": f"{words} words"},
        {"check": "states where output goes", "pass": bool(paths), "detail": ", ".join(sorted(set(paths))[:5]) or "no absolute path found"},
        {"check": "no vague wording", "pass": not vague, "detail": ", ".join(vague) or "none"},
    ]


def run_mutants(task: Path, mutants_dir: Path, jobs_dir: Path) -> list[dict]:
    results = []
    for m in sorted(mutants_dir.glob("*.sh")):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / task.name
            shutil.copytree(task, copy, ignore=shutil.ignore_patterns("jobs"))
            shutil.copy(m, copy / "solution" / "solve.sh")
            r = harbor_run(copy, "oracle", 1, jobs_dir)
        caught = r.get("ok") and r["rewards"] and max(r["rewards"]) == 0.0
        results.append({"mutant": m.stem, "caught": bool(caught), "rewards": r.get("rewards"), "error": r.get("error")})
    return results


def score(report: dict) -> int:
    pts, total = 0, 0
    for c in report["structure"] + report["instruction"]:
        total += 1; pts += c["pass"]
    total += 3
    pts += 3 * (report["oracle"].get("pass_rate", 0))
    total += 2
    pts += 2 * (report["noop"].get("pass", False))
    if report["mutants"]:
        total += 3
        pts += 3 * sum(m["caught"] for m in report["mutants"]) / len(report["mutants"])
    result = round(100 * pts / total)
    # Critical failures cap the score: a flaky oracle, a no-op that passes, or a
    # checker that accepts wrong solutions makes the task unsafe to train on.
    if report["mutants"] and not all(m["caught"] for m in report["mutants"]):
        result = min(result, 40)
    if report["oracle"].get("pass_rate", 0) < 1 or not report["noop"].get("pass", False):
        result = min(result, 40)
    return result


def to_markdown(r: dict) -> str:
    L = [f"# TaskAudit report: `{r['task']}`", "", f"**Score: {r['score']}/100**", ""]
    o, n = r["oracle"], r["noop"]
    L += ["| Check | Result | Detail |", "|---|---|---|"]
    L.append(f"| Oracle passes every run (flakiness) | {'PASS' if o.get('pass_rate') == 1 else 'FAIL'} | {o.get('passed')}/{o.get('runs')} runs reward 1.0 |")
    L.append(f"| No-op agent scores 0 | {'PASS' if n.get('pass') else 'FAIL'} | rewards {n.get('rewards')} |")
    if r["mutants"]:
        caught = sum(m["caught"] for m in r["mutants"])
        L.append(f"| Wrong solutions rejected | {'PASS' if caught == len(r['mutants']) else 'FAIL'} | {caught}/{len(r['mutants'])} caught |")
    for c in r["structure"] + r["instruction"]:
        L.append(f"| {c['check']} | {'PASS' if c['pass'] else 'WARN'} | {c['detail']} |")
    if r["mutants"]:
        L += ["", "## Mutants (deliberately wrong solutions)", "", "| Mutant | Caught by checker |", "|---|---|"]
        L += [f"| {m['mutant']} | {'yes' if m['caught'] else '**NO - checker accepted a wrong solution**'} |" for m in r["mutants"]]
    L += ["", f"_Runtime: oracle {o.get('seconds')}s, no-op {n.get('seconds')}s. Generated by TaskAudit v0.1._"]
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--mutants")
    ap.add_argument("--out", default="report")
    a = ap.parse_args()
    task = Path(a.task).resolve()
    jobs = Path(tempfile.mkdtemp(prefix="taskaudit-jobs-"))

    rep = {"task": task.name, "structure": check_structure(task), "instruction": check_instruction(task)}
    o = harbor_run(task, "oracle", a.runs, jobs)
    passed = sum(1 for x in o.get("rewards", []) if x == 1.0)
    rep["oracle"] = {**o, "runs": a.runs, "passed": passed, "pass_rate": passed / a.runs if a.runs else 0}
    n = harbor_run(task, "nop", 1, jobs)
    rep["noop"] = {**n, "pass": bool(n.get("ok") and n["rewards"] and max(n["rewards"]) == 0.0)}
    rep["mutants"] = run_mutants(task, Path(a.mutants), jobs) if a.mutants else []
    rep["score"] = score(rep)

    out = Path(a.out)
    out.with_suffix(".json").write_text(json.dumps(rep, indent=2))
    out.with_suffix(".md").write_text(to_markdown(rep))
    print(to_markdown(rep))


if __name__ == "__main__":
    main()
