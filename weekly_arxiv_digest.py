#!/usr/bin/env python3

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import json
import os
import re
import socket
import smtplib
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Optional


ATOM_NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
RSS_NS = {"arxiv": "http://arxiv.org/schemas/atom", "dc": "http://purl.org/dc/elements/1.1/"}
DEFAULT_CATEGORIES = ["quant-ph", "cond-mat.str-el", "cond-mat.quant-gas", "cond-mat.mes-hall", "cs.ET"]
DEFAULT_KEYWORDS = [
    "quantum",
    "many-body",
    "many body",
    "entanglement",
    "tensor network",
    "simulation",
    "quantum simulation",
    "quantum computing",
    "error correction",
    "qec",
    "Hamiltonian",
    "topological",
    "boson",
    "fermion",
]
DEFAULT_AI_API_BASE = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_AI_MODEL = "qwen-plus"
DEFAULT_HTTP_USER_AGENT = "WeeklyArxivDigest/1.1 (mailto:kunleonwu@gmail.com)"
_ARXIV_LAST_REQUEST_AT = 0.0


@dataclass
class Paper:
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    published: str
    updated: str
    categories: list[str]
    primary_category: str
    link: str
    pdf_link: str
    affiliations: list[str]
    score: float = 0.0
    ai_score: float | None = None
    ai_selection_reason: str = ""


@dataclass
class Summary:
    what_they_did: str
    core_idea: str
    motivation: str
    why_selected: str
    category_labels: list[str]
    institution_suffix: str = ""
    ai_generated: bool = False


def repo_root() -> Path:
    return Path(__file__).resolve().parent


def state_dir() -> Path:
    return repo_root() / "state"


def sent_marker_path() -> Path:
    return state_dir() / "sent_iso_week.json"


def load_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def current_iso_week(now: dt.datetime | None = None) -> tuple[int, int]:
    current = now or dt.datetime.now(dt.timezone.utc)
    iso_year, iso_week, _ = current.isocalendar()
    return iso_year, iso_week


def load_sent_marker(path: Path | None = None) -> dict[str, Any]:
    return load_json_file(path or sent_marker_path())


def digest_already_sent(config: dict[str, Any], path: Path | None = None) -> bool:
    marker = load_sent_marker(path)
    if not marker:
        return False
    iso_year, iso_week = current_iso_week()
    return (
        marker.get("iso_year") == iso_year
        and marker.get("iso_week") == iso_week
        and marker.get("recipient_email") == config.get("recipient_email")
    )


def write_sent_marker(config: dict[str, Any], subject: str, papers: list[Paper], path: Path | None = None) -> None:
    iso_year, iso_week = current_iso_week()
    marker_path = path or sent_marker_path()
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker = {
        "iso_year": iso_year,
        "iso_week": iso_week,
        "sent_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "subject": subject,
        "recipient_email": config.get("recipient_email", ""),
        "arxiv_ids": [paper.arxiv_id for paper in papers],
    }
    marker_path.write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def first_nonempty_env(*names: str) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def resolve_ai_api_key(config: dict[str, Any]) -> str:
    if not config.get("ai_enabled", True):
        return ""

    base = str(config.get("ai_api_base", "")).lower()
    model = str(config.get("ai_model", "")).lower()
    if "openai" in base:
        env_candidates = ("OPENAI_API_KEY", "DASHSCOPE_API_KEY", "CLAUDE_API_KEY")
    elif "anthropic" in base or "claude" in model:
        env_candidates = ("CLAUDE_API_KEY", "DASHSCOPE_API_KEY", "OPENAI_API_KEY")
    elif "dashscope" in base or "qwen" in model:
        env_candidates = ("DASHSCOPE_API_KEY", "CLAUDE_API_KEY", "OPENAI_API_KEY")
    else:
        env_candidates = ("DASHSCOPE_API_KEY", "CLAUDE_API_KEY", "OPENAI_API_KEY")

    env_key = first_nonempty_env(*env_candidates)
    if env_key:
        return env_key

    return str(config.get("ai_api_key", config.get("openai_api_key", ""))).strip()


