import pytest

from review_agent import github_client
from review_agent.github_client import GitHubClient, GitHubError, ReviewComment


class FakeResponse:
    def __init__(self, status, json_body=None, text=""):
        self.status_code = status
        self._json = json_body
        self.text = text

    def json(self):
        return self._json


class FakeSession:
    """Records every request and replays queued responses, so no network is used."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.headers = {}

    def request(self, method, url, headers=None, timeout=None, **kwargs):
        self.calls.append({"method": method, "url": url, "headers": headers, **kwargs})
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(github_client.time, "sleep", lambda s: None)


def test_get_diff_uses_diff_media_type():
    session = FakeSession([FakeResponse(200, text="diff --git a/x b/x")])
    client = GitHubClient("tok", "octo/repo", session=session)
    assert client.get_diff(7).startswith("diff --git")
    call = session.calls[0]
    assert call["url"].endswith("/repos/octo/repo/pulls/7")
    assert call["headers"]["Accept"] == "application/vnd.github.v3.diff"
    assert session.headers["Authorization"] == "Bearer tok"


def test_post_review_sends_inline_comments_on_right_side():
    session = FakeSession([FakeResponse(200, json_body={"id": 99})])
    client = GitHubClient("tok", "octo/repo", session=session)
    out = client.post_review(3, "abc123", "summary", [ReviewComment("a.py", 4, "fix this")])
    assert out == {"id": 99}
    body = session.calls[0]["json"]
    assert body["commit_id"] == "abc123"
    assert body["event"] == "COMMENT"
    assert body["comments"] == [{"path": "a.py", "line": 4, "side": "RIGHT", "body": "fix this"}]


def test_retries_transient_errors_then_succeeds():
    session = FakeSession([FakeResponse(502, text="bad gateway"), FakeResponse(200, json_body={"head": {"sha": "s"}})])
    client = GitHubClient("tok", "octo/repo", session=session)
    assert client.get_pull(1)["head"]["sha"] == "s"
    assert len(session.calls) == 2


def test_client_errors_raise_without_retry():
    session = FakeSession([FakeResponse(404, text="Not Found")])
    client = GitHubClient("tok", "octo/repo", session=session)
    with pytest.raises(GitHubError, match="404"):
        client.get_pull(1)
    assert len(session.calls) == 1


def test_rejects_bad_repo_name():
    with pytest.raises(ValueError):
        GitHubClient("tok", "not-a-repo", session=FakeSession([]))
