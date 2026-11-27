"""Run the CLI through its real module entry point."""

import json
import os
import subprocess
import sys
from pathlib import Path


def cli(*args, **kwargs):
    return subprocess.run(
        [sys.executable, "-m", "csv_analysis_agent.cli", *map(str, args)],
        capture_output=True,
        text=True,
        timeout=30,
        **kwargs,
    )


def test_demo_writes_all_artifacts_without_server(tmp_path):
    env = {
        **os.environ,
        "MPLCONFIGDIR": str(tmp_path / "matplotlib_cache"),
        "XDG_CACHE_HOME": str(tmp_path / "xdg_cache"),
    }
    artifacts = tmp_path / "artifacts"
    result = cli("demo", "--output-dir", artifacts, env=env)
    assert result.returncode == 0, result.stderr
    assert "Offline rules" in result.stdout
    assert not result.stderr
    assert {entry.name for entry in artifacts.iterdir()} == {
        "analysis.json",
        "analysis.csv",
        "analysis.md",
        "analysis.png",
    }
    assert (artifacts / "analysis.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    report = json.loads((artifacts / "analysis.json").read_text())
    assert [(item["region"], item["total_amount"]) for item in report["tables"][-1]["rows"]] == [
        ("AZ", "100.00"),
        ("DE", "70.00"),
    ]


def test_cli_profiles_and_answers_local_new_input(tmp_path):
    csv = tmp_path / "new.csv"
    csv.write_text("row,name\n1,Ann\n2,Ben\n3,Cam\n")
    result = cli("profile", csv)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["row_count"] == 3
    result = cli("ask", csv, "--mode", "demo", "--question", "How many rows?", "--format", "json")
    assert result.returncode == 0 and not result.stderr
    answer = json.loads(result.stdout)
    assert answer["tables"][0]["rows"] == [{"rows": 3}]
    result = cli("ask", csv, "--mode", "demo", "--question", "Predict revenue", "--format", "json")
    assert result.returncode == 3 and json.loads(result.stdout)["status"] == "unsupported"
    result = cli("ask", csv, "--mode", "openai_compatible", "--question", "Count rows", env={})
    assert result.returncode == 4 and "provider_unavailable" in result.stderr
    assert not result.stdout


def test_eval_command_exit_on_failed_oracle(tmp_path):
    cases = Path("evals/cases.json")
    suite = json.loads(cases.read_text())
    case = suite["deterministic"][0]
    assert case["id"] == "C01"
    case["expected"]["rows"] = -1
    bad = tmp_path / "bad_suite.json"
    bad.write_text(
        json.dumps({"schema_version": "1.0", "deterministic": [case], "held_out_planning": []})
    )
    receipt = tmp_path / "evaluation.json"
    result = cli("evaluate", "--suite", bad, "--output", receipt)
    assert result.returncode == 1
    report = json.loads(receipt.read_text())
    assert report["summary"]["deterministic"] == {"passed": 0, "total": 1}
