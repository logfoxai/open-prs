"""Running CI/release badges animate and show the current step."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
_loader = SourceFileLoader("open_prs", str(ROOT / "open-prs"))
_spec = spec_from_loader(_loader.name, _loader)
assert _spec is not None
mod = module_from_spec(_spec)
_loader.exec_module(mod)

REPO = {"name": "types", "owner": {"login": "logfoxai"}}


def suite(name: str, conclusion: str | None, updated_at: str | None = "2026-08-20T19:00:00Z") -> dict:
    return {
        "conclusion": conclusion,
        "updatedAt": updated_at,
        "workflowRun": {
            "workflow": {"name": name},
            "databaseId": 42,
            "runNumber": 9,
            "url": "https://example.test/run/42",
        },
    }


class PostMergeCiRunningTests(unittest.TestCase):
    def test_ci_in_progress_without_ship_is_ci_running_not_merged(self):
        now = datetime.now(timezone.utc)
        pr = {
            "url": "https://example.test/pr/1",
            "merged_at": (now - timedelta(minutes=2)).isoformat(),
            "ci_in_progress": True,
            "running": [{
                "workflow": "CI",
                "run_id": 42,
                "url": "https://example.test/run/42",
                "org": "logfoxai",
                "repo": "types",
            }],
        }
        shown = mod._resolve_deployment(pr, None, now, {})
        self.assertEqual(shown["deploy"], "ci_running")

    def test_ci_in_progress_stays_visible_past_fade_window(self):
        now = datetime.now(timezone.utc)
        pr = {
            "url": "https://example.test/pr/1b",
            "merged_at": (now - timedelta(minutes=30)).isoformat(),
            "ci_in_progress": True,
        }
        shown = mod._resolve_deployment(pr, None, now, {})
        self.assertEqual(shown["deploy"], "ci_running")

    def test_idle_merged_without_ci_stays_merged(self):
        now = datetime.now(timezone.utc)
        pr = {
            "url": "https://example.test/pr/2",
            "merged_at": (now - timedelta(minutes=2)).isoformat(),
            "ci_in_progress": False,
        }
        shown = mod._resolve_deployment(pr, None, now, {})
        self.assertEqual(shown["deploy"], "merged")

    def test_parse_merged_marks_ci_in_progress(self):
        nodes = [{
            "title": "ship it",
            "url": "https://example.test/logfoxai/types/pull/3",
            "number": 3,
            "headRefName": "feat",
            "author": {"login": "agent"},
            "mergedAt": "2026-08-20T19:00:00Z",
            "mergeCommit": {
                "checkSuites": {"nodes": [suite("CI", None)]},
            },
            "repository": REPO,
        }]
        prs = mod._parse_merged_nodes(nodes)
        self.assertEqual(len(prs), 1)
        self.assertTrue(prs[0]["ci_in_progress"])
        self.assertEqual(prs[0]["running"][0]["workflow"], "CI")
        self.assertEqual(prs[0]["running"][0]["run_id"], 42)


class SpinnerBadgeTests(unittest.TestCase):
    def test_spinner_cycles_frames(self):
        frames = {mod._spinner(i) for i in range(20)}
        self.assertGreaterEqual(len(frames), 4)
        for ch in frames:
            self.assertEqual(len(ch), 1)

    def test_pending_ci_badge_uses_spinner(self):
        badge = mod._ci_badge("PENDING", tick=0)
        self.assertIn("ci", badge)
        self.assertIn(mod._spinner(0), badge)
        self.assertNotEqual(mod._ci_badge("PENDING", tick=0), mod._ci_badge("PENDING", tick=1))

    def test_running_release_badge_uses_spinner(self):
        badge = mod._deploy_badge("running", tick=3)
        self.assertIn("release", badge)
        self.assertIn(mod._spinner(3), badge)

    def test_ci_running_deploy_badge_uses_spinner(self):
        badge = mod._deploy_badge("ci_running", tick=2)
        self.assertIn("ci", badge)
        self.assertIn(mod._spinner(2), badge)


class RunningStepFetchTests(unittest.TestCase):
    def test_fetch_running_step_returns_in_progress_step(self):
        payload = {
            "jobs": [{
                "name": "test",
                "status": "in_progress",
                "conclusion": None,
                "steps": [
                    {"name": "Checkout", "status": "completed", "conclusion": "success"},
                    {"name": "Run tests", "status": "in_progress", "conclusion": None},
                ],
            }],
        }
        with patch("subprocess.run") as run:
            run.return_value.stdout = __import__("json").dumps(payload)
            step = mod._fetch_running_step({
                "org": "logfoxai",
                "repo": "types",
                "run_id": 42,
            })
        self.assertEqual(step, "Run tests")

    def test_failed_step_lookup_ignores_running_step_cache(self):
        """A prior in-progress step must not block fetching the real failed step."""
        items = [{
            "failures": [{
                "workflow": "CI",
                "run_id": 42,
                "org": "logfoxai",
                "repo": "types",
            }],
            "running": [],
        }]
        running_cache = {42: "Checkout"}
        failed_cache: dict[int, str] = {}
        with patch.object(mod, "_fetch_failed_step", return_value="Run tests") as fetch_failed:
            mod._apply_step_names(items, failed_cache, running_cache)
            # Simulate watch-mode: only fetch failures missing from the failed cache
            to_fetch = [
                f for f in items[0]["failures"]
                if f.get("run_id") and f["run_id"] not in failed_cache
            ]
            self.assertEqual(len(to_fetch), 1)
            failed_cache[42] = fetch_failed(to_fetch[0])
            mod._apply_step_names(items, failed_cache, running_cache)
        self.assertEqual(items[0]["failures"][0]["step_name"], "Run tests")

    def test_render_shows_running_step_line(self):
        item = {
            "deploy": "ci_running",
            "title": "feat: thing",
            "url": "https://example.test/logfoxai/types/pull/9",
            "author": "agent",
            "merged_age": "1m",
            "branch": "feat",
            "running": [{
                "workflow": "CI",
                "url": "https://example.test/run/42",
                "step_name": "Run tests",
            }],
        }
        lines = mod._render_pr(item, width=80, tick=0)
        joined = "\n".join(lines)
        self.assertIn("CI", joined)
        self.assertIn("Run tests", joined)


if __name__ == "__main__":
    unittest.main()
