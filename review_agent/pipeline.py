"""Review a diff end to end: parse, run the three reviewers, verify, format comments."""
from __future__ import annotations

import time
from dataclasses import dataclass

from .diff_parser import parse_diff, render_for_review
from .github_client import ReviewComment
from .llm import LLM
from .reviewers import REVIEWER_NAMES, Finding, Reviewer, run_reviewers
from .verifier import VerifyReport, verify

LABELS = {"correctness-reviewer": "correctness", "readability-reviewer": "readability",
          "test-coverage-reviewer": "test coverage"}
ICONS = {"high": "🔴", "medium": "🟠", "low": "🔵"}


@dataclass
class ReviewResult:
    findings: list[Finding]
    raw_count: int
    report: VerifyReport
    reviewer_stats: dict
    files_reviewed: int
    seconds: float

    def comments(self) -> list[ReviewComment]:
        return [ReviewComment(f.path, f.line, format_comment(f)) for f in self.findings]

    def summary(self) -> str:
        if not self.findings:
            return "🤖 Automated review: no issues found by the correctness, readability or test coverage reviewers."
        counts = {s: sum(1 for f in self.findings if f.severity == s) for s in ("high", "medium", "low")}
        parts = [f"{ICONS[s]} {n} {s}" for s, n in counts.items() if n]
        dropped = sum(self.report.dropped.values())
        return (f"🤖 Automated review of {self.files_reviewed} file(s): {', '.join(parts)}. "
                f"{dropped} candidate comment(s) were filtered out by verification.")

    def log_record(self) -> dict:
        return {
            "files_reviewed": self.files_reviewed,
            "raw_findings": self.raw_count,
            "posted_findings": len(self.findings),
            "dropped": self.report.dropped,
            "reviewers": self.reviewer_stats,
            "seconds": self.seconds,
        }


def format_comment(f: Finding) -> str:
    who = ", ".join(LABELS.get(r, r) for r in f.reviewers)
    body = f"{ICONS.get(f.severity, '')} **{f.title}** ({f.severity}, flagged by {who})\n\n{f.explanation}"
    if f.suggestion:
        body += f"\n\n**Suggestion:** {f.suggestion}"
    return body


def review_diff(diff_text: str, llm: LLM, verify_llm: LLM | None = None,
                min_confidence: float = 0.6, max_comments: int = 15) -> ReviewResult:
    started = time.monotonic()
    files = parse_diff(diff_text)
    numbered = render_for_review(files)
    if not files:
        empty = VerifyReport(kept=[])
        return ReviewResult([], 0, empty, {}, 0, 0.0)
    reviewers = [Reviewer(name, llm) for name in REVIEWER_NAMES]
    raw, stats = run_reviewers(reviewers, numbered)
    report = verify(raw, files, numbered, llm=verify_llm,
                    min_confidence=min_confidence, max_comments=max_comments)
    return ReviewResult(report.kept, len(raw), report, stats, len(files), round(time.monotonic() - started, 2))
