#!/usr/bin/env python3
"""Tests for repofresh. Standard library only: python -m unittest -v"""

import unittest
from datetime import datetime, timedelta, timezone

import repofresh


def finding(level, message="x", fix=None, kind="check"):
    return {"level": level, "message": message, "fix": fix, "kind": kind}


class TestExtractLinks(unittest.TestCase):
    def test_markdown_and_bare_urls(self):
        text = "See [docs](https://example.com/a) and https://example.com/b"
        links = repofresh.extract_links(text)
        self.assertEqual([l["url"] for l in links], ["https://example.com/a", "https://example.com/b"])

    def test_duplicate_keeps_first_line(self):
        text = "https://example.com/a\n\n[again](https://example.com/a)"
        links = repofresh.extract_links(text)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0]["line"], 1)

    def test_fenced_code_block_is_skipped(self):
        text = "```bash\ntool https://github.com/owner/repo -y\n```\n"
        self.assertEqual(repofresh.extract_links(text), [])

    def test_inline_code_is_skipped(self):
        text = "Run `tool https://example.com/x` first."
        self.assertEqual(repofresh.extract_links(text), [])

    def test_line_numbers_survive_a_code_block(self):
        text = "```\nline\nline\n```\n[real](https://example.com/real)"
        links = repofresh.extract_links(text)
        self.assertEqual(links[0]["line"], 5)

    def test_image_links_are_checked(self):
        text = "![demo](docs/demo.png)"
        self.assertEqual(repofresh.extract_links(text)[0]["url"], "docs/demo.png")


class TestRelative(unittest.TestCase):
    def test_relative_detection(self):
        self.assertTrue(repofresh.is_relative("docs/x.md"))
        self.assertFalse(repofresh.is_relative("https://example.com"))
        self.assertFalse(repofresh.is_relative("//example.com/x"))

    def test_anchor_and_query_are_ignored(self):
        paths = {"docs/x.md"}
        self.assertTrue(repofresh.relative_exists("docs/x.md#section", paths))
        self.assertTrue(repofresh.relative_exists("./docs/x.md?raw=1", paths))
        self.assertTrue(repofresh.relative_exists("#top", paths))
        self.assertFalse(repofresh.relative_exists("docs/gone.md", paths))


class TestLinks(unittest.TestCase):
    def test_missing_relative_link_warns(self):
        links = [{"url": "docs/gone.md", "line": 7}]
        findings = repofresh.check_links(links, set(), external=False)
        self.assertEqual(findings[0]["level"], "warn")
        self.assertIn("line 7", findings[0]["message"])

    def test_dead_external_link_warns(self):
        links = [{"url": "https://example.com/dead", "line": 3}]
        findings = repofresh.check_links(links, set(), fetcher=lambda url: 404)
        self.assertEqual(findings[0]["level"], "warn")
        self.assertIn("404", findings[0]["message"])

    def test_unreachable_link_warns(self):
        links = [{"url": "https://example.com/x", "line": 1}]
        findings = repofresh.check_links(links, set(), fetcher=lambda url: None)
        self.assertEqual(findings[0]["level"], "warn")

    def test_rate_limit_is_a_note(self):
        links = [{"url": "https://example.com/x", "line": 1}]
        findings = repofresh.check_links(links, set(), fetcher=lambda url: 429)
        self.assertEqual(findings[0]["level"], "note")

    def test_healthy_link_is_silent(self):
        links = [{"url": "https://example.com/x", "line": 1}]
        findings = repofresh.check_links(links, set(), fetcher=lambda url: 200)
        self.assertEqual(findings, [])


class TestMetadata(unittest.TestCase):
    def test_missing_everything(self):
        findings = repofresh.check_metadata({})
        self.assertEqual(len(findings), 3)
        self.assertTrue(all(f["level"] == "warn" for f in findings))

    def test_clean_repo(self):
        repo = {"description": "x", "topics": ["a", "b", "c"], "license": {"spdx_id": "MIT"}}
        self.assertEqual(repofresh.check_metadata(repo), [])


class TestReadme(unittest.TestCase):
    def test_missing_readme_fails(self):
        self.assertEqual(repofresh.check_readme(None)[0]["level"], "fail")

    def test_tiny_readme_warns(self):
        self.assertEqual(repofresh.check_readme({"size": 13})[0]["level"], "warn")

    def test_normal_readme_ok(self):
        self.assertEqual(repofresh.check_readme({"size": 3000})[0]["level"], "ok")