def load_config(config_path: Path | None) -> dict[str, Any]:
    default_path = repo_root() / "config.local.json"
    path = config_path or default_path
    data = load_json_file(path)
    merged = {
        "sender_email": os.environ.get("DIGEST_FROM_EMAIL", "kunleonwu@gmail.com"),
        "recipient_email": os.environ.get("DIGEST_TO_EMAIL", "kunlong.wu@mail.ustc.edu.cn"),
        "smtp_username": os.environ.get("SMTP_USERNAME", os.environ.get("GMAIL_SMTP_USERNAME", "")),
        "smtp_password": os.environ.get("SMTP_PASSWORD", os.environ.get("GMAIL_SMTP_APP_PASSWORD", "")),
        "smtp_server": os.environ.get("SMTP_SERVER", os.environ.get("GMAIL_SMTP_SERVER", "smtp.gmail.com")),
        "smtp_port": int(os.environ.get("SMTP_PORT", os.environ.get("GMAIL_SMTP_PORT", "587"))),
        "smtp_use_starttls": True,
        "ai_enabled": True,
        "ai_api_key": "",
        "ai_api_base": os.environ.get("AI_API_BASE", DEFAULT_AI_API_BASE),
        "ai_model": os.environ.get("AI_MODEL", DEFAULT_AI_MODEL),
        "ai_timeout_seconds": 45,
        "ai_max_retries": 1,
        "ai_retry_backoff_seconds": 5,
        "ai_batch_size": 2,
        "ai_max_tokens": 1500,
        "ai_enable_thinking": False,
        "categories": DEFAULT_CATEGORIES,
        "keywords": DEFAULT_KEYWORDS,
        "max_candidates_per_category": 30,
        "max_keyword_candidates": 50,
        "max_papers": 10,
        "days_back": 7,
        "arxiv_min_interval_seconds": 4,
        "arxiv_retry_backoff_seconds": 90,
        "fetch_html_affiliations": False,
        "title": "Weekly arXiv Digest",
    }

    config_aliases = {
        "openai_api_key": "ai_api_key",
        "openai_api_base": "ai_api_base",
        "openai_model": "ai_model",
        "openai_timeout_seconds": "ai_timeout_seconds",
        "openai_max_retries": "ai_max_retries",
        "openai_retry_backoff_seconds": "ai_retry_backoff_seconds",
    }
    for key, value in data.items():
        merged[config_aliases.get(key, key)] = value

    merged["ai_api_key"] = resolve_ai_api_key(merged)

    # Backward compatibility for existing configs that still use Gmail-specific keys.
    if not merged.get("smtp_username") and merged.get("gmail_username"):
        merged["smtp_username"] = merged["gmail_username"]
    if not merged.get("smtp_password") and merged.get("gmail_app_password"):
        merged["smtp_password"] = merged["gmail_app_password"]

    merged["openai_api_key"] = merged["ai_api_key"]
    merged["openai_api_base"] = merged["ai_api_base"]
    merged["openai_model"] = merged["ai_model"]
    merged["openai_timeout_seconds"] = merged["ai_timeout_seconds"]
    merged["openai_max_retries"] = merged["ai_max_retries"]
    merged["openai_retry_backoff_seconds"] = merged["ai_retry_backoff_seconds"]

    return merged


def wait_for_arxiv_rate_limit(url: str, min_interval_seconds: float) -> None:
    global _ARXIV_LAST_REQUEST_AT
    if min_interval_seconds <= 0:
        return
    host = urllib.parse.urlparse(url).netloc.lower()
    if not host.endswith("arxiv.org"):
        return
    elapsed = time.monotonic() - _ARXIV_LAST_REQUEST_AT
    if elapsed < min_interval_seconds:
        time.sleep(min_interval_seconds - elapsed)
    _ARXIV_LAST_REQUEST_AT = time.monotonic()


