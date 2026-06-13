---
name: agent_rule
description: Efficient operating rules for the weekly arXiv quantum digest agent.
---

# AGENT_RULE

This repository runs an automated weekly arXiv digest for quantum many-body physics,
quantum information, quantum simulation, and quantum computing.

The agent should prefer the local automation over manual browsing or hand-written
digest assembly. Use `weekly_arxiv_digest.py` as the source of truth for runtime
behavior, `config.local.json` for private/local settings, and `install_ecs_cron.sh`
for deployment.

## Operating Principles

- Keep the workflow automated, reproducible, and easy to run from ECS cron.
- Make the smallest change that improves reliability, clarity, or digest quality.
- Prefer config-driven behavior over hardcoded user-specific values.
- Never put secrets, API keys, app passwords, or private credentials in tracked files.
- Preserve graceful degradation: if AI, arXiv, or SMTP is temporarily unavailable, the
  script should fail clearly or use deterministic fallback behavior where appropriate.
- Do not add non-ECS deployment paths unless explicitly requested.

## Primary Workflow

1. Load config from `config.local.json` when present, otherwise use safe defaults and
   environment variables.
2. Fetch recent papers from the configured arXiv categories.
3. Rank candidates with deterministic keyword/category scoring for filtering first and AI scoring next. The email should contain both scores and scientific summaries. One sentence for the reason for selection.
4. Fall back to deterministic summaries for any paper not successfully summarized by AI.
5. Render a mobile-friendly HTML digest.
6. In dry-run mode, print/write the HTML without sending email.
7. In send mode, send the HTML digest through SMTP and report success or failure.

## Paper Selection Rules

- Focus on papers from the past 7 days unless config says otherwise.
- Target categories: `quant-ph`, `cond-mat.str-el`, `cond-mat.quant-gas`,
  `cond-mat.mes-hall`, and `cs.ET`.
- User should be able to change the interesting categories and keywords in the config file, and the agent should use those to prioritize papers.
- Prioritize concrete advances in:
  - quantum many-body physics
  - quantum information
  - quantum simulation
  - quantum computing
  - quantum error correction
  - tensor networks, entanglement, Hamiltonian simulation, and related methods
- Prefer papers with clear technical novelty, strong relevance, or broad scientific
  impact.
- Keep the final digest compact. The default production target should remain no more
  than 10 papers unless the user explicitly asks for more.

## Summary Rules

Each selected paper should have:

1. `What they did`: the concrete result or achievement.
2. `Core idea`: the technical mechanism, method, or conceptual insight.
3. `Motivation`: the field-level problem or gap being addressed.
4. `Why selected`: why this paper belongs in this digest.
5. Category labels that are relevant to the paper's content and the digest's focus areas.

Summaries must be specific, concise, and scientifically careful. Avoid generic filler.
If AI output is missing, malformed, or low confidence, use deterministic fallback text
rather than blocking the run.

## HTML Email Rules

- Use a single self-contained HTML email body with inline styles. The background should be as simple as possible, only important word or sentence highlights should be colored, and the overall style should be clean and minimal.
- Keep width around 620px and readable on mobile and desktop email clients.
- Include title, date, topic labels, numbered paper cards, links, author metadata,
  category labels, summaries, and a footer.
- Escape dynamic text before embedding it in HTML.
- Keep styling simple and robust for email clients.
- The subject should follow: `Weekly arXiv Digest - YYYY-MM-DD` unless existing code
  intentionally uses a richer subject.
- Only send when the content is non-empty. 

## Runtime And Deployment

- `run_weekly_arxiv_digest.sh` is the normal entrypoint for manual and cron runs.
- `install_ecs_cron.sh` is the only tracked deployment installer.
- ECS cron should write logs under `logs/`.
- Generated state, logs, previews, and telemetry should stay out of tracked source
  unless the user explicitly asks to commit an example artifact.
- Config should support environment variable overrides for SMTP and AI settings.

## Testing And Review

Before considering changes complete:

- Run `python3 -m py_compile weekly_arxiv_digest.py test_send_digest.py` after Python
  edits.
- Run a dry-run when behavior changes and network/config conditions allow it.
- Check for stale references with `rg` after renames or deployment cleanup.
- Review `git status --short` so unrelated user changes are not accidentally hidden
  or reverted.

## Repository Hygiene

- Keep tracked files focused on source, docs, config examples, and ECS deployment.
- Do not reintroduce macOS `launchd`, local machine paths, or other deployment methods
  without explicit user approval.
- Keep README instructions aligned with actual scripts.
- Keep `config.example.json` safe: placeholders only, no real credentials.
- Prefer simple standard-library Python unless a dependency clearly earns its weight.
