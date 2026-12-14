"""Check a PERSONAL_LOCAL service receipt. Never execute commands or grant approval."""
import argparse
import json
import re
from pathlib import Path

import yaml


def require(condition, field):
    if not condition:
        raise ValueError(field)


def commit(value):
    return (isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value)
            and value != "0" * 40)


def validate(project, record):
    require(project["release_profile"] == "PERSONAL_LOCAL", "release_profile")
    require(project["deployment_kind"] == "SERVICE", "deployment_kind")
    require(record["project_id"] == project["id"] and project["id"], "project_id")
    target = record["head"]
    require(commit(target) and commit(record["previous_commit"]), "commit")
    for field in ("tested_commit", "remote_main", "build_commit", "live_commit"):
        require(record[field] == target, field)
    checks = ["unit", "contract", "integration", "secrets"]
    require(type(record["ui_changed"]) is bool, "ui_changed")
    if record["ui_changed"]:
        checks.append("browser")
    else:
        require(isinstance(record["diff_ref"], str) and record["diff_ref"].strip(), "diff_ref")
    checks.extend(["merge", "push", "rollback_ready", "deploy", "health", "live", "core"])
    runs = record["runs"]
    require(isinstance(runs, list) and len(runs) == len(checks), "runs")
    for name, run in zip(checks, runs):
        require(run["name"] == name, name)
        require(type(run["exit_code"]) is int and run["exit_code"] == 0, name)
        for field in ("command", "log_ref"):
            require(isinstance(run[field], str) and run[field].strip(), field)
    require(record["read_only"] is True, "read_only")
    require(record["health_path"] == "/health", "health_path")
    require(record.get("human_accepted") is None, "human acceptance is separate")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        manifest = args.project_root / "engineering-manifest.yaml"
        project = yaml.safe_load(manifest.read_text(encoding="utf-8"))["project"]
        validate(project, json.loads(args.receipt.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        print("BLOCK: invalid manifest or incomplete local service receipt")
        return 1
    print("VALID_CONTRACT: execution and human acceptance are not certified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
