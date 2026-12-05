"""DEMO ONLY: a deliberately weak verifier (a common real-world mistake).
It only checks that the script runs and prints the right header, so
plausible-but-wrong solutions pass. TaskAudit should flag this."""
import subprocess
from pathlib import Path

def test_report_runs_and_has_header(tmp_path):
    out = tmp_path / "out.csv"
    subprocess.run(["python3", "/app/report.py", "/app/logs", str(out)], check=True, timeout=120)
    assert out.read_text().startswith("hour_utc,requests,unique_ips,p95_ms,errors_5xx")
