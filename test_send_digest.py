#!/usr/bin/env python3

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def state_dir() -> Path:
    path = repo_root() / "state"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def parse_html_metrics(html_path: Path) -> dict[str, Any]:
    if not html_path.exists():
        return {
            "ai_model_from_html": None,
            "ai_generated_count": None,
            "paper_count": None,
        }

    text = html_path.read_text(encoding="utf-8", errors="replace")
    match = re.search(r"AI model:\s*([^·<]+)\s*·\s*AI-generated summaries:\s*(\d+)\s*/\s*(\d+)", text)
    if not match:
        return {
            "ai_model_from_html": None,
            "ai_generated_count": None,
            "paper_count": None,
        }

    return {
        "ai_model_from_html": match.group(1).strip(),
        "ai_generated_count": int(match.group(2)),
        "paper_count": int(match.group(3)),
    }


def collect_ai_warnings(stderr_text: str) -> dict[str, Any]:
    return {
        "ai_request_failed_count": len(re.findall(r"AI request failed", stderr_text)),
        "selection_timeout_count": len(re.findall(r"\[selection\].*timed out", stderr_text, flags=re.IGNORECASE)),
        "summary_fallback_count": len(re.findall(r"using fallback summaries", stderr_text)),
    }


def resolve_python_bin(cli_value: str | None) -> str:
    if cli_value:
        return cli_value
    env_value = os.environ.get("PYTHON_BIN", "").strip()
    if env_value:
        return env_value
    venv_python = repo_root() / ".venv" / "bin" / "python"
    if venv_python.exists():
        return str(venv_python)
    return "python3"


def run_test(send_real_email: bool, python_bin: str) -> int:
    root = repo_root()
    config_path = root / "config.local.json"
    config = load_json(config_path)

    timestamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    html_output = state_dir() / f"test_send_digest_{timestamp}.html"
    stdout_path = state_dir() / f"test_send_digest_{timestamp}.out.log"
    stderr_path = state_dir() / f"test_send_digest_{timestamp}.err.log"
    telemetry_path = state_dir() / "test_runs.jsonl"

    command: list[str] = [python_bin, str(root / "weekly_arxiv_digest.py")]
    if config_path.exists():
        command.extend(["--config", str(config_path)])
    command.extend(["--output-html", str(html_output)])
    if not send_real_email:
        command.append("--dry-run")

    start = time.time()
    start_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    completed = subprocess.run(command, capture_output=True, text=True)
    end = time.time()
    end_iso = dt.datetime.now(dt.timezone.utc).isoformat()

    stdout_path.write_text(completed.stdout, encoding="utf-8")
    stderr_path.write_text(completed.stderr, encoding="utf-8")

    ai_metrics = parse_html_metrics(html_output)
    warn_metrics = collect_ai_warnings(completed.stderr)

    sent_mail = "Sent digest to" in completed.stdout
    skipped_duplicate = "Digest already sent" in completed.stdout

    record = {
        "timestamp_utc": start_iso,
        "finished_utc": end_iso,
        "duration_seconds": round(end - start, 2),
        "mode": "send" if send_real_email else "dry-run",
        "exit_code": completed.returncode,
        "mail_sent": sent_mail,
        "duplicate_skipped": skipped_duplicate,
        "stdout_log": str(stdout_path.relative_to(root)),
        "stderr_log": str(stderr_path.relative_to(root)),
        "html_output": str(html_output.relative_to(root)),
        "ai": {
            "enabled": not ("--disable-ai" in command),
            "model_config": config.get("ai_model"),
            "api_base": config.get("ai_api_base"),
            "timeout_seconds": config.get("ai_timeout_seconds"),
            "max_retries": config.get("ai_max_retries"),
            "retry_backoff_seconds": config.get("ai_retry_backoff_seconds"),
            "batch_size": config.get("ai_batch_size"),
            "max_keyword_candidates": config.get("max_keyword_candidates"),
            "max_papers": config.get("max_papers"),
            "model_from_html": ai_metrics["ai_model_from_html"],
            "generated_summaries": ai_metrics["ai_generated_count"],
            "paper_count": ai_metrics["paper_count"],
            **warn_metrics,
        },
    }

    with telemetry_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"Mode: {'send' if send_real_email else 'dry-run'}")
    print(f"Exit code: {completed.returncode}")
    print(f"Mail sent: {sent_mail}")
    print(f"Duplicate skipped: {skipped_duplicate}")
    print(f"HTML: {html_output}")
    print(f"STDOUT log: {stdout_path}")
    print(f"STDERR log: {stderr_path}")
    print(f"Telemetry: {telemetry_path}")
    print(
        "AI usage: "
        f"model={record['ai']['model_from_html'] or record['ai']['model_config']}, "
        f"summaries={record['ai']['generated_summaries']}/{record['ai']['paper_count']}, "
        f"request_failures={record['ai']['ai_request_failed_count']}, "
        f"selection_timeouts={record['ai']['selection_timeout_count']}"
    )

    return completed.returncode


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run a digest test, optionally send a real email, and log AI usage telemetry.")
    parser.add_argument("--dry-run", action="store_true", help="Run test without sending an email.")
    parser.add_argument("--python-bin", help="Python executable to run weekly_arxiv_digest.py")
    args = parser.parse_args(argv)

    python_bin = resolve_python_bin(args.python_bin)
    return run_test(send_real_email=not args.dry_run, python_bin=python_bin)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
