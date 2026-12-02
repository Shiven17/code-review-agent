from eval.run_eval import score
from eval.seeded_cases import CASES, all_bugs, full_diff
from review_agent.diff_parser import parse_diff
from review_agent.reviewers import Finding


def test_benchmark_has_20_bugs_each_on_an_added_line():
    bugs = all_bugs()
    assert len(bugs) == 20
    files = {f.path: f for f in parse_diff(full_diff())}
    assert len(files) == len(CASES)
    for b in bugs:
        assert b["line"] in files[b["path"]].added_lines


def test_score_counts_catches_and_false_positives():
    bugs = [{"path": "a.py", "line": 3, "bug": "x"}, {"path": "a.py", "line": 9, "bug": "y"}]

    def f(path, line):
        return Finding("r", path, line, "high", 0.9, "t", "e")

    result = score([f("a.py", 4), f("a.py", 3), f("a.py", 20), f("b.py", 3)], bugs)
    assert result["caught"] == 1  # two findings on the same bug count once
    assert result["false_positives"] == 2
    assert result["comments"] == 4
    assert result["recall"] == 0.5
