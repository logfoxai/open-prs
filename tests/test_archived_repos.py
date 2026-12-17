"""Open and merged PR lists omit archived repositories."""

from __future__ import annotations

import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_loader = SourceFileLoader("open_prs_archived", str(ROOT / "open-prs"))
_spec = spec_from_loader(_loader.name, _loader)
assert _spec is not None
mod = module_from_spec(_spec)
_loader.exec_module(mod)


def _repo(name: str, archived: bool) -> dict:
    return {"name": name, "isArchived": archived, "owner": {"login": "logfoxai"}}


def _open_node(name: str, archived: bool) -> dict:
    return {
        "title": f"{name} change",
        "url": f"https://example.test/{name}/1",
        "number": 1,
        "mergeable": "MERGEABLE",
        "headRefName": "branch",
        "author": {"login": "dev"},
        "createdAt": "2026-08-20T19:00:00Z",
        "repository": _repo(name, archived),
        "commits": {
            "nodes": [{
                "commit": {
                    "statusCheckRollup": {"state": "SUCCESS"},
                    "checkSuites": {"nodes": []},
                },
            }],
        },
    }


def _merged_node(name: str, archived: bool) -> dict:
    return {
        "title": f"{name} change",
        "url": f"https://example.test/{name}/2",
        "number": 2,
        "headRefName": "branch",
        "author": {"login": "dev"},
        "mergedAt": "2026-08-20T19:00:00Z",
        "mergeCommit": {"checkSuites": {"nodes": []}},
        "repository": _repo(name, archived),
    }


class SearchExcludesArchivedReposTests(unittest.TestCase):
    def test_open_and_merged_searches_exclude_archived_repos(self):
        query = mod.GRAPHQL_QUERY
        open_search, merged_search = query.split("merged:", 1)
        self.assertIn("archived:false", open_search)
        self.assertIn("archived:false", merged_search)


class ParseDropsArchivedReposTests(unittest.TestCase):
    def test_open_prs_drop_archived_repos(self):
        prs = mod._parse_open_nodes([
            _open_node("app", False),
            _open_node("issue-worker", True),
        ])
        self.assertEqual([pr["repo"] for pr in prs], ["app"])

    def test_merged_prs_drop_archived_repos(self):
        prs = mod._parse_merged_nodes([
            _merged_node("app", False),
            _merged_node("ingest-worker", True),
        ])
        self.assertEqual([pr["repo"] for pr in prs], ["app"])


if __name__ == "__main__":
    unittest.main()
