import json

from review_agent.cli import main
from tests.fakes import ScriptedLLM

DIFF = """\
diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,1 +1,3 @@
 def mean(xs):
+    total = sum(xs)
+    return total / len(xs)
"""

BUG = {"findings": [{"path": "calc.py", "line": 3, "severity": "high", "confidence": 0.95,
                     "title": "Division by zero on empty input",
                     "explanation": "len(xs) is 0 for an empty list.",
                     "suggestion": "Guard the empty case."}]}


def scripted():
    return ScriptedLLM({
        "skeptical": {"verdicts": [{"id": 0, "valid": True}]},
        "correctness reviewer": BUG,
        # the test coverage reviewer flags the same line, which should merge into one comment
        "test coverage reviewer": {"findings": [dict(BUG["findings"][0], severity="medium", title="No test for empty list")]},
    })


class FakeGitHub:
    def __init__(self):
        self.posted = None

    def get_pull(self, n):
        return {"head": {"sha": "deadbeef"}}

    def get_diff(self, n):
        return DIFF

    def post_review(self, n, sha, summary, comments):
        self.posted = (n, sha, summary, comments)
        return {"id": 1}


def test_diff_file_dry_run_prints_one_merged_comment(tmp_path, capsys):
    diff_file = tmp_path / "c.diff"
    diff_file.write_text(DIFF)
    log_file = tmp_path / "run.jsonl"
    assert main(["--diff-file", str(diff_file), "--log-file", str(log_file)], llm=scripted()) == 0
    out = capsys.readouterr().out
    assert "--- calc.py:3" in out
    assert out.count("--- calc.py") == 1
    assert "flagged by correctness, test coverage" in out
    record = json.loads(log_file.read_text().strip())
    assert record["raw_findings"] == 2 and record["posted_findings"] == 1
    assert record["dropped"] == {"duplicate": 1}
    assert record["posted"] is False


def test_pr_mode_posts_review_on_head_commit():
    gh = FakeGitHub()
    assert main(["--pr", "5", "--repo", "o/r"], llm=scripted(), github=gh) == 0
    n, sha, summary, comments = gh.posted
    assert (n, sha) == (5, "deadbeef")
    assert "1 high" in summary
    assert [(c.path, c.line) for c in comments] == [("calc.py", 3)]


def test_missing_api_key_exits_with_error(monkeypatch, capsys):
    for var in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "LLM_PROVIDER"):
        monkeypatch.delenv(var, raising=False)
    assert main(["--pr", "1", "--repo", "o/r"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
