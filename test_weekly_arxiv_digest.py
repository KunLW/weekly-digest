from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import weekly_arxiv_digest as digest


def run_main_silently(args: list[str]) -> int:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        return digest.main(args)


def sample_paper(arxiv_id: str = "2501.00001") -> digest.Paper:
    return digest.Paper(
        arxiv_id=arxiv_id,
        title="Escaped <Quantum> Result",
        authors=["Ada Lovelace", "Niels Bohr"],
        abstract="We demonstrate a concrete quantum simulation result. It is useful.",
        published="2025-01-01T00:00:00+00:00",
        updated="2025-01-01T00:00:00+00:00",
        categories=["quant-ph"],
        primary_category="quant-ph",
        link=f"https://arxiv.org/abs/{arxiv_id}",
        pdf_link=f"https://arxiv.org/pdf/{arxiv_id}.pdf",
        affiliations=[],
        score=4.25,
    )


class WeeklyDigestTests(unittest.TestCase):
    def test_marker_write_and_duplicate_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            marker_path = Path(tmpdir) / "sent_iso_week.json"
            config = {"recipient_email": "reader@example.com"}
            paper = sample_paper()

            digest.write_sent_marker(config, "Subject", [paper], marker_path)

            self.assertTrue(digest.digest_already_sent(config, marker_path))
            self.assertFalse(digest.digest_already_sent({"recipient_email": "other@example.com"}, marker_path))

    def test_main_skips_empty_real_send(self) -> None:
        with mock.patch.object(digest, "fetch_recent_papers", return_value=[]), mock.patch.object(digest, "send_email") as send_email:
            exit_code = run_main_silently(["--disable-ai"])

        self.assertEqual(exit_code, 0)
        send_email.assert_not_called()

    def test_dry_run_does_not_write_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            marker_path = Path(tmpdir) / "sent_iso_week.json"
            with (
                mock.patch.object(digest, "sent_marker_path", return_value=marker_path),
                mock.patch.object(digest, "fetch_recent_papers", return_value=[sample_paper()]),
                mock.patch.object(digest, "send_email") as send_email,
            ):
                exit_code = run_main_silently(["--dry-run", "--disable-ai"])

            self.assertEqual(exit_code, 0)
            self.assertFalse(marker_path.exists())
            send_email.assert_not_called()

    def test_duplicate_skip_and_force_send_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            marker_path = Path(tmpdir) / "sent_iso_week.json"
            config = {"recipient_email": "kunlong.wu@mail.ustc.edu.cn"}
            digest.write_sent_marker(config, "Subject", [sample_paper()], marker_path)

            with (
                mock.patch.object(digest, "sent_marker_path", return_value=marker_path),
                mock.patch.object(digest, "fetch_recent_papers", return_value=[sample_paper()]),
                mock.patch.object(digest, "send_email") as send_email,
            ):
                duplicate_exit = run_main_silently(["--disable-ai"])
                forced_exit = run_main_silently(["--disable-ai", "--force-send"])

            self.assertEqual(duplicate_exit, 0)
            self.assertEqual(forced_exit, 0)
            self.assertEqual(send_email.call_count, 1)

    def test_ai_selection_scores_reasons_duplicates_and_fallback_fill(self) -> None:
        papers = [sample_paper("2501.00001"), sample_paper("2501.00002"), sample_paper("2501.00003")]
        raw = """
        {
          "selected": [
            {"index": 1, "ai_score": 11, "reason": "Strong quantum simulation advance. Extra sentence."},
            {"index": 1, "ai_score": 5, "reason": "Duplicate should be ignored."},
            {"index": 2, "reason": "Relevant tensor-network result."}
          ]
        }
        """
        config = {"ai_enabled": True, "ai_api_key": "key", "ai_api_base": "https://example.com", "ai_model": "model"}

        with mock.patch.object(digest, "call_ai_model", return_value=raw):
            selected = digest.select_top_papers_with_ai(config, papers, 3)

        self.assertEqual([paper.arxiv_id for paper in selected], ["2501.00001", "2501.00002", "2501.00003"])
        self.assertEqual(selected[0].ai_score, 10.0)
        self.assertEqual(selected[0].ai_selection_reason, "Strong quantum simulation advance.")
        self.assertIsNone(selected[1].ai_score)
        self.assertEqual(selected[1].ai_selection_reason, "Relevant tensor-network result.")
        self.assertIsNone(selected[2].ai_score)

    def test_ai_selection_malformed_json_falls_back_to_ranked_order(self) -> None:
        papers = [sample_paper("2501.00001"), sample_paper("2501.00002")]
        config = {"ai_enabled": True, "ai_api_key": "key", "ai_api_base": "https://example.com", "ai_model": "model"}

        with mock.patch.object(digest, "call_ai_model", return_value="not json"):
            selected = digest.select_top_papers_with_ai(config, papers, 1)

        self.assertEqual([paper.arxiv_id for paper in selected], ["2501.00001"])
        self.assertIsNone(selected[0].ai_score)

    def test_email_html_includes_scores_and_escapes_dynamic_text(self) -> None:
        paper = sample_paper()
        paper.ai_score = 8.5
        paper.ai_selection_reason = "Selected for a sharp result."
        summary = digest.fallback_summaries([paper])[paper.arxiv_id]

        html = digest.build_email_html({"recipient_email": "reader@example.com", "ai_model": "model"}, [paper], {paper.arxiv_id: summary})

        self.assertIn("Keyword score: 4.2", html)
        self.assertIn("AI score: 8.5/10", html)
        self.assertIn("Escaped &lt;Quantum&gt; Result", html)
        self.assertIn("Selected for a sharp result.", html)

    def test_arxiv_retry_backoff_passed_to_rss_fetch(self) -> None:
        with mock.patch.object(digest, "fetch_recent_papers_from_rss", return_value=[]) as fetch_rss:
            digest.fetch_recent_papers(["quant-ph"], 5, 7, 4, 123)

        fetch_rss.assert_called_once_with("quant-ph", 5, 7, 4, 123)


if __name__ == "__main__":
    unittest.main()
