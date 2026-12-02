# Code Review Agent

An AI agent that reviews GitHub pull requests. Three reviewer subagents read the diff in parallel, a verification pass filters out weak or wrong comments, and the survivors are posted as inline review comments on the pull request.

```
pull request opened
      │
      ▼
GitHub Actions ──► fetch diff (GitHub API) ──► parse, number new lines
                                                     │
                     ┌───────────────────────────────┼───────────────────────────────┐
                     ▼                               ▼                               ▼
          correctness reviewer           readability reviewer           test coverage reviewer
                     └───────────────────────────────┼───────────────────────────────┘
                                                     ▼
                     verification: grounded to a changed line → confidence ≥ 0.6
                     → merge duplicates → skeptical second opinion → max 15 comments
                                                     │
                                                     ▼
                              one review with inline comments + summary
```

## How it is built

| Piece | File |
|---|---|
| Reviewer subagents (Claude Code format) | `.claude/agents/*.md` |
| Shared review rules and JSON output format (Claude Code skill) | `.claude/skills/review-conventions/SKILL.md` |
| Local review command for Claude Code | `.claude/commands/review-pr.md` (`/review-pr 12`) |
| Diff parsing and line numbering | `review_agent/diff_parser.py` |
| GitHub API client with retries | `review_agent/github_client.py` |
| Parallel reviewer runs | `review_agent/reviewers.py` |
| Verification pass | `review_agent/verifier.py` |
| CLI and run logging | `review_agent/cli.py` |
| CI review on every pull request | `.github/workflows/code-review.yml` |
| Tests in CI | `.github/workflows/tests.yml` |
| Seeded bug benchmark | `eval/` |

The same Markdown files define the subagents for both uses: Claude Code reads them when you run `/review-pr` locally, and the Python agent loads them as system prompts in CI. Change a reviewer's instructions in one place and both follow.

## Models

The agent runs on any of three providers, chosen by which key is set (or `LLM_PROVIDER`):

| Provider | Setup | Cost |
|---|---|---|
| Gemini | `GEMINI_API_KEY` from Google AI Studio | free tier (rate limited; the client throttles and retries) |
| Claude | `ANTHROPIC_API_KEY` | paid per use |
| Local | `LLM_PROVIDER=ollama`, run `ollama run llama3.1` | free, runs on your machine |

## Setup

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
```

### Run it on a pull request from your machine

```bash
export GEMINI_API_KEY=...             # or ANTHROPIC_API_KEY
export GITHUB_TOKEN=ghp_...              # a token with pull request read/write on the repo
python -m review_agent --repo owner/name --pr 12 --dry-run   # print only
python -m review_agent --repo owner/name --pr 12             # post the review
```

Review a local diff without GitHub: `git diff main > change.diff && python -m review_agent --diff-file change.diff`

### Run it automatically on every pull request

1. Push this repository to GitHub.
2. In the repository: **Settings → Secrets and variables → Actions → New repository secret**, named `GEMINI_API_KEY` (free) or `ANTHROPIC_API_KEY`.
3. Open a pull request. The **AI code review** workflow posts its review, and each run's log is attached to the workflow run as an artifact.

`GITHUB_TOKEN` is provided by Actions automatically. Pull requests from forks are skipped because GitHub does not give them access to secrets.

### Use it inside Claude Code

Open the repository in Claude Code and run `/review-pr 12`. Claude delegates the diff to the three subagents, checks each finding, and reports back without posting anything.

## Options

| Flag | Default | Meaning |
|---|---|---|
| `--min-confidence` | 0.6 | drop findings the reviewer was less sure about |
| `--max-comments` | 15 | cap on comments per review, most severe first |
| `--no-verify` | off | skip the second opinion model call |
| `--provider` | from env | `anthropic`, `gemini` or `ollama` |
| `--model` | provider default | or set `REVIEW_MODEL` |
| `--log-file` | none | append a JSON line per run: findings raised, dropped (and why), time per reviewer |

## Measuring it

`eval/seeded_cases.py` holds ten small files with 20 deliberately planted bugs (off by one errors, SQL injection, path traversal, inverted checks and more) and two clean files that should get no comments.

```bash
export GEMINI_API_KEY=...
python -m eval.run_eval --runs 1
```

It reviews every file with and without the verification pass and prints bugs caught, comments posted and the false positive rate for each, saving full results to `eval/results/`.
