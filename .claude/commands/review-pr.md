---
description: Review a pull request with the three reviewer subagents, then verify before reporting
argument-hint: <pr-number>
---

Review pull request #$ARGUMENTS in this repository.

1. Run `gh pr diff $ARGUMENTS` to get the diff.
2. In parallel, delegate the diff to the `correctness-reviewer`, `readability-reviewer` and `test-coverage-reviewer` subagents. Each returns findings in the JSON format from the review-conventions skill.
3. Verify every finding yourself before reporting it: open the file at that line, confirm the line was changed in this pull request, and confirm the problem is real. Drop anything speculative, and merge findings that point at the same line.
4. Report the surviving findings grouped by severity, each with file, line, the problem and a suggested fix. Do not post anything to GitHub unless I ask.
