"""Verification pass: nothing reaches the pull request until it survives these checks.

1. Grounding: the finding must point at a line that exists on the new side of the diff.
2. Confidence: drop findings below a threshold.
3. Dedupe: two reviewers flagging the same line become one comment.
4. Second opinion (optional): a separate model call asked to refute each finding.
5. Budget: keep at most N comments, most severe first.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from .diff_parser import FileDiff
from .llm import LLM, extract_json
from .reviewers import Finding

log = logging.getLogger(__name__)
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}

VERIFIER_SYSTEM = """You are a skeptical senior engineer double checking another reviewer's comments on a pull request.
For each numbered finding, decide whether it is a real, specific problem in the code shown.
Reject a finding if it is speculative, already handled in the diff, about unchanged code, or just style preference.
Return only JSON: {"verdicts": [{"id": 0, "valid": true, "reason": "one sentence"}]}"""


@dataclass
class VerifyReport:
    kept: list[Finding]
    dropped: dict[str, int] = field(default_factory=dict)

    def count(self, reason: str, n: int = 1):
        if n:
            self.dropped[reason] = self.dropped.get(reason, 0) + n


def ground(findings: list[Finding], files: list[FileDiff], report: VerifyReport) -> list[Finding]:
    lines = {f.path: f.commentable_lines for f in files}
    out = [f for f in findings if f.line in lines.get(f.path, set())]
    report.count("not_on_diff_line", len(findings) - len(out))
    return out


def dedupe(findings: list[Finding], report: VerifyReport) -> list[Finding]:
    best: dict[tuple[str, int], Finding] = {}
    for f in findings:
        key = (f.path, f.line)
        current = best.get(key)
        if current is None:
            best[key] = f
            continue
        report.count("duplicate")
        winner, loser = sorted([current, f], key=lambda x: (SEVERITY_RANK[x.severity], -x.confidence))
        winner.reviewers = sorted(set(winner.reviewers) | set(loser.reviewers))
        best[key] = winner
    return list(best.values())


def second_opinion(findings: list[Finding], numbered_diff: str, llm: LLM, report: VerifyReport) -> list[Finding]:
    if not findings:
        return findings
    listing = [
        {"id": i, "path": f.path, "line": f.line, "title": f.title, "explanation": f.explanation}
        for i, f in enumerate(findings)
    ]
    user = f"Diff:\n{numbered_diff}\n\nFindings to check:\n{json.dumps(listing, indent=1)}"
    try:
        verdicts = extract_json(llm.complete(VERIFIER_SYSTEM, user)).get("verdicts", [])
    except Exception:  # noqa: BLE001  if the checker fails, fall back to the deterministic checks only
        log.exception("verifier call failed; keeping findings that passed the other checks")
        return findings
    valid = {int(v["id"]): bool(v.get("valid")) for v in verdicts if "id" in v}
    out = []
    for i, f in enumerate(findings):
        f.verified = valid.get(i, False)
        if f.verified:
            out.append(f)
    report.count("rejected_by_verifier", len(findings) - len(out))
    return out


def verify(
    findings: list[Finding],
    files: list[FileDiff],
    numbered_diff: str = "",
    llm: LLM | None = None,
    min_confidence: float = 0.6,
    max_comments: int = 15,
) -> VerifyReport:
    report = VerifyReport(kept=[])
    kept = ground(findings, files, report)
    confident = [f for f in kept if f.confidence >= min_confidence]
    report.count("low_confidence", len(kept) - len(confident))
    kept = dedupe(confident, report)
    if llm is not None:
        kept = second_opinion(kept, numbered_diff, llm, report)
    kept.sort(key=lambda f: (SEVERITY_RANK[f.severity], -f.confidence, f.path, f.line))
    report.count("over_comment_budget", max(0, len(kept) - max_comments))
    report.kept = kept[:max_comments]
    return report
