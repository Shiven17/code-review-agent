"""The three reviewer subagents.

Each reviewer's system prompt is read from the same Markdown files Claude Code uses for subagents
(.claude/agents/*.md), with the shared review-conventions skill appended. One definition drives both
the local Claude Code workflow and the CI agent, so they never drift apart.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from .llm import LLM, extract_json

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / ".claude" / "agents"
SKILL_FILE = ROOT / ".claude" / "skills" / "review-conventions" / "SKILL.md"
REVIEWER_NAMES = ("correctness-reviewer", "readability-reviewer", "test-coverage-reviewer")
SEVERITIES = ("high", "medium", "low")

log = logging.getLogger(__name__)


@dataclass
class Finding:
    reviewer: str
    path: str
    line: int
    severity: str
    confidence: float
    title: str
    explanation: str
    suggestion: str = ""
    verified: bool | None = None
    reviewers: list[str] = field(default_factory=list)


def strip_frontmatter(markdown: str) -> str:
    if markdown.startswith("---"):
        end = markdown.find("\n---", 3)
        if end != -1:
            return markdown[end + 4 :].lstrip()
    return markdown


def load_system_prompt(name: str, agents_dir: Path = AGENTS_DIR, skill_file: Path = SKILL_FILE) -> str:
    agent = strip_frontmatter((agents_dir / f"{name}.md").read_text())
    skill = strip_frontmatter(skill_file.read_text())
    return f"{agent}\n\n{skill}"


def parse_findings(reviewer: str, reply: str) -> list[Finding]:
    data = extract_json(reply)
    out = []
    for item in data.get("findings", []):
        try:
            severity = str(item.get("severity", "medium")).lower()
            out.append(Finding(
                reviewer=reviewer,
                path=str(item["path"]),
                line=int(item["line"]),
                severity=severity if severity in SEVERITIES else "medium",
                confidence=max(0.0, min(1.0, float(item.get("confidence", 0.5)))),
                title=str(item.get("title", "")).strip(),
                explanation=str(item.get("explanation", "")).strip(),
                suggestion=str(item.get("suggestion", "")).strip(),
                reviewers=[reviewer],
            ))
        except (KeyError, TypeError, ValueError):
            log.warning("dropping malformed finding from %s: %r", reviewer, item)
    return out


class Reviewer:
    def __init__(self, name: str, llm: LLM, system_prompt: str | None = None):
        self.name = name
        self.llm = llm
        self.system_prompt = system_prompt or load_system_prompt(name)

    def review(self, numbered_diff: str) -> list[Finding]:
        user = (
            "Review this pull request diff. Line numbers on the left are new-file line numbers; "
            "cite them exactly. Lines marked + were added by this pull request.\n\n" + numbered_diff
        )
        reply = self.llm.complete(self.system_prompt, user)
        return parse_findings(self.name, reply)


def run_reviewers(reviewers: list[Reviewer], numbered_diff: str) -> tuple[list[Finding], dict]:
    """Run all reviewers in parallel. A failing reviewer is logged and skipped, not fatal."""
    stats: dict[str, dict] = {}

    def run(r: Reviewer):
        started = time.monotonic()
        try:
            found = r.review(numbered_diff)
            stats[r.name] = {"ok": True, "findings": len(found), "seconds": round(time.monotonic() - started, 2)}
            return found
        except Exception as exc:  # noqa: BLE001  one bad reviewer should not sink the review
            log.exception("reviewer %s failed", r.name)
            stats[r.name] = {"ok": False, "error": str(exc)[:200], "seconds": round(time.monotonic() - started, 2)}
            return []

    with ThreadPoolExecutor(max_workers=len(reviewers) or 1) as pool:
        results = list(pool.map(run, reviewers))
    return [f for group in results for f in group], stats
