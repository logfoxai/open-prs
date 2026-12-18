"""Post-merge badge is ship-pipeline status, not “any workflow succeeded.”"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_loader
from importlib.machinery import SourceFileLoader
from pathlib import Path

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
            "databaseId": 1,
            "runNumber": 9,
            "url": "https://example.test/run/1",
        },
    }


def status(suites: list[dict]):
    return mod._workflow_status_from_rollup(suites, REPO)


class ShipWorkflowNameTests(unittest.TestCase):
    def test_release_deploy_publish_are_ship(self):
        for name in ("release", "Release", "deploy", "npm-publish", "Publish package"):
            self.assertTrue(mod._is_ship_workflow(name), name)

    def test_ci_and_unrelated_names_are_not_ship(self):
        for name in ("CI", "lint", "test", None, ""):
            self.assertFalse(mod._is_ship_workflow(name), name)


class WorkflowStatusFromShipPipelineTests(unittest.TestCase):
    def test_ci_only_success_is_not_a_release(self):
        ws, failures = status([suite("CI", "SUCCESS")])
        self.assertIsNone(ws)
        self.assertEqual(failures, [])

    def test_ci_only_failure_is_not_a_release_failure(self):
        ws, failures = status([suite("CI", "FAILURE")])
        self.assertIsNone(ws)
        self.assertEqual(failures, [])

    def test_release_success_is_success(self):
        ws, failures = status([suite("CI", "SUCCESS"), suite("release", "SUCCESS")])
        self.assertEqual(ws["status"], "success")
        self.assertEqual(failures, [])

    def test_publish_and_deploy_names_count_as_ship(self):
        for name in ("publish", "deploy"):
            ws, _ = status([suite(name, "SUCCESS")])
            self.assertEqual(ws["status"], "success", name)

    def test_release_failure_is_failure(self):
        ws, failures = status(
            [suite("CI", "SUCCESS"), suite("release", "FAILURE")],
        )
        self.assertEqual(ws["status"], "failure")
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["workflow"], "release")

    def test_release_in_progress_is_running(self):
        ws, _ = status(
            [suite("CI", "SUCCESS"), suite("release", None)],
        )
        self.assertEqual(ws["status"], "running")

    def test_skipped_release_only_is_not_a_release(self):
        ws, _ = status([suite("release", "SKIPPED")])
        self.assertIsNone(ws)

    def test_success_plus_skipped_ship_is_success(self):
        ws, _ = status([suite("release", "SUCCESS"), suite("publish", "SKIPPED")])
        self.assertEqual(ws["status"], "success")

    def test_no_suites_is_not_a_release(self):
        ws, _ = status([])
        self.assertIsNone(ws)

    def test_newer_successful_release_wins_over_stale_failure(self):
        ws, failures = status([
            suite("release", "FAILURE", "2026-08-20T18:00:00Z"),
            suite("release", "SUCCESS", "2026-08-20T19:00:00Z"),
        ])
        self.assertEqual(ws["status"], "success")
        self.assertEqual(failures, [])

    def test_newer_failed_release_wins_over_stale_success(self):
        ws, failures = status([
            suite("release", "SUCCESS", "2026-08-20T18:00:00Z"),
            suite("release", "FAILURE", "2026-08-20T19:00:00Z"),
        ])
        self.assertEqual(ws["status"], "failure")
        self.assertEqual(len(failures), 1)

    def test_timed_out_release_includes_failure_details(self):
        ws, failures = status([suite("release", "TIMED_OUT")])
        self.assertEqual(ws["status"], "failure")
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["workflow"], "release")

    def test_newer_skipped_release_does_not_hide_prior_failure(self):
        ws, failures = status([
            suite("release", "FAILURE", "2026-08-20T18:00:00Z"),
            suite("release", "SKIPPED", "2026-08-20T19:00:00Z"),
        ])
        self.assertIsNotNone(ws)
        self.assertEqual(ws["status"], "failure")
        self.assertEqual(len(failures), 1)


class ResolveDeploymentBadgeTests(unittest.TestCase):
    def test_no_ship_status_stays_merged(self):
        now = datetime.now(timezone.utc)
        pr = {
            "url": "https://example.test/pr/1",
            "merged_at": (now - timedelta(minutes=2)).isoformat(),
        }
        shown = mod._resolve_deployment(pr, None, now, {})
        self.assertEqual(shown["deploy"], "merged")

    def test_ship_success_badge_key_is_success(self):
        now = datetime.now(timezone.utc)
        pr = {
            "url": "https://example.test/pr/2",
            "merged_at": (now - timedelta(minutes=2)).isoformat(),
        }
        shown = mod._resolve_deployment(
            pr,
            {"status": "success", "completed_at": now - timedelta(minutes=1)},
            now,
            {},
        )
        self.assertEqual(shown["deploy"], "success")

    def test_badges_label_pipeline_ci_vs_release(self):
        self.assertIn("ci", mod.CI_BADGES["SUCCESS"])
        self.assertIn("ci", mod.CI_BADGES["FAILURE"])
        self.assertIn("release", mod.DEPLOY_BADGES["success"])
        self.assertIn("release", mod.DEPLOY_BADGES["failure"])
        self.assertIn("release", mod.DEPLOY_BADGES["running"])
        self.assertNotIn("deployed", mod.DEPLOY_BADGES["success"])
        self.assertNotIn("deploying", mod.DEPLOY_BADGES["running"])
        self.assertNotEqual(mod.DEPLOY_BADGES["failure"], mod.CI_BADGES["FAILURE"])


def _merged_pr(
    *,
    number: int,
    repo: str,
    org: str = "logfoxai",
    merged_at: datetime,
    status: str | None,
    completed_at: datetime | None = None,
    title: str | None = None,
) -> dict:
    ws = None
    if status is not None:
        ws = {"status": status, "completed_at": completed_at}
    return {
        "repo": repo,
        "org": org,
        "title": title or f"PR {number}",
        "url": f"https://example.test/{org}/{repo}/pull/{number}",
        "author": "logfox-agent",
        "merged_age": "1h",
        "merged_at": merged_at.isoformat(),
        "branch": f"branch-{number}",
        "workflow_status": ws,
        "failures": [{"workflow": "release"}] if status == "failure" else [],
    }


class BuildDeploymentsSupersedeTests(unittest.TestCase):
    def test_older_failure_hidden_when_newer_ship_succeeded_on_same_repo(self):
        now = datetime.now(timezone.utc)
        older_fail = _merged_pr(
            number=1,
            repo="castellan",
            merged_at=now - timedelta(hours=10),
            status="failure",
        )
        newer_ok = _merged_pr(
            number=2,
            repo="castellan",
            merged_at=now - timedelta(hours=1),
            status="success",
            completed_at=now - timedelta(minutes=5),
        )
        shown = mod.build_deployments([older_fail, newer_ok], {})
        self.assertEqual([d["url"] for d in shown], [newer_ok["url"]])
        self.assertEqual(shown[0]["deploy"], "success")

    def test_failure_stays_when_no_later_success_on_same_repo(self):
        now = datetime.now(timezone.utc)
        fail = _merged_pr(
            number=3,
            repo="castellan",
            merged_at=now - timedelta(hours=2),
            status="failure",
        )
        shown = mod.build_deployments([fail], {})
        self.assertEqual([d["url"] for d in shown], [fail["url"]])
        self.assertEqual(shown[0]["deploy"], "failure")

    def test_failure_stays_when_later_success_is_on_different_repo(self):
        now = datetime.now(timezone.utc)
        fail = _merged_pr(
            number=4,
            repo="castellan",
            merged_at=now - timedelta(hours=2),
            status="failure",
        )
        other_ok = _merged_pr(
            number=5,
            repo="server",
            merged_at=now - timedelta(minutes=30),
            status="success",
            completed_at=now - timedelta(minutes=5),
        )
        shown = mod.build_deployments([fail, other_ok], {})
        urls = {d["url"] for d in shown}
        self.assertIn(fail["url"], urls)
        self.assertIn(other_ok["url"], urls)

    def test_only_newest_failure_shown_per_repo(self):
        now = datetime.now(timezone.utc)
        older = _merged_pr(
            number=6,
            repo="site",
            merged_at=now - timedelta(hours=3),
            status="failure",
        )
        newer = _merged_pr(
            number=7,
            repo="site",
            merged_at=now - timedelta(hours=1),
            status="failure",
        )
        shown = mod.build_deployments([older, newer], {})
        self.assertEqual([d["url"] for d in shown], [newer["url"]])
        self.assertEqual(shown[0]["deploy"], "failure")

    def test_newest_failure_kept_per_repo_independently(self):
        now = datetime.now(timezone.utc)
        site_old = _merged_pr(
            number=14,
            repo="site",
            merged_at=now - timedelta(hours=3),
            status="failure",
        )
        site_new = _merged_pr(
            number=15,
            repo="site",
            merged_at=now - timedelta(hours=1),
            status="failure",
        )
        server_fail = _merged_pr(
            number=16,
            repo="server",
            merged_at=now - timedelta(hours=2),
            status="failure",
        )
        shown = mod.build_deployments([site_old, site_new, server_fail], {})
        self.assertEqual(
            {d["url"] for d in shown},
            {site_new["url"], server_fail["url"]},
        )

    def test_cached_older_failure_dropped_when_newer_failure_exists(self):
        now = datetime.now(timezone.utc)
        cached_old = _merged_pr(
            number=17,
            repo="site",
            merged_at=now - timedelta(hours=30),
            status="failure",
        )
        newer = _merged_pr(
            number=18,
            repo="site",
            merged_at=now - timedelta(hours=1),
            status="failure",
        )
        failed_cache = {cached_old["url"]: {"pr": cached_old}}
        shown = mod.build_deployments([newer], failed_cache)
        self.assertEqual([d["url"] for d in shown], [newer["url"]])
        self.assertNotIn(cached_old["url"], failed_cache)

    def test_cached_failure_cleared_when_later_success_appears(self):
        now = datetime.now(timezone.utc)
        cached_fail = _merged_pr(
            number=8,
            repo="infra",
            merged_at=now - timedelta(hours=30),
            status="failure",
        )
        newer_ok = _merged_pr(
            number=9,
            repo="infra",
            merged_at=now - timedelta(minutes=40),
            status="success",
            completed_at=now - timedelta(minutes=5),
        )
        failed_cache = {cached_fail["url"]: {"pr": cached_fail}}
        shown = mod.build_deployments([newer_ok], failed_cache)
        self.assertEqual([d["url"] for d in shown], [newer_ok["url"]])
        self.assertNotIn(cached_fail["url"], failed_cache)

    def test_faded_success_still_supersedes_older_failure(self):
        """Success outside the fade window is not listed, but still clears older failures."""
        now = datetime.now(timezone.utc)
        older_fail = _merged_pr(
            number=10,
            repo="autorel",
            merged_at=now - timedelta(hours=5),
            status="failure",
        )
        faded_ok = _merged_pr(
            number=11,
            repo="autorel",
            merged_at=now - timedelta(hours=2),
            status="success",
            completed_at=now - timedelta(hours=2),
        )
        shown = mod.build_deployments([older_fail, faded_ok], {})
        self.assertEqual(shown, [])

    def test_older_prs_late_success_does_not_hide_newer_failure(self):
        """Overlapping merges: older PR ships late; newer merge that failed must stay."""
        now = datetime.now(timezone.utc)
        older_ok = _merged_pr(
            number=12,
            repo="server",
            merged_at=now - timedelta(hours=2),
            status="success",
            completed_at=now - timedelta(minutes=5),
        )
        newer_fail = _merged_pr(
            number=13,
            repo="server",
            merged_at=now - timedelta(hours=1),
            status="failure",
        )
        shown = mod.build_deployments([older_ok, newer_fail], {})
        urls = {d["url"] for d in shown}
        self.assertIn(newer_fail["url"], urls)
        self.assertIn(older_ok["url"], urls)


if __name__ == "__main__":
    unittest.main()
