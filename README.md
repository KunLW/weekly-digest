# Weekly arXiv Digest

This workspace contains a local automation for generating and emailing a Monday-morning arXiv digest.

## Files

- `AGENT_RULE.md`: workflow specification and content rules.
- `weekly_arxiv_digest.py`: fetches arXiv papers, ranks them, summarizes them with an AI API when available, renders the HTML email, and sends it through SMTP.
- `run_weekly_arxiv_digest.sh`: convenience wrapper for local runs and ECS cron.
- `config.example.json`: sample local configuration.
- `install_ecs_cron.sh`: Linux/ECS cron installer for weekly delivery.

## Setup

1. Copy `config.example.json` to `config.local.json` and fill in your SMTP credentials and AI API key.
2. Test the generator locally with `./run_weekly_arxiv_digest.sh --dry-run --output-html output.html`.
3. Use `./run_weekly_arxiv_digest.sh --force-send` only when you intentionally want to resend a digest for an ISO week that already has a sent marker.

## ECS Deployment (Linux)

If you want this to run on ECS, use cron:

1. Upload project to ECS, then `cd` into the project directory.
2. Prepare `config.local.json` (or let installer create it from template).
3. Install weekly cron job:

`bash install_ecs_cron.sh --weekday 1 --hour 9 --minute 0`

Notes:
- This uses server local time.
- Cron job will call `run_weekly_arxiv_digest.sh` with project `.venv` Python.
- Logs are written to `logs/weekly-arxiv-digest.cron.log`.
- Verify with `crontab -l`.

Manual test on ECS:
`./run_weekly_arxiv_digest.sh --dry-run --output-html state/ecs-preview.html`

For an end-to-end test runner that can send a real email and record AI telemetry, use:
`python3 test_send_digest.py`

Use dry-run mode to test without sending:
`python3 test_send_digest.py --dry-run`

If you want to bypass all AI calls for troubleshooting, run:
`./run_weekly_arxiv_digest.sh --disable-ai`

If no papers are selected, dry-run mode still renders a preview, but real send mode skips SMTP delivery.

You can provide the AI key via environment variables as well. The runner checks `DASHSCOPE_API_KEY` first for DashScope-compatible models, then `CLAUDE_API_KEY`, and finally `OPENAI_API_KEY` for backward compatibility.
The default AI base URL is `https://dashscope.aliyuncs.com/compatible-mode/v1`, and you can override it with `ai_api_base` in `config.local.json`.

## Notes

- The script uses arXiv's API for recent-paper discovery and relies on AI or deterministic fallback summaries for the digest content.
- Candidate selection uses a two-stage pipeline: keyword scoring trims to at most `max_keyword_candidates` (default 50), then AI can score and pick the most relevant `max_papers` (default 10). The email shows both keyword score and AI score (`N/A` when AI scoring is unavailable).
- Author metadata now appends primary institution labels after the author list when affiliations are available (for example `(MIT/Harvard)`).
- If the AI API is unavailable, the script falls back to deterministic summaries so the workflow still runs.
- The runner keeps a local weekly marker in `state/sent_iso_week.json` so it does not send duplicate real emails for the same ISO week. Use `--force-send` to bypass this guard for a manual resend.
- For slower AI endpoints (for example Qwen-compatible services), tune `ai_timeout_seconds`, `ai_max_retries`, `ai_retry_backoff_seconds`, and `ai_batch_size` in `config.local.json`.
- `test_send_digest.py` appends one JSON record per run to `state/test_runs.jsonl`, including duration, send status, AI warning counts, and basic AI parameters.
