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

    def test_parentheses_in_markdown_link_and_emphasis_on_bare_url(self):
        text = "See [Foo](https://en.wikipedia.org/wiki/Foo_(bar)) and **https://example.com/x**!"
        urls = [l["url"] for l in repofresh.extract_links(text)]
        self.assertEqual(urls, ["https://en.wikipedia.org/wiki/Foo_(bar)", "https://example.com/x"])

    def test_angle_bracket_link_with_a_space_is_extracted(self):
        text = "[doc](<docs/My File.md>)"
        self.assertEqual([l["url"] for l in repofresh.extract_links(text)], ["docs/My File.md"])

    def test_unclosed_fence_and_indented_code_block_are_skipped(self):
        indented = "Intro:\n\n    curl https://example.com/indented\n\nAfter\n"
        self.assertEqual(repofresh.extract_links(indented), [])
        unclosed = "```bash\nhttps://example.com/unclosed\n"
        self.assertEqual(repofresh.extract_links(unclosed), [])


class TestRelative(unittest.TestCase):
    def test_relative_detection(self):
        self.assertTrue(repofresh.is_relative("docs/x.md"))
        self.assertFalse(repofresh.is_relative("https://example.com"))
        self.assertFalse(repofresh.is_relative("//example.com/x"))

    def test_anchor_and_query_are_ignored(self):
        paths = {"docs/x.md", "README.md"}
        self.assertTrue(repofresh.relative_exists("docs/x.md#section", paths))
        self.assertTrue(repofresh.relative_exists("./docs/x.md?raw=1", paths))
        self.assertTrue(repofresh.relative_exists("#top", paths))
        self.assertFalse(repofresh.relative_exists("docs/gone.md", paths))
        self.assertFalse(repofresh.relative_exists("../README.md", paths))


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

    def test_summary_columns_stay_aligned_for_long_ci_status(self):
        report = {
            "login": "liferes",
            "repos": [
                {
                    "repo": "liferes/a",
                    "name": "alpha",
                    "description": "",
                    "topics": 4,
                    "status": "fail",
                    "summary": "",
                    "summary_parts": {"topics": 4, "ci": "CI failing (failure)", "release": "no release"},
                    "findings": [finding("fail", "CI failing (failure)", None, "ci")],
                },
                {
                    "repo": "liferes/b",
                    "name": "beta",
                    "description": "",
                    "topics": 5,
                    "status": "ok",
                    "summary": "",
                    "summary_parts": {"topics": 5, "ci": "CI green", "release": "no release"},
                    "findings": [finding("ok", "CI green", None, "ci")],
                },
            ],
        }
        lines = [l for l in repofresh.render(report).splitlines() if "topics" in l]
        self.assertEqual(lines[0].index("no release"), lines[1].index("no release"))


class TestNetworkAndBranchFixes(unittest.TestCase):
    def test_fetch_status_retries_get_on_head_404(self):
        import io
        import urllib.error
        from unittest import mock

        class FakeResp:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        calls = []

        def fake_urlopen(req, timeout=6):
            calls.append(req.get_method())
            if req.get_method() == "HEAD":
                raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO())
            return FakeResp()

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            self.assertEqual(repofresh.fetch_status("https://example.com/ok"), 200)
        self.assertEqual(calls, ["HEAD", "GET"])

    def test_audit_repo_encodes_branch_with_slash(self):
        import base64
        from unittest import mock

        seen_paths = []

        def fake_api(path, allow_404=False, gh=None):
            seen_paths.append(path)
            if path.endswith("/readme"):
                return {"size": 600, "content": base64.b64encode(b"[doc](docs/a.md)\n").decode()}
            if "git/trees/" in path:
                return {"tree": [{"type": "blob", "path": "docs/a.md", "size": 10}]}
            return None

        repo = {"full_name": "liferes/x", "default_branch": "main/extra", "topics": ["a", "b", "c"], "license": {"spdx_id": "MIT"}, "description": "d"}
        with mock.patch.object(repofresh, "api", side_effect=fake_api):
            res = repofresh.audit_repo(repo, check_external=False)
        self.assertTrue(any("git/trees/main%2Fextra?recursive=1" in p for p in seen_paths))
        self.assertFalse(any("missing relative link" in f["message"] for f in res["findings"]))

    def test_relative_links_resolve_from_the_readme_folder(self):
        import base64
        from unittest import mock

        def fake_api(path, allow_404=False, gh=None):
            if path.endswith("/readme"):
                return {
                    "size": 600,
                    "path": "docs/README.md",
                    "content": base64.b64encode(b"[up](../foo.py)\n[here](sibling.md)\n").decode(),
                }
            if "git/trees/" in path:
                return {
                    "tree": [
                        {"type": "blob", "path": "foo.py", "size": 10},
                        {"type": "blob", "path": "docs/README.md", "size": 600},
                        {"type": "blob", "path": "docs/sibling.md", "size": 10},
                    ]
                }
            return None

        repo = {"full_name": "liferes/x", "default_branch": "main", "topics": ["a", "b", "c"], "license": {"spdx_id": "MIT"}, "description": "d"}
        with mock.patch.object(repofresh, "api", side_effect=fake_api):
            res = repofresh.audit_repo(repo, check_external=False)
        self.assertFalse(any("missing relative link" in f["message"] for f in res["findings"]))

    def test_truncated_tree_does_not_claim_missing_relative_links(self):
        import base64
        from unittest import mock

        def fake_api(path, allow_404=False, gh=None):
            if path.endswith("/readme"):
                return {
                    "size": 600,
                    "path": "README.md",
                    "content": base64.b64encode(b"[docs](docs/deep/a.md)\n").decode(),
                }
            if "git/trees/" in path:
                return {"tree": [{"type": "blob", "path": "README.md", "size": 600}], "truncated": True}
            return None

        repo = {"full_name": "liferes/big", "default_branch": "main", "topics": ["a", "b", "c"], "license": {"spdx_id": "MIT"}, "description": "d"}
        with mock.patch.object(repofresh, "api", side_effect=fake_api):
            res = repofresh.audit_repo(repo, check_external=False)
        self.assertFalse(any("missing relative link" in f["message"] for f in res["findings"]))
        self.assertTrue(any("truncated" in f["message"] for f in res["findings"]))

    def test_api_decodes_utf8_on_a_cp1252_machine(self):
        import locale
        import subprocess
        import sys
        from unittest import mock

        payload = '{"description":"\U0001F30D"}'.encode("utf-8")
        script = "import sys; sys.stdout.buffer.write(%r)" % payload
        real_run = subprocess.run

        def fake_run(command, **kwargs):
            return real_run([sys.executable, "-c", script], **kwargs)

        if hasattr(locale, "getencoding"):
            locale_patch = mock.patch.object(locale, "getencoding", return_value="cp1252")
        else:
            locale_patch = mock.patch.object(
                locale, "getpreferredencoding", return_value="cp1252"
            )

        with mock.patch.object(repofresh.subprocess, "run", side_effect=fake_run), locale_patch:
            data = repofresh.api("repos/x/y")
        self.assertEqual(data["description"], "\U0001F30D")


if __name__ == "__main__":
    unittest.main()
