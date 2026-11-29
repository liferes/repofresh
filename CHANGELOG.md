# Changelog

## 1.1.1 (2026-11-29)

- Relative README links resolve from the README's own folder, so `docs/README.md` linking `../foo.py` no longer warns about a missing file.
- A truncated tree listing produces a note instead of "missing relative link" warnings for files it did not list.
- `<angle bracket>` link targets may contain spaces (`[doc](<docs/My File.md>)`), which CommonMark allows.
- `gh` output is decoded as UTF-8. On a cp1252 Windows machine an emoji in a repo description raised `UnicodeDecodeError` and killed the run.

## 1.1.0

- URL-encoded default branch names in `repos/{owner}/{repo}/git/trees/{branch}` requests so branches containing `/` (such as `main/extra`) no longer 404 or silently skip link and large-file checks.
- Retried external link checks with `GET` whenever `HEAD` fails (`None` or HTTP `>= 400`, except `429` rate limits) instead of reporting false 404 dead links.
- Supported balanced inner parentheses in Markdown links like `[Foo](.../Foo_(bar))` and blanked Markdown links before scanning bare URLs.
- Fixed `relative_exists()` with `posixpath.normpath` so escaping relative paths like `../README.md` are properly flagged as missing.
- Trimmed trailing Markdown emphasis and unmatched punctuation (`**https://example.com/x**`) from extracted bare URLs.
- Replaced the fenced-code regex in `strip_code()` with a line scanner that also strips unclosed code fences through EOF and 4-space/tab indented code blocks while keeping line numbers intact.
- Dynamically aligned the CI column in `render()` so long CI statuses (`CI failing (failure)`) keep release columns aligned.

## 1.0.0

- Initial release.
