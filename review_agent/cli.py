"""Command line entry point.

    python -m review_agent --repo owner/name --pr 12            # review a PR and post comments
    python -m review_agent --repo owner/name --pr 12 --dry-run  # print comments, post nothing
    python -m review_agent --diff-file change.diff              # review a local diff, no GitHub
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

from .github_client import GitHubClient
from .providers import make_llm
from .pipeline import review_diff


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="review_agent", description="AI code review for GitHub pull requests")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--pr", type=int, help="pull request number (needs --repo and GITHUB_TOKEN)")
    src.add_argument("--diff-file", help="review a local unified diff instead of a pull request")
    p.add_argument("--repo", help="owner/name, defaults to $GITHUB_REPOSITORY")
    p.add_argument("--provider", default=os.environ.get("LLM_PROVIDER"), help="anthropic, gemini or ollama")
    p.add_argument("--model", default=os.environ.get("REVIEW_MODEL"), help="defaults to the provider's default")
    p.add_argument("--min-confidence", type=float, default=0.6)
    p.add_argument("--max-comments", type=int, default=15)
    p.add_argument("--no-verify", action="store_true", help="skip the second opinion verification call")
    p.add_argument("--dry-run", action="store_true", help="print the review instead of posting it")
    p.add_argument("--log-file", help="append a JSON line describing this run (for monitoring)")
    return p


def write_log(path: str | None, record: dict) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")


def main(argv: list[str] | None = None, llm=None, github=None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "pr": args.pr, "model": args.model}

    if llm is None:
        try:
            llm = make_llm(args.provider, args.model)
        except (RuntimeError, KeyError, ValueError) as exc:
            print(f"Model setup failed: {exc}", file=sys.stderr)
            return 2
        record["model"] = llm.model

    head_sha = None
    if args.diff_file:
        with open(args.diff_file, encoding="utf-8") as fh:
            diff = fh.read()
    else:
        repo = args.repo or os.environ.get("GITHUB_REPOSITORY")
        if github is None:
            token = os.environ.get("GITHUB_TOKEN")
            if not token or not repo:
                print("--pr needs --repo (or GITHUB_REPOSITORY) and GITHUB_TOKEN", file=sys.stderr)
                return 2
            github = GitHubClient(token, repo)
        pull = github.get_pull(args.pr)
        head_sha = pull["head"]["sha"]
        diff = github.get_diff(args.pr)

    result = review_diff(diff, llm, verify_llm=None if args.no_verify else llm,
                         min_confidence=args.min_confidence, max_comments=args.max_comments)
    record.update(result.log_record())

    if args.dry_run or args.diff_file:
        print(result.summary())
        for c in result.comments():
            print(f"\n--- {c.path}:{c.line}\n{c.body}")
        record["posted"] = False
    else:
        github.post_review(args.pr, head_sha, result.summary(), result.comments())
        record["posted"] = True
        print(result.summary())

    write_log(args.log_file, record)
    return 0