class TestCi(unittest.TestCase):
    def test_no_workflow(self):
        self.assertEqual(repofresh.check_ci(None, [])[0]["level"], "warn")

    def test_never_ran(self):
        self.assertEqual(repofresh.check_ci([{"name": "ci.yml"}], [])[0]["level"], "warn")

    def test_success(self):
        runs = [{"conclusion": "success", "status": "completed"}]
        self.assertEqual(repofresh.check_ci([{"name": "ci.yml"}], runs)[0]["level"], "ok")

    def test_failure(self):
        runs = [{"conclusion": "failure", "status": "completed", "html_url": "https://x"}]
        self.assertEqual(repofresh.check_ci([{"name": "ci.yml"}], runs)[0]["level"], "fail")

    def test_in_progress(self):
        runs = [{"conclusion": None, "status": "in_progress"}]
        self.assertEqual(repofresh.check_ci([{"name": "ci.yml"}], runs)[0]["level"], "note")


class TestRelease(unittest.TestCase):
    def test_none_is_a_note(self):
        self.assertEqual(repofresh.check_release(None, None)[0]["level"], "note")

    def test_stale_release_warns(self):
        old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
        pushed = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        findings = repofresh.check_release({"tag_name": "v0.1", "published_at": old}, pushed)
        self.assertEqual(findings[0]["level"], "warn")

    def test_fresh_release_ok(self):
        now = datetime.now(timezone.utc).isoformat()
        findings = repofresh.check_release({"tag_name": "v1.0", "published_at": now}, now)
        self.assertEqual(findings[0]["level"], "ok")


class TestActivity(unittest.TestCase):
    def test_old_push_warns(self):
        old = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
        self.assertEqual(repofresh.check_activity(old)[0]["level"], "warn")

    def test_recent_push_is_silent(self):
        now = datetime.now(timezone.utc).isoformat()
        self.assertEqual(repofresh.check_activity(now), [])


class TestBigFiles(unittest.TestCase):
    def test_large_blob_warns(self):
        tree = {"tree": [{"type": "blob", "path": "docs/demo.gif", "size": 2_200_000}]}
        findings = repofresh.check_big_files(tree)
        self.assertEqual(findings[0]["level"], "warn")
        self.assertIn("2.1 MB", findings[0]["message"])

    def test_small_files_are_silent(self):
        tree = {"tree": [{"type": "blob", "path": "a.py", "size": 1000}]}
        self.assertEqual(repofresh.check_big_files(tree), [])

    def test_truncated_tree_notes(self):
        tree = {"tree": [], "truncated": True}
        self.assertEqual(repofresh.check_big_files(tree)[0]["level"], "note")


class TestWorst(unittest.TestCase):
    def test_worst_level_wins(self):
        self.assertEqual(repofresh.worst([finding("ok"), finding("warn"), finding("note")]), "warn")
        self.assertEqual(repofresh.worst([finding("fail"), finding("warn")]), "fail")
        self.assertEqual(repofresh.worst([]), "ok")


class TestRender(unittest.TestCase):
    def report(self, status="warn"):
        return {
            "login": "liferes",
            "repos": [
                {
                    "repo": "liferes/ocusage",
                    "name": "ocusage",
                    "description": "x",
                    "topics": 9,
                    "status": status,
                    "summary": "9 topics   CI green   no releases",
                    "findings": [
                        finding("warn", "dead link in README line 42", "update the link", "link"),
                        finding("ok", "CI green", None, "ci"),
                    ],
                }
            ],
        }

    def test_render_shows_status_and_fix(self):
        text = repofresh.render(self.report())
        self.assertIn("ocusage", text)
        self.assertIn("WARN", text)
        self.assertIn("dead link", text)
        self.assertIn("fix: update the link", text)

    def test_clean_report(self):
        report = self.report(status="ok")
        report["repos"][0]["findings"] = [finding("ok", "CI green", None, "ci")]
        text = repofresh.render(report)
        self.assertIn("all clean", text)

    def test_fix_mode_lists_only_fixes(self):
        text = repofresh.render_fixes(self.report())
        self.assertIn("ocusage: dead link", text)
        self.assertNotIn("CI green", text)

    def test_fix_mode_says_nothing_to_fix(self):
        report = self.report(status="ok")
        report["repos"][0]["findings"] = []
        self.assertEqual(repofresh.render_fixes(report), "nothing to fix")


if __name__ == "__main__":
    unittest.main()
