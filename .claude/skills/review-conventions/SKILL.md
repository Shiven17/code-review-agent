---
name: review-conventions
description: Team conventions for reviewing pull requests. Use whenever reviewing a diff, so every reviewer flags the same kinds of problems in the same format.
---

# Review conventions

## What counts as a finding
- Only comment on lines that the pull request added or changed. Never comment on untouched code.
- A finding must point at one specific line and explain a concrete problem: what goes wrong, and when.
- Do not restate what the code does. Do not praise. Do not suggest stylistic rewrites that change nothing.
- If you are not sure a problem is real, lower your confidence instead of guessing. Unsure findings get filtered out.

## Severity
- **high**: wrong results, crashes, data loss, security holes, or broken behaviour on normal input.
- **medium**: wrong behaviour on edge cases, missing error handling, missing tests for new logic, misleading names.
- **low**: readability problems a teammate would reasonably ask to fix.

## Confidence
A number from 0 to 1. Use 0.9 or higher only when you can name the input that breaks the code.

## Output format
Return only JSON, with no prose before or after it:

```json
{"findings": [
  {"path": "app/utils.py", "line": 12, "severity": "high", "confidence": 0.9,
   "title": "Division by zero on empty list",
   "explanation": "mean([]) divides by len(values), which is 0.",
   "suggestion": "Return 0 or raise ValueError when values is empty."}
]}
```

Return `{"findings": []}` when there is nothing worth flagging. An empty review is better than a noisy one.
