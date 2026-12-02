from review_agent.diff_parser import parse_diff
from review_agent.reviewers import Finding
from review_agent.verifier import verify
from tests.fakes import ScriptedLLM

DIFF = """\
diff --git a/a.py b/a.py
--- a/a.py
+++ b/a.py
@@ -1,2 +1,4 @@
 x = 1
+y = x / 0
+z = y + 1
 print(z)
"""


def f(line, severity="high", confidence=0.9, reviewer="correctness-reviewer", path="a.py", title="t"):
    return Finding(reviewer, path, line, severity, confidence, title, "e", reviewers=[reviewer])


def test_drops_findings_off_the_diff_and_low_confidence():
    files = parse_diff(DIFF)
    report = verify([f(2), f(50), f(3, confidence=0.3), f(2, path="other.py")], files)
    assert [(x.path, x.line) for x in report.kept] == [("a.py", 2)]
    assert report.dropped == {"not_on_diff_line": 2, "low_confidence": 1}


def test_dedupes_same_line_keeping_most_severe_and_merging_reviewers():
    files = parse_diff(DIFF)
    report = verify([f(2, "low", reviewer="readability-reviewer"), f(2, "high")], files)
    assert len(report.kept) == 1
    assert report.kept[0].severity == "high"
    assert report.kept[0].reviewers == ["correctness-reviewer", "readability-reviewer"]
    assert report.dropped["duplicate"] == 1


def test_second_opinion_rejects_findings():
    files = parse_diff(DIFF)
    llm = ScriptedLLM({"skeptical": {"verdicts": [{"id": 0, "valid": True}, {"id": 1, "valid": False}]}})
    report = verify([f(2, title="div zero"), f(3, "medium", title="nitpick")], files, "diff", llm=llm)
    assert [x.title for x in report.kept] == ["div zero"]
    assert report.kept[0].verified is True
    assert report.dropped["rejected_by_verifier"] == 1


def test_verifier_failure_falls_back_to_deterministic_checks():
    files = parse_diff(DIFF)
    llm = ScriptedLLM({"skeptical": RuntimeError("down")})
    report = verify([f(2)], files, "diff", llm=llm)
    assert len(report.kept) == 1


def test_comment_budget_keeps_most_severe():
    files = parse_diff(DIFF)
    report = verify([f(1, "low"), f(2, "high"), f(3, "medium")], files, max_comments=2)
    assert [x.severity for x in report.kept] == ["high", "medium"]
    assert report.dropped["over_comment_budget"] == 1
