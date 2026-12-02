import pytest

from review_agent.llm import extract_json
from review_agent.reviewers import (
    REVIEWER_NAMES,
    Reviewer,
    load_system_prompt,
    parse_findings,
    run_reviewers,
)
from tests.fakes import ScriptedLLM


def test_extract_json_handles_fences_and_prose():
    assert extract_json('{"findings": []}') == {"findings": []}
    assert extract_json('Sure!\n```json\n{"a": 1}\n```\nDone') == {"a": 1}
    assert extract_json('Here you go: {"b": 2} hope it helps') == {"b": 2}
    with pytest.raises(ValueError):
        extract_json("no json here")


@pytest.mark.parametrize("name", REVIEWER_NAMES)
def test_system_prompts_come_from_subagent_files_plus_skill(name):
    prompt = load_system_prompt(name)
    assert not prompt.startswith("---")  # frontmatter stripped
    assert "review-conventions skill" in prompt
    assert "Output format" in prompt  # skill body appended


def test_parse_findings_normalizes_and_drops_malformed():
    reply = {"findings": [
        {"path": "a.py", "line": "3", "severity": "HIGH", "confidence": 1.7, "title": "t", "explanation": "e"},
        {"path": "a.py", "severity": "low"},  # no line, dropped
        {"path": "b.py", "line": 9, "severity": "weird", "confidence": 0.4, "title": "x", "explanation": "y"},
    ]}
    import json

    found = parse_findings("correctness-reviewer", json.dumps(reply))
    assert [(f.path, f.line, f.severity, f.confidence) for f in found] == [
        ("a.py", 3, "high", 1.0),
        ("b.py", 9, "medium", 0.4),
    ]


def test_run_reviewers_in_parallel_and_survives_a_failure():
    llm = ScriptedLLM({
        "correctness reviewer": {"findings": [{"path": "a.py", "line": 1, "severity": "high",
                                               "confidence": 0.9, "title": "bug", "explanation": "boom"}]},
        "readability reviewer": RuntimeError("API timeout"),
    })
    reviewers = [Reviewer(n, llm) for n in REVIEWER_NAMES]
    findings, stats = run_reviewers(reviewers, "diff")
    assert [f.title for f in findings] == ["bug"]
    assert stats["correctness-reviewer"]["ok"] is True
    assert stats["readability-reviewer"]["ok"] is False
    assert stats["test-coverage-reviewer"] == {"ok": True, "findings": 0, "seconds": stats["test-coverage-reviewer"]["seconds"]}
    assert len(llm.calls) == 3
