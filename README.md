# repofresh

[![tests](https://github.com/liferes/repofresh/actions/workflows/ci.yml/badge.svg)](https://github.com/liferes/repofresh/actions/workflows/ci.yml)
![python](https://img.shields.io/badge/python-3.9%2B-blue)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Your repos are fine. They are just not finished. Missing topics, a dead link on
line 42, no release since last year, a 2 MB GIF in the tree. repofresh checks
every repo you own and prints the exact command that fixes each thing.

<img src="docs/demo.png" width="880" alt="repofresh reporting one repo with three warnings and the fix for each">

No install · no dependencies · uses the `gh` you already logged in with

## Run it

```bash
python repofresh.py
```

One repo:

```bash
python repofresh.py liferes/envcheck
```

No Python yet? The launcher checks, asks, and installs 3.12 for your user only:

```bat
repofresh.cmd
```

## What it checks

| Check | Warns when |
| --- | --- |
| Description | empty |
| Topics | fewer than 3 |
| License | missing |
| README | missing, or under 500 bytes |
| README links | relative file gone, external URL 404/410, or unreachable |
| CI | no workflow, never ran, or the last run failed |
| Release | none, or nothing cut in 180 days while commits keep coming |
| Activity | last push over 180 days ago |
| Big files | any file over 1 MB, worst three |

URLs inside code blocks and backticks are skipped. `everyagent https://github.com/owner/repo`
in a README is an example, not a link, and checking it only produces noise.

## Commands

| Command | What it does |
| --- | --- |
| `repofresh` | Every repo you own, newest push first |
| `repofresh owner/repo` | Just that one |
| `repofresh --fix` | Only the fix lines, nothing else |
| `repofresh --json` | Machine-readable report |
| `repofresh --no-links` | Skip external link checks (fast) |
| `repofresh --limit 10` | Audit at most 10 repos |

Exit code is `0` when everything is clean, `1` when there is anything to fix,
`2` when `gh` is missing or not logged in. That makes it usable as a scheduled
job: it goes red the day a link dies.

## What it looks like

```
repofresh 1.1.0
5 repos

  snapfind      WARN   0 topics   no CI workflow   no releases
  envcheck      OK     7 topics   CI green         release v1.0.0
  ocusage       NOTE   9 topics   CI green         no releases
  disk-cleaner  NOTE  12 topics   CI green         no releases
  everyagent    OK    14 topics   CI green         release v1.4.1

  snapfind
    WARN  no topics
          fix: gh repo edit --add-topic ...
    WARN  docs/demo.gif is 2.1 MB
          fix: move it out of the repo
    WARN  no CI workflow
          fix: add .github/workflows/ci.yml

  3 warning(s), 0 failure(s)
```

`NOTE` means "nothing to do, but here is a fact". `WARN` means "a visitor
notices this". `FAIL` means "the repo page is broken or unreadable".

## Requirements

Python 3.9 or newer, and the GitHub CLI:

```bash
gh auth login
```

`gh` is used for the API so you get your normal login, your private repos, and
no token to paste anywhere. repofresh never writes to your repos. It reads and
prints; every fix is a command you run yourself.

## Tests

```bash
python -m unittest -v
```

41 tests, standard library only, no network. The link checker takes an injected
fetcher, so 404 and rate-limit paths are tested without touching the internet.

See [CHANGELOG.md](CHANGELOG.md) for release notes.

## License

MIT