def http_get(
    url: str,
    timeout: int = 60,
    max_retries: int = 3,
    backoff_seconds: int = 5,
    min_interval_seconds: float = 0,
    user_agent: str = DEFAULT_HTTP_USER_AGENT,
    retry_http_429: bool = True,
) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    last_error: Optional[Exception] = None

    for attempt in range(1, max_retries + 2):
        try:
            wait_for_arxiv_rate_limit(url, min_interval_seconds)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            last_error = exc
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            should_retry = (exc.code == 429 and retry_http_429) or 500 <= exc.code < 600
            if should_retry and attempt <= max_retries:
                delay = backoff_seconds * attempt
                if exc.code == 429:
                    delay = max(delay, 90 * attempt)
                if retry_after:
                    try:
                        delay = max(delay, int(retry_after))
                    except ValueError:
                        pass
                print(
                    f"Warning: HTTP {exc.code} from {url} (attempt {attempt}/{max_retries + 1}), retrying in {delay}s.",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise
        except urllib.error.URLError as exc:
            last_error = exc
            if attempt <= max_retries:
                delay = backoff_seconds * attempt
                print(
                    f"Warning: network error fetching {url} (attempt {attempt}/{max_retries + 1}), retrying in {delay}s. Reason: {exc}",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise
        except (socket.timeout, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt <= max_retries:
                delay = backoff_seconds * attempt
                print(
                    f"Warning: timeout fetching {url} (attempt {attempt}/{max_retries + 1}), retrying in {delay}s. Reason: {exc}",
                    file=sys.stderr,
                )
                time.sleep(delay)
                continue
            raise

    if last_error is not None:
        raise last_error
    raise RuntimeError(f"Failed to fetch {url}")


def fetch_recent_papers(
    categories: list[str],
    max_candidates_per_category: int,
    days_back: int,
    arxiv_min_interval_seconds: float = 4,
    arxiv_retry_backoff_seconds: int = 90,
) -> list[Paper]:
    papers_by_id: dict[str, Paper] = {}
    for category in categories:
        for paper in fetch_recent_papers_from_rss(
            category,
            max_candidates_per_category,
            days_back,
            arxiv_min_interval_seconds,
            arxiv_retry_backoff_seconds,
        ):
            existing = papers_by_id.get(paper.arxiv_id)
            if existing is None or parse_iso_datetime(paper.published) > parse_iso_datetime(existing.published):
                papers_by_id[paper.arxiv_id] = paper
    return list(papers_by_id.values())

def fetch_recent_papers_from_rss(
    category: str,
    max_candidates: int,
    days_back: int,
    arxiv_min_interval_seconds: float = 4,
    arxiv_retry_backoff_seconds: int = 90,
) -> list[Paper]:
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_back)
    url = f"https://rss.arxiv.org/rss/{urllib.parse.quote(category)}"
    try:
        xml_text = http_get(
            url,
            timeout=45,
            max_retries=1,
            backoff_seconds=arxiv_retry_backoff_seconds,
            min_interval_seconds=arxiv_min_interval_seconds,
        )
        root = ET.fromstring(xml_text)
    except Exception as exc:
        print(f"Warning: failed to fetch arXiv RSS category {category}: {exc}", file=sys.stderr)
        return []

    papers: list[Paper] = []
    for item in root.findall("./channel/item"):
        if len(papers) >= max_candidates:
            break
        link = clean_text(item.findtext("link", default=""))
        arxiv_id = extract_arxiv_id(link)
        if not arxiv_id:
            guid = clean_text(item.findtext("guid", default=""))
            arxiv_id = guid.rsplit(":", 1)[-1] if guid else ""
        if not arxiv_id:
            continue

        pub_date_text = clean_text(item.findtext("pubDate", default=""))
        try:
            published_dt = email.utils.parsedate_to_datetime(pub_date_text)
            if published_dt.tzinfo is None:
                published_dt = published_dt.replace(tzinfo=dt.timezone.utc)
        except (TypeError, ValueError):
            published_dt = dt.datetime.now(dt.timezone.utc)
        if published_dt < cutoff:
            continue

        description = clean_text(item.findtext("description", default=""))
        abstract = re.sub(r"^arXiv:[^A]+Announce Type:\s*\w+\s*Abstract:\s*", "", description, flags=re.IGNORECASE)
        abstract = re.sub(r"^arXiv:[^\n]+\s*Abstract:\s*", "", abstract, flags=re.IGNORECASE)
        creator = clean_text(item.findtext("dc:creator", default="", namespaces=RSS_NS))
        authors = [part.strip() for part in creator.split(",") if part.strip()] if creator else []
        categories_found = [clean_text(node.text or "") for node in item.findall("category") if clean_text(node.text or "")]
        if category not in categories_found:
            categories_found.insert(0, category)

        papers.append(
            Paper(
                arxiv_id=arxiv_id,
                title=clean_text(item.findtext("title", default="")),
                authors=authors,
                abstract=abstract,
                published=published_dt.astimezone(dt.timezone.utc).isoformat(),
                updated=published_dt.astimezone(dt.timezone.utc).isoformat(),
                categories=categories_found,
                primary_category=categories_found[0] if categories_found else category,
                link=link or f"https://arxiv.org/abs/{arxiv_id}",
                pdf_link=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
                affiliations=[],
            )
        )
    return papers


def parse_iso_datetime(value: str) -> dt.datetime:
    if not value:
        return dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def extract_arxiv_id(uri: str) -> str:
    match = re.search(r"arxiv\.org/abs/([^?#]+)", uri)
    if match:
        return match.group(1)
    return uri.rsplit("/", 1)[-1]


def clean_text(value: str) -> str:
    value = re.sub(r"\s+", " ", value or "")
    return html.unescape(value).strip()


def keyword_score(text: str, keywords: list[str]) -> float:
    lower = text.lower()
    score = 0.0
    for keyword in keywords:
        if keyword.lower() in lower:
            score += 2.0 if "quantum" in keyword.lower() else 1.0
    return score


def score_papers(papers: list[Paper], keywords: list[str]) -> list[Paper]:
    for paper in papers:
        combined = f"{paper.title}\n{paper.abstract}\n{' '.join(paper.categories)}"
        paper.score = keyword_score(combined, keywords)
        if paper.primary_category == "quant-ph":
            paper.score += 2.5
        elif paper.primary_category.startswith("cond-mat"):
            paper.score += 1.5
        elif paper.primary_category == "cs.ET":
            paper.score += 1.0
        paper.score += min(len(paper.abstract) / 5000.0, 1.0)
    return sorted(papers, key=lambda item: (item.score, parse_iso_datetime(item.published)), reverse=True)


def select_keyword_candidates(ranked_papers: list[Paper], max_keyword_candidates: int) -> list[Paper]:
    max_candidates = max(1, max_keyword_candidates)
    matched = [paper for paper in ranked_papers if paper.score > 0]
    pool = matched if matched else ranked_papers
    return pool[:max_candidates]


def build_ai_selection_prompt(config: dict[str, Any], papers: list[Paper], target_count: int) -> str:
    paper_blocks = []
    for index, paper in enumerate(papers, start=1):
        abstract_preview = paper.abstract[:700].strip()
        paper_blocks.append(
            textwrap.dedent(
                f"""
                [{index}]
                Title: {paper.title}
                Keyword score: {paper.score:.2f}
                Abstract: {abstract_preview}
                """
            ).strip()
        )
    joined_blocks = "\n\n".join(paper_blocks)

    return textwrap.dedent(
        f"""
        You are selecting papers for a weekly digest on quantum many-body physics, quantum information, quantum simulation, and quantum computing.

        Choose the {target_count} most relevant and impactful papers from candidates.
        Return STRICT JSON only with this schema:
        {{
          "selected": [
            {{"index": 1, "ai_score": 8.7, "reason": "One sentence explaining why this paper was selected."}}
          ]
        }}

        Selection priorities:
        - relevance to target themes
        - technical novelty and scientific impact
        - preference for recent papers with concrete advances
        Score each selected paper from 0 to 10, where 10 is strongest relevance and impact.
        Keep each reason to one sentence.
        Configured categories: {", ".join(str(category) for category in config.get("categories", []))}
        Configured keywords: {", ".join(str(keyword) for keyword in config.get("keywords", []))}

        Candidate papers:
        {joined_blocks}
        """
    ).strip()


def parse_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed < 0:
        return 0.0
    if parsed > 10:
        return 10.0
    return parsed


def first_sentence(value: str) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = re.search(r"(.+?[.!?])(?:\s|$)", text)
    if match:
        return match.group(1).strip()
    return text


def select_top_papers_with_ai(config: dict[str, Any], papers: list[Paper], top_n: int) -> list[Paper]:
    if not papers:
        return []

    target_count = max(1, min(top_n, len(papers)))
    if not resolve_ai_api_key(config):
        return papers[:target_count]

    prompt = build_ai_selection_prompt(config, papers, target_count)
    raw = call_ai_model(config, prompt, batch_label=" [selection]")
    if not raw:
        return papers[:target_count]

    parsed = extract_json_blob(raw)
    if not parsed:
        return papers[:target_count]

    selected_ids: list[str] = []
    raw_selected = parsed.get("selected")
    if isinstance(raw_selected, list):
        for item in raw_selected:
            if not isinstance(item, dict):
                continue
            try:
                index = int(item.get("index"))
            except (TypeError, ValueError):
                continue
            if 1 <= index <= len(papers):
                paper = papers[index - 1]
                if paper.arxiv_id in selected_ids:
                    continue
                paper.ai_score = parse_float(item.get("ai_score"))
                paper.ai_selection_reason = first_sentence(str(item.get("reason", "")))
                selected_ids.append(paper.arxiv_id)
    else:
        raw_indices = parsed.get("selected_indices", [])
        if not isinstance(raw_indices, list):
            return papers[:target_count]
        for value in raw_indices:
            try:
                index = int(value)
            except (TypeError, ValueError):
                continue
            if 1 <= index <= len(papers):
                arxiv_id = papers[index - 1].arxiv_id
                if arxiv_id not in selected_ids:
                    selected_ids.append(arxiv_id)

    return select_papers_by_ids(papers, selected_ids, target_count)


def select_papers_by_ids(papers: list[Paper], selected_ids: list[str], target_count: int) -> list[Paper]:
    by_id = {paper.arxiv_id: paper for paper in papers}
    selected = [by_id[paper_id] for paper_id in selected_ids if paper_id in by_id]

    if len(selected) < target_count:
        selected_set = {paper.arxiv_id for paper in selected}
        for paper in papers:
            if paper.arxiv_id not in selected_set:
                selected.append(paper)
                selected_set.add(paper.arxiv_id)
            if len(selected) >= target_count:
                break

    return selected[:target_count]


def call_ai_model(config: dict[str, Any], prompt: str, batch_label: str = "") -> str:
    api_key = resolve_ai_api_key(config)
    if not api_key:
        return ""
    model = config.get("ai_model", DEFAULT_AI_MODEL)
    base = str(config.get("ai_api_base", DEFAULT_AI_API_BASE)).rstrip("/")
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "max_tokens": int(config.get("ai_max_tokens", 3000)),
            "response_format": {"type": "json_object"},
            "enable_thinking": bool(config.get("ai_enable_thinking", False)),
            "messages": [
                {"role": "system", "content": "You are a precise scientific editor who writes concise arXiv digest summaries in strict JSON."},
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        f"{base}/chat/completions",
        data=payload,
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    timeout_seconds = int(config.get("ai_timeout_seconds", 120))
    max_retries = int(config.get("ai_max_retries", 2))
    backoff_seconds = int(config.get("ai_retry_backoff_seconds", 2))

    for attempt in range(1, max_retries + 2):
        try:
            with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"]
        except Exception as exc:
            if attempt <= max_retries:
                print(
                    f"Warning: AI request failed (attempt {attempt}/{max_retries + 1}{batch_label}). Retrying in {backoff_seconds}s. Reason: {exc}",
                    file=sys.stderr,
                )
                time.sleep(backoff_seconds)
                continue
            print(
                f"Warning: AI summary request failed, using fallback summaries{batch_label}. Reason: {exc}",
                file=sys.stderr,
            )
            return ""

    return ""


def generate_ai_summaries(config: dict[str, Any], papers: list[Paper]) -> dict[str, Summary]:
    if not resolve_ai_api_key(config):
        return fallback_summaries(papers)

    summaries: dict[str, Summary] = {}
    batch_size = max(1, int(config.get("ai_batch_size", 5)))
    total_batches = (len(papers) + batch_size - 1) // batch_size

    for batch_index, start in enumerate(range(0, len(papers), batch_size), start=1):
        batch = papers[start : start + batch_size]
        prompt = build_summary_prompt(batch, config)
        raw = call_ai_model(config, prompt, batch_label=f" [batch {batch_index}/{total_batches}]")
        if not raw:
            continue
        parsed = extract_json_blob(raw)
        if not parsed:
            print(f"Warning: AI response could not be parsed for batch {batch_index}/{total_batches}; using fallback for this batch.", file=sys.stderr)
            continue

        for item in parsed.get("papers", []):
            arxiv_id = str(item.get("arxiv_id", "")).strip()
            if not arxiv_id:
                continue
            summaries[arxiv_id] = Summary(
                what_they_did=str(item.get("what_they_did", "")).strip(),
                core_idea=str(item.get("core_idea", "")).strip(),
                motivation=str(item.get("motivation", "")).strip(),
                why_selected=str(item.get("why_selected", "")).strip(),
                category_labels=[str(label).strip() for label in item.get("category_labels", []) if str(label).strip()],
                institution_suffix=normalize_institution_suffix(str(item.get("institution_suffix", ""))),
                ai_generated=True,
            )

    if len(summaries) == len(papers):
        return summaries

    missing = [paper for paper in papers if paper.arxiv_id not in summaries]
    if missing:
        summaries.update(fallback_summaries(missing))

    return summaries


def build_summary_prompt(papers: list[Paper], config: dict[str, Any]) -> str:
    paper_blocks = []
    for index, paper in enumerate(papers, start=1):
        paper_blocks.append(
            textwrap.dedent(
                f"""
                [{index}]
                arXiv ID: {paper.arxiv_id}
                Title: {paper.title}
                Authors: {', '.join(paper.authors)}
                Affiliations: {'; '.join(paper.affiliations) if paper.affiliations else 'N/A'}
                Categories: {', '.join(paper.categories)}
                Published: {paper.published}
                Abstract: {paper.abstract[:1800]}
                """
            ).strip()
        )
    joined_blocks = "\n\n".join(paper_blocks)
    labels = {
        "quantum information": "Quantum Information",
        "many-body": "Many-Body",
        "quantum simulation": "Quantum Simulation",
        "quantum computing": "Quantum Computing",
        "quantum error correction": "Quantum Error Correction",
    }
    return textwrap.dedent(
        f"""
        Select up to {len(papers)} papers that best fit the user's interests in quantum many-body physics, quantum information, quantum simulation, and quantum computing.

        Return STRICT JSON only, no markdown, with this schema:
        {{
          "papers": [
            {{
              "arxiv_id": "...",
              "category_labels": ["Quantum Information"],
                            "institution_suffix": "MIT/Harvard",
              "what_they_did": "1-2 sentences",
              "core_idea": "1-2 sentences",
              "motivation": "1-2 sentences",
              "why_selected": "1-2 sentences"
            }}
          ]
        }}

        Use concise scientific language. Prefer papers with clear technical progress, strong relevance to the requested topics, and recent impact.
        Use these category labels when relevant: {json.dumps(labels, ensure_ascii=True)}.
        For institution_suffix, summarize major collaborating institutions into 1-3 short names joined by '/'.
        Do not include parentheses in institution_suffix.

        Candidate papers:
        {joined_blocks}
        """
    ).strip()


def extract_json_blob(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0 or end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None


def fallback_summaries(papers: list[Paper]) -> dict[str, Summary]:
    summaries: dict[str, Summary] = {}
    for paper in papers:
        abstract = paper.abstract
        first_sentence = abstract.split(". ")[0].strip()
        if not first_sentence.endswith("."):
            first_sentence += "."
        if len(first_sentence) > 240:
            first_sentence = first_sentence[:237].rstrip() + "..."
        summaries[paper.arxiv_id] = Summary(
            what_they_did=first_sentence,
            core_idea="The paper combines recent quantum many-body or quantum information methods with the problem it studies.",
            motivation="It addresses a current gap in the requested quantum topics and is relevant to the weekly digest.",
            why_selected="Selected by the fallback heuristic because its title, abstract, and category strongly matched the digest scope.",
            category_labels=map_categories(paper),
            institution_suffix=fallback_institution_suffix_from_affiliations(paper.affiliations),
            ai_generated=False,
        )
    return summaries


def normalize_institution_suffix(value: str) -> str:
    text = clean_text(value).strip("() ")
    if not text:
        return ""
    labels = [part.strip() for part in text.split("/") if part.strip()]
    deduped: list[str] = []
    for label in labels:
        if label not in deduped:
            deduped.append(label)
        if len(deduped) >= 3:
            break
    return "/".join(deduped)


def map_categories(paper: Paper) -> list[str]:
    labels: list[str] = []
    category_map = {
        "quant-ph": "Quantum Information",
        "cond-mat.str-el": "Many-Body",
        "cond-mat.quant-gas": "Quantum Simulation",
        "cond-mat.mes-hall": "Many-Body",
        "cs.ET": "Quantum Computing",
    }
    for category in paper.categories:
        label = category_map.get(category)
        if label and label not in labels:
            labels.append(label)
    if not labels:
        labels.append("Quantum Information")
    return labels


def fetch_affiliations_from_html(arxiv_id: str) -> list[str]:
    try:
        page = http_get(f"https://arxiv.org/html/{arxiv_id}", timeout=30, max_retries=1, backoff_seconds=30, min_interval_seconds=4)
    except Exception:
        return []

    matches = re.findall(
        r"<span[^>]*class=['\"][^'\"]*ltx_contact[^'\"]*ltx_role_affiliation[^'\"]*['\"][^>]*>(.*?)</span>",
        page,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not matches:
        return []

    cleaned: list[str] = []
    for block in matches:
        text = re.sub(r"<sup[\s\S]*?</sup>", " ", block, flags=re.IGNORECASE)
        text = re.sub(r"<br\s*/?>", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"<[^>]+>", " ", text)
        text = clean_text(text)
        if len(text) >= 8 and any(char.isalpha() for char in text):
            cleaned.append(text)

    # Preserve order while deduplicating and then compress to concise institution labels.
    deduped = list(dict.fromkeys(cleaned))
    concise = compress_affiliations(deduped)
    return concise or deduped


def compress_affiliations(affiliations: list[str]) -> list[str]:
    concise: list[str] = []
    for affiliation in affiliations:
        name = extract_institution_name(affiliation)
        if name and name not in concise:
            concise.append(name)
    return concise


def extract_institution_name(affiliation: str) -> str:
    # Keep institution-like segments and strip postal/address noise.
    parts = [part.strip() for part in affiliation.split(",") if part.strip()]
    institution_keywords = (
        "university",
        "institute",
        "institut",
        "college",
        "academy",
        "laboratory",
        "lab",
        "school",
        "centre",
        "center",
        "cnrs",
        "inria",
        "max planck",
        "wigner",
    )

    picked: list[str] = []
    for part in parts:
        lower = part.lower()
        if any(keyword in lower for keyword in institution_keywords):
            picked.append(part)

    if not picked:
        # Fallback to the first meaningful segment.
        return parts[0] if parts else affiliation

    # Limit length to keep author line readable.
    candidate = ", ".join(picked[:2]).strip()
    return candidate[:120].rstrip(" ,")


def extract_primary_institution_labels(affiliations: list[str], max_count: int = 3) -> list[str]:
    labels: list[str] = []
    for affiliation in affiliations:
        label = extract_institution_name(affiliation)
        label = clean_text(label)
        if label and label not in labels:
            labels.append(label)
        if len(labels) >= max_count:
            break
    return labels


def fallback_institution_suffix_from_affiliations(affiliations: list[str]) -> str:
    labels = extract_primary_institution_labels(affiliations)
    shortened: list[str] = []
    for label in labels:
        parts = [part.strip() for part in label.split(",") if part.strip()]
        if parts:
            shortened.append(parts[0][:40].strip())
        if len(shortened) >= 3:
            break
    return normalize_institution_suffix("/".join(shortened))


def format_authors_with_institutions(authors: list[str], institution_suffix: str) -> str:
    author_text = ", ".join(authors)
    suffix = normalize_institution_suffix(institution_suffix)
    if suffix:
        return f"{author_text} ({suffix})"
    return author_text


def selection_reason_for_email(paper: Paper, summary: Summary) -> str:
    reason = first_sentence(paper.ai_selection_reason or summary.why_selected)
    if reason:
        return reason
    return "Selected because its title, abstract, and category matched the digest scope."


def build_email_html(config: dict[str, Any], papers: list[Paper], summaries: dict[str, Summary]) -> str:
    monday_label = dt.datetime.now().strftime("%Y-%m-%d")
    topic_pills = ["Quantum Information", "Many-Body", "Quantum Simulation", "Quantum Computing"]
    cards = []
    ai_count = 0
    for index, paper in enumerate(papers, start=1):
        summary = summaries.get(paper.arxiv_id, fallback_summaries([paper])[paper.arxiv_id])
        institution_suffix = summary.institution_suffix or fallback_institution_suffix_from_affiliations(paper.affiliations)
        author_line = format_authors_with_institutions(paper.authors, institution_suffix)
        category_labels = summary.category_labels or map_categories(paper)
        if summary.ai_generated:
            ai_count += 1
        ai_marker = '<span style="display:inline-block;color:#64748b;font-size:12px;margin-right:4px;">⟡</span>' if summary.ai_generated else ""
        ai_score_text = f"{paper.ai_score:.1f}/10" if paper.ai_score is not None else "N/A"
        score_line = f"Keyword score: {paper.score:.1f} · AI score: {ai_score_text}"
        why_selected = selection_reason_for_email(paper, summary)
        meta_parts = [author_line]
        meta_parts.append(str(dt.datetime.fromisoformat(paper.published.replace('Z', '+00:00')).year))
        meta_line = " · ".join(meta_parts)
        category_html = "".join(
            f'<span style="display:inline-block;background:{category_style(label)[0]};color:{category_style(label)[1]};padding:3px 7px;border-radius:999px;font-size:12px;font-weight:600;margin:0 6px 6px 0;">{html.escape(label)}</span>'
            for label in category_labels
        )
        cards.append(
            f"""
            <div style="background:#fff;border:1px solid #e5e7eb;border-radius:10px;padding:18px;margin-bottom:12px;">
              <div style="display:flex;align-items:flex-start;gap:10px;flex-wrap:wrap;">
                <div style="background:#111827;color:#fff;border-radius:6px;padding:6px 10px;font-size:13px;font-weight:700;line-height:1;">{index}</div>
                <div style="flex:1;min-width:0;">
                  <div style="font-size:18px;font-weight:700;line-height:1.35;margin-bottom:4px;"><a href="{html.escape(paper.link)}" style="color:#0066cc;text-decoration:none;">{html.escape(paper.title)}</a></div>
                  <div style="font-size:12px;color:#6b7280;">{html.escape(meta_line)}</div>
                  <div style="font-size:12px;color:#374151;margin-top:3px;">{html.escape(score_line)}</div>
                </div>
              </div>
              <div style="margin-top:10px;">{category_html}</div>
              <div style="margin-top:12px;border-left:3px solid #6366f1;background:#f9fafb;border-radius:0 6px 6px 0;padding:10px 14px;font-size:14px;line-height:1.55;">
                <div><span style="font-weight:700;color:#4338ca;">What they did:</span> {ai_marker}{html.escape(summary.what_they_did)}</div>
                <div style="margin-top:6px;"><span style="font-weight:700;color:#4338ca;">Core idea:</span> {ai_marker}{html.escape(summary.core_idea)}</div>
                <div style="margin-top:6px;"><span style="font-weight:700;color:#4338ca;">Motivation:</span> {ai_marker}{html.escape(summary.motivation)}</div>
              </div>
              <div style="margin-top:10px;font-size:13px;color:#6b7280;font-style:italic;">Why selected: {html.escape(why_selected)}</div>
            </div>
            """
        )
    topics_html = "".join(
        f'<span style="display:inline-block;background:rgba(255,255,255,0.12);color:#cbd5e0;padding:6px 10px;border-radius:999px;font-size:12px;font-weight:600;margin:0 6px 6px 0;">{html.escape(topic)}</span>'
        for topic in topic_pills
    )
    empty_state_html = ""
    if not papers:
        empty_state_html = """
        <div style="background:#fff;border-radius:10px;padding:22px;margin-bottom:12px;border:1px solid #e5e7eb;">
          <div style="font-size:18px;font-weight:700;color:#111827;margin-bottom:6px;">No papers were selected this week.</div>
          <div style="font-size:14px;line-height:1.6;color:#4b5563;">Dry runs still render this preview, but real send mode skips email delivery when the digest has no selected papers.</div>
        </div>
        """
    body = f"""
    <html>
      <body style="margin:0;padding:0;background:#f5f5f7;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;color:#111827;">
        <div style="max-width:620px;margin:0 auto;padding:24px 16px;">
          <div style="background:#111827;color:#fff;border-radius:12px 12px 0 0;padding:22px 20px;text-align:center;">
            <div style="font-size:28px;line-height:1;margin-bottom:8px;">📡 Weekly arXiv Digest</div>
            <div style="font-size:15px;color:#e5e7eb;margin-bottom:12px;">{html.escape(monday_label)}</div>
            <div>{topics_html}</div>
          </div>
          <div style="padding:16px 0;">
                        {empty_state_html}
            {''.join(cards)}
          </div>
          <div style="background:#f3f4f6;border-radius:0 0 12px 12px;padding:16px 20px;text-align:center;color:#6b7280;font-size:12px;">
            Generated automatically for {html.escape(config['recipient_email'])}. This message can be recreated on demand from the local runner.
            <div style="margin-top:6px;">AI model: {html.escape(config.get('ai_model', 'disabled'))} · AI-generated summaries: {ai_count}/{len(papers)} · ⟡ indicates AI-generated summary text.</div>
          </div>
        </div>
      </body>
    </html>
    """
    return textwrap.dedent(body).strip()


def category_style(label: str) -> tuple[str, str]:
    styles = {
        "Quantum Information": ("#ede9fe", "#6d28d9"),
        "Many-Body": ("#dbeafe", "#1d4ed8"),
        "Quantum Simulation": ("#d1fae5", "#065f46"),
        "Quantum Computing": ("#fef3c7", "#92400e"),
        "Quantum Error Correction": ("#fee2e2", "#991b1b"),
    }
    return styles.get(label, ("#e5e7eb", "#374151"))


def send_email(config: dict[str, Any], subject: str, html_body: str) -> None:
    message = EmailMessage()
    message["From"] = config["sender_email"]
    message["To"] = config["recipient_email"]
    message["Subject"] = subject
    message["Date"] = email.utils.formatdate(localtime=True)
    message.set_content("This message contains an HTML digest. Please view it in an HTML-capable email client.")
    message.add_alternative(html_body, subtype="html")

    max_attempts = int(config.get("smtp_max_retries", 2)) + 1
    for attempt in range(1, max_attempts + 1):
        try:
            with smtplib.SMTP(config["smtp_server"], config["smtp_port"], timeout=30) as smtp:
                if config.get("smtp_use_starttls", True):
                    smtp.starttls()
                if config.get("smtp_username") and config.get("smtp_password"):
                    smtp.login(config["smtp_username"], config["smtp_password"])
                smtp.send_message(message)
            return
        except OSError as exc:
            if attempt >= max_attempts:
                raise
            delay = 10 * attempt
            print(f"Warning: SMTP send failed (attempt {attempt}/{max_attempts}), retrying in {delay}s. Reason: {exc}", file=sys.stderr)
            time.sleep(delay)


def write_output(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Generate and send a weekly arXiv digest.")
    parser.add_argument("--config", type=Path, help="Optional JSON config file path.")
    parser.add_argument("--dry-run", action="store_true", help="Generate output without sending email.")
    parser.add_argument("--output-html", type=Path, help="Write the generated HTML to a file.")
    parser.add_argument("--disable-ai", action="store_true", help="Disable AI summary generation and use fallback summaries only.")
    parser.add_argument("--force-send", action="store_true", help="Send even if this ISO week already has a sent marker.")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if args.disable_ai:
        config["ai_enabled"] = False
        config["ai_api_key"] = ""

    candidates = fetch_recent_papers(
        config["categories"],
        config["max_candidates_per_category"],
        config["days_back"],
        float(config.get("arxiv_min_interval_seconds", 4)),
        int(config.get("arxiv_retry_backoff_seconds", 90)),
    )
    if not candidates:
        print("Warning: no recent arXiv candidates found.", file=sys.stderr)

    ranked = score_papers(candidates, config["keywords"]) if candidates else []
    keyword_candidates = select_keyword_candidates(ranked, int(config.get("max_keyword_candidates", 50))) if ranked else []
    top_n = min(int(config.get("max_papers", 10)), 10)
    selected = select_top_papers_with_ai(config, keyword_candidates, top_n) if keyword_candidates else []

    if config.get("fetch_html_affiliations", False):
        for paper in selected:
            if not paper.affiliations:
                paper.affiliations = fetch_affiliations_from_html(paper.arxiv_id)

    summaries = generate_ai_summaries(config, selected) if selected else {}
    html_body = build_email_html(config, selected, summaries)
    subject = f"📡 Weekly arXiv Digest — {dt.datetime.now().strftime('%Y-%m-%d')}"

    if args.output_html:
        write_output(args.output_html, html_body)

    if args.dry_run:
        print(html_body)
        return 0

    if not selected:
        print("No papers selected; skipping email send.")
        return 0

    if not args.force_send and digest_already_sent(config):
        iso_year, iso_week = current_iso_week()
        print(
            f"Digest already sent to {config['recipient_email']} for ISO week {iso_year}-{iso_week:02d}. "
            "Use --force-send to resend."
        )
        return 0

    send_email(config, subject, html_body)
    write_sent_marker(config, subject, selected)
    print(f"Sent digest to {config['recipient_email']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
