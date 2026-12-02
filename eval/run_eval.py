"""Measure how many planted bugs the agent catches and how many false comments it makes.

    GEMINI_API_KEY=... python -m eval.run_eval              # free tier; each file reviewed as its own PR
    ANTHROPIC_API_KEY=... python -m eval.run_eval --runs 3  # average over repeated runs

Every case is reviewed twice: once with the reviewers' raw output (no verification) and once with the
full verification pass. The difference between the two is what the verifier buys you.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

from eval.seeded_cases import CASES, all_bugs, bug_line, new_file_diff
from review_agent.providers import make_llm
from review_agent.pipeline import review_diff

TOLERANCE = 1  # a finding within one line of the planted bug counts as catching it


def score(findings, bugs) -> dict:
    caught = set()
    false_positives = 0
    for f in findings:
        match = next((i for i, b in enumerate(bugs)
                      if b["path"] == f.path and abs(b["line"] - f.line) <= TOLERANCE), None)
        if match is None:
            false_positives += 1
        else:
            caught.add(match)
    total = len(findings)
    return {
        "planted": len(bugs),
        "caught": len(caught),
        "recall": round(len(caught) / len(bugs), 3) if bugs else None,
        "comments": total,
        "false_positives": false_positives,
        "false_positive_rate": round(false_positives / total, 3) if total else 0.0,
    }


def run_once(llm) -> dict:
    raw_findings, verified_findings = [], []
    for case in CASES:
        diff = new_file_diff(case["path"], case["code"])
        raw = review_diff(diff, llm, verify_llm=None, min_confidence=0.0, max_comments=100)
        full = review_diff(diff, llm, verify_llm=llm)
        raw_findings += raw.findings
        verified_findings += full.findings
    bugs = all_bugs()
    return {"without_verification": score(raw_findings, bugs), "with_verification": score(verified_findings, bugs)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--provider", default=os.environ.get("LLM_PROVIDER"))
    p.add_argument("--model", default=os.environ.get("REVIEW_MODEL"))
    args = p.parse_args(argv)
    try:
        llm = make_llm(args.provider, args.model)
    except (RuntimeError, KeyError, ValueError) as exc:
        print(f"Model setup failed: {exc}", file=sys.stderr)
        return 2
    runs = [run_once(llm) for _ in range(args.runs)]

    def avg(mode, field):
        return round(statistics.mean(r[mode][field] for r in runs), 2)

    print(f"Model {llm.model}, {args.runs} run(s), {len(all_bugs())} planted bugs in {len(CASES)} files\n")
    print(f"{'':24}{'caught':>8}{'comments':>10}{'false +':>9}{'FP rate':>9}")
    for mode in ("without_verification", "with_verification"):
        print(f"{mode:24}{avg(mode, 'caught'):>8}{avg(mode, 'comments'):>10}"
              f"{avg(mode, 'false_positives'):>9}{avg(mode, 'false_positive_rate'):>9}")

    out_dir = Path("eval/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps({"model": llm.model, "runs": runs}, indent=2))
    print(f"\nSaved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
