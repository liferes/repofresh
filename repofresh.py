#!/usr/bin/env python3
"""repofresh - audit your GitHub repos for the things visitors notice.

Zero dependencies; standard library only, and the GitHub CLI for the API.

    repofresh                     every repo you own
    repofresh liferes/envcheck    one repo
    repofresh --json              machine-readable
    repofresh --fix               only the fix lines
    repofresh --no-links          skip external link checks (fast, offline-ish)
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

__version__ = "1.1.1"

GH_FALLBACKS = [
    r"C:\Program Files\GitHub CLI\gh.exe",
    "/opt/homebrew/bin/gh",
    "/usr/local/bin/gh",
    "/usr/bin/gh",
]
UA = f"repofresh/{__version__} (+https://github.com/liferes/repofresh)"
MAX_LINKS = 30
LINK_TIMEOUT = 6
STALE_DAYS = 180
BIG_FILE = 1_000_000

LEVEL_ORDER = {"ok": 0, "note": 1, "warn": 2, "fail": 3}

MD_LINK = re.compile(
    r"!?\[[^\]]*\]\(\s*(?:<([^>\n]+)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+\"[^\"]*\")?\s*\)"
)
BARE_URL = re.compile(r"https?://[^\s<>)\"']+")
FENCED_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
INLINE_CODE = re.compile(r"`[^`\n]*`")


# --------------------------------------------------------------------- helpers

def finding(level: str, message: str, fix: str | None = None, kind: str = "check") -> dict:
    return {"level": level, "message": message, "fix": fix, "kind": kind}


def worst(findings: list[dict]) -> str:
    status = "ok"
    for item in findings:
        if LEVEL_ORDER[item["level"]] > LEVEL_ORDER[status]:
            status = item["level"]
    return status


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def days_since(value: str | None, now: datetime | None = None) -> int | None:
    moment = parse_time(value)
    if not moment:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, (now - moment).days)


# --------------------------------------------------------------------- gh api

class GhError(RuntimeError):
    pass


def gh_path() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    for candidate in GH_FALLBACKS:
        if os.path.isfile(candidate):
            return candidate
    return None


def api(path: str, allow_404: bool = False, gh: str | None = None):
    command = [gh or "gh", "api", path]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
        )
    except FileNotFoundError:
        raise GhError("gh is not installed - https://cli.github.com")
    except subprocess.TimeoutExpired:
        raise GhError(f"gh api {path} timed out")

    if result.returncode != 0:
        if allow_404 and "HTTP 404" in result.stderr:
            return None
        lines = (result.stderr or result.stdout).strip().splitlines()
        raise GhError(lines[-1] if lines else f"gh api {path} failed")

    if not result.stdout.strip():
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise GhError(f"gh api {path} returned something that is not JSON")


# --------------------------------------------------------------------- checks

def check_metadata(repo: dict) -> list[dict]:
    findings = []
    if not (repo.get("description") or "").strip():
        findings.append(
            finding("warn", "no description", 'gh repo edit --description "..."', "meta")
        )
    topics = repo.get("topics") or []
    if len(topics) < 3:
        label = "no topics" if not topics else f"{len(topics)} topic(s)"
        findings.append(finding("warn", label, "gh repo edit --add-topic ...", "meta"))
    if not repo.get("license"):
        findings.append(finding("warn", "no license", "add a LICENSE file", "meta"))
    return findings


def check_readme(readme: dict | None) -> list[dict]:
    if not readme:
        return [finding("fail", "no README", "add a README.md", "readme")]
    size = readme.get("size") or 0
    if size < 500:
        return [finding("warn", f"README is only {size} bytes", None, "readme")]
    return [finding("ok", "README", None, "readme")]


def readme_text(readme: dict | None) -> str:
    if not readme:
        return ""
    content = readme.get("content") or ""
    try:
        return base64.b64decode(content).decode("utf-8", "replace")
    except Exception:
        return ""


def strip_code(text: str) -> str:
    """Blank out fenced, indented, and inline code so examples are not link-checked."""
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    in_indented = False
    prev_blank = True

    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        nl = line[len(body) :]

        if fence_char is not None:
            close_pat = rf"^ {{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$"
            if re.match(close_pat, body):
                fence_char = None
                fence_len = 0
            out.append(nl)
            prev_blank = False
            continue

        open_m = FENCED_OPEN.match(body)
        if open_m:
            marker = open_m.group(1)
            info = open_m.group(2)
            if marker[0] == "~" or "`" not in info:
                fence_char = marker[0]
                fence_len = len(marker)
                in_indented = False
                prev_blank = False
                out.append(nl)
                continue

        if body.strip() == "":
            prev_blank = True
            out.append(line)
            continue

        if (body.startswith("    ") or body.startswith("\t")) and (prev_blank or in_indented):
            in_indented = True
            prev_blank = False
            out.append(nl)
            continue

        in_indented = False
        prev_blank = False
        cleaned = INLINE_CODE.sub(lambda match: " " * len(match.group(0)), body)
        out.append(cleaned + nl)

    return "".join(out)


def _blank_preserving_newlines(match: re.Match) -> str:
    return "".join("\n" if ch == "\n" else " " for ch in match.group(0))


def _trim_bare_url(raw: str) -> str:
    url = raw.rstrip(".,;:!*_~")
    while url.endswith(")") and url.count(")") > url.count("("):
        url = url[:-1]
    return url


def extract_links(text: str) -> list[dict]:
    """Markdown links plus bare URLs, first occurrence, with line numbers.

    URLs inside code blocks or backticks are examples, not links, so they are
    removed before scanning. Line numbers stay correct because the blanked
    blocks keep their newlines.
    """
    text = strip_code(text)
    hits: list[tuple[int, str]] = []
    for match in MD_LINK.finditer(text):
        raw_url = (match.group(1) or match.group(2) or "").strip()
        if raw_url:
            hits.append((match.start(), raw_url))

    bare_source = MD_LINK.sub(_blank_preserving_newlines, text)
    for match in BARE_URL.finditer(bare_source):
        url = _trim_bare_url(match.group(0))
        if url:
            hits.append((match.start(), url))

    seen: dict[str, int] = {}
    for start, url in sorted(hits):
        if url not in seen:
            seen[url] = text.count("\n", 0, start) + 1
    return [{"url": url, "line": line} for url, line in seen.items()]


def is_relative(url: str) -> bool:
    return not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", url, re.I)


def relative_exists(url: str, paths: set[str], base: str = "") -> bool:
    """True when the link points at a file in the tree.

    `base` is the folder the README lives in, so links inside .github/README.md
    or docs/README.md resolve from there. A link starting with / is always
    repo-root relative.
    """
    raw = url.split("#", 1)[0].split("?", 1)[0]
    if not raw:
        return True  # pure anchor
    raw = urllib.parse.unquote(raw).replace("\\", "/")
    if raw.startswith("/"):
        raw = raw.lstrip("/")
    elif base:
        raw = posixpath.join(base, raw)
    if not raw:
        return True
    norm = posixpath.normpath(raw)
    if norm in ("", ".") or norm == ".." or norm.startswith("../"):
        return False
    return norm in paths


def fetch_status(url: str) -> int | None:
    def once(method: str) -> int | None:
        request = urllib.request.Request(url, method=method, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(request, timeout=LINK_TIMEOUT) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code
        except Exception:
            return None

    status = once("HEAD")
    if status != 429 and (status is None or status >= 400):
        status = once("GET")
    return status


def check_links(
    links: list[dict],
    paths: set[str],
    external: bool = True,
    fetcher=fetch_status,
    base: str = "",
    paths_complete: bool = True,
) -> list[dict]:
    findings = []
    relative = []
    absolute = []

    for link in links:
        url = link["url"]
        lowered = url.lower()
        if url.startswith("#") or lowered.startswith(("mailto:", "tel:", "data:")):
            continue
        if is_relative(url):
            if url.split("#", 1)[0].split("?", 1)[0]:
                relative.append(link)
        else:
            absolute.append(link)

    if relative and not paths_complete:
        findings.append(
            finding(
                "note",
                "relative links not checked - GitHub truncated the file list",
                None,
                "link",
            )
        )
        relative = []

    for link in relative[:MAX_LINKS]:
        if not relative_exists(link["url"], paths, base):
            findings.append(
                finding(
                    "warn",
                    f'README line {link["line"]}: missing relative link {link["url"]}',
                    "fix the path or add the file",
                    "link",
                )
            )

    if not external:
        return findings

    checked = absolute[:MAX_LINKS]
    if checked:
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(lambda item: fetcher(item["url"]), checked))
    else:
        statuses = []

    for link, status in zip(checked, statuses):
        if status is None:
            findings.append(
                finding(
                    "warn",
                    f'README line {link["line"]}: link unreachable {link["url"]}',
                    "check the URL or the connection",
                    "link",
                )
            )
        elif status in (404, 410):
            findings.append(
                finding(
                    "warn",
                    f'README line {link["line"]}: dead link {link["url"]} ({status})',
                    "update or remove the link",
                    "link",
                )
            )
        elif status == 429:
            findings.append(
                finding(
                    "note",
                    f'README line {link["line"]}: rate limited, not checked {link["url"]}',
                    None,
                    "link",
                )
            )
    return findings


def check_ci(workflows: list | None, runs: list[dict]) -> list[dict]:
    if not workflows:
        return [finding("warn", "no CI workflow", "add .github/workflows/ci.yml", "ci")]
    if not runs:
        return [finding("warn", "CI workflow has never run", None, "ci")]

    latest = runs[0]
    conclusion = latest.get("conclusion")
    state = latest.get("status")
    url = latest.get("html_url")

    if conclusion == "success":
        return [finding("ok", "CI green", None, "ci")]
    if conclusion in ("failure", "timed_out", "action_required"):
        return [finding("fail", f"CI failing ({conclusion})", url, "ci")]
    if conclusion == "cancelled":
        return [finding("note", "CI cancelled", url, "ci")]
    if state in ("in_progress", "queued", "waiting", "pending"):
        return [finding("note", f"CI {state}", url, "ci")]
    return [finding("note", f"CI {conclusion or state or 'unknown'}", url, "ci")]


def check_release(release: dict | None, pushed_at: str | None) -> list[dict]:
    if not release:
        return [finding("note", "no releases", "gh release create v1.0.0", "release")]
    tag = release.get("tag_name") or "?"
    age = days_since(release.get("published_at"))
    pushed = days_since(pushed_at)
    if age is not None and age > STALE_DAYS and (pushed is None or pushed < age):
        return [
            finding(
                "warn",
                f"no release since {tag} ({age} days)",
                "cut a release",
                "release",
            )
        ]
    return [finding("ok", f"release {tag}", None, "release")]


def check_activity(pushed_at: str | None) -> list[dict]:
    age = days_since(pushed_at)
    if age is not None and age > STALE_DAYS:
        return [finding("warn", f"last push {age} days ago", None, "activity")]
    return []


def check_big_files(tree: dict | None) -> list[dict]:
    if not tree:
        return []
    blobs = [
        entry
        for entry in tree.get("tree", [])
        if entry.get("type") == "blob" and (entry.get("size") or 0) > BIG_FILE
    ]
    blobs.sort(key=lambda entry: entry["size"], reverse=True)

    findings = []
    for entry in blobs[:3]:
        findings.append(
            finding(
                "warn",
                f'{entry["path"]} is {entry["size"] / 1_048_576:.1f} MB',
                "move it out of the repo",
                "size",
            )
        )
    if len(blobs) > 3:
        findings.append(finding("note", f"{len(blobs) - 3} more files over 1 MB", None, "size"))
    if tree.get("truncated"):
        findings.append(finding("note", "file list truncated by GitHub", None, "size"))
    return findings


# --------------------------------------------------------------------- audit

def _summary_parts(repo: dict, findings: list[dict]) -> tuple[int, str, str]:
    by_kind = {item["kind"]: item for item in findings}
    ci = by_kind.get("ci")
    release = by_kind.get("release")
    ci_text = "no CI" if not ci else ci["message"]
    release_text = "no release" if not release else release["message"]
    topics = len(repo.get("topics") or [])
    return topics, ci_text, release_text


def summary_line(repo: dict, findings: list[dict], ci_width: int = 14) -> str:
    topics, ci_text, release_text = _summary_parts(repo, findings)
    return f"{topics:>2} topics   {ci_text:<{ci_width}}   {release_text}"


def audit_repo(repo: dict, check_external: bool = True, gh: str | None = None) -> dict:
    full = repo["full_name"]
    branch = repo.get("default_branch") or "main"

    findings = check_metadata(repo)

    readme = api(f"repos/{full}/readme", allow_404=True, gh=gh)
    findings += check_readme(readme)

    quoted_branch = urllib.parse.quote(branch, safe="")
    tree = api(f"repos/{full}/git/trees/{quoted_branch}?recursive=1", allow_404=True, gh=gh)
    findings += check_big_files(tree)

    if readme:
        text = readme_text(readme)
        paths = {entry["path"] for entry in (tree or {}).get("tree", [])}
        findings += check_links(
            extract_links(text),
            paths,
            external=check_external,
            base=posixpath.dirname(readme.get("path") or ""),
            paths_complete=not (tree or {}).get("truncated"),
        )

    workflows = api(f"repos/{full}/contents/.github/workflows", allow_404=True, gh=gh)
    runs = api(f"repos/{full}/actions/runs?per_page=1", allow_404=True, gh=gh)
    findings += check_ci(workflows, (runs or {}).get("workflow_runs") or [])

    release = api(f"repos/{full}/releases/latest", allow_404=True, gh=gh)
    findings += check_release(release, repo.get("pushed_at"))
    findings += check_activity(repo.get("pushed_at"))

    topics, ci_text, release_text = _summary_parts(repo, findings)
    return {
        "repo": full,
        "name": full.split("/")[-1],
        "description": repo.get("description") or "",
        "topics": topics,
        "status": worst(findings),
        "summary": summary_line(repo, findings),
        "summary_parts": {"topics": topics, "ci": ci_text, "release": release_text},
        "findings": findings,
    }


# --------------------------------------------------------------------- render

def render(report: dict) -> str:
    repos = report["repos"]
    width = max((len(item["name"]) for item in repos), default=4)
    ci_width = max(
        (len(item["summary_parts"]["ci"]) for item in repos if isinstance(item.get("summary_parts"), dict)),
        default=14,
    )
    ci_width = max(14, ci_width)
    lines = [f"repofresh {__version__}", f"{len(repos)} repos", ""]

    for item in repos:
        status = item["status"].upper()
        parts = item.get("summary_parts")
        if isinstance(parts, dict):
            summary = f'{parts["topics"]:>2} topics   {parts["ci"]:<{ci_width}}   {parts["release"]}'
        else:
            summary = item["summary"]
        lines.append(f'  {item["name"].ljust(width)}  {status.ljust(4)}  {summary}')

    problems = [item for item in repos if item["status"] in ("warn", "fail")]
    if problems:
        lines.append("")
        for item in problems:
            lines.append(f'  {item["name"]}')
            for entry in item["findings"]:
                if entry["level"] in ("warn", "fail"):
                    lines.append(f'    {entry["level"].upper():4}  {entry["message"]}')
                    if entry.get("fix"):
                        lines.append(f'          fix: {entry["fix"]}')
            lines.append("")

    warns = sum(1 for item in repos for entry in item["findings"] if entry["level"] == "warn")
    fails = sum(1 for item in repos for entry in item["findings"] if entry["level"] == "fail")
    if not warns and not fails:
        lines.append("  all clean")
    else:
        lines.append(f"  {warns} warning(s), {fails} failure(s)")
    return "\n".join(lines).rstrip()


def render_fixes(report: dict) -> str:
    lines = []
    for item in report["repos"]:
        for entry in item["findings"]:
            if entry["level"] in ("warn", "fail"):
                lines.append(f'{item["name"]}: {entry["message"]}')
                if entry.get("fix"):
                    lines.append(f'  {entry["fix"]}')
    return "\n".join(lines) if lines else "nothing to fix"


# --------------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="repofresh",
        description="Audit your GitHub repos for the things visitors notice.",
    )
    parser.add_argument("repos", nargs="*", help="owner/repo, or empty for all your repos")
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    parser.add_argument("--fix", action="store_true", help="print only the fix lines")
    parser.add_argument("--no-links", action="store_true", help="skip external link checks")
    parser.add_argument("--limit", type=int, default=30, help="most repos to audit (default 30)")
    parser.add_argument("--version", action="version", version=f"repofresh {__version__}")
    args = parser.parse_args(argv)

    gh = gh_path()
    if not gh:
        print(
            "repofresh needs the GitHub CLI.\n"
            "  install: https://cli.github.com\n"
            "  then:    gh auth login",
            file=sys.stderr,
        )
        return 2

    try:
        me = api("user", gh=gh)
        if not me or not me.get("login"):
            print("repofresh: gh is not logged in. run: gh auth login", file=sys.stderr)
            return 2
        login = me["login"]
        broken: list[tuple[str, str]] = []
        if args.repos:
            repos = []
            for full in args.repos:
                try:
                    repos.append(api(f"repos/{full}", gh=gh))
                except GhError as error:
                    broken.append((full, str(error)))
        else:
            repos = api(
                f"user/repos?per_page=100&affiliation=owner&sort=pushed",
                gh=gh,
            )
            repos = [
                repo
                for repo in repos
                if repo.get("owner", {}).get("login") == login
                and not repo.get("fork")
                and not repo.get("archived")
            ][: args.limit]
    except GhError as error:
        print(f"repofresh: {error}", file=sys.stderr)
        return 2

    report = {"login": login, "repos": []}

    def one(repo: dict) -> dict:
        try:
            return audit_repo(repo, check_external=not args.no_links, gh=gh)
        except GhError as error:
            name = repo.get("full_name") or repo.get("name") or "?"
            return {
                "repo": name,
                "name": name.split("/")[-1],
                "description": repo.get("description") or "",
                "topics": 0,
                "status": "fail",
                "summary": "could not be read",
                "findings": [finding("fail", str(error), "check the name and your access", "api")],
            }

    if repos:
        with ThreadPoolExecutor(max_workers=4) as pool:
            report["repos"] = list(pool.map(one, repos))

    for full, message in broken:
        report["repos"].append(
            {
                "repo": full,
                "name": full.split("/")[-1],
                "description": "",
                "topics": 0,
                "status": "fail",
                "summary": "could not be read",
                "findings": [finding("fail", message, "check the name and your access", "api")],
            }
        )

    if args.json:
        print(json.dumps(report, indent=2))
    elif args.fix:
        print(render_fixes(report))
    else:
        print(render(report))

    return 1 if any(item["status"] in ("warn", "fail") for item in report["repos"]) else 0


if __name__ == "__main__":
    sys.exit(main())
