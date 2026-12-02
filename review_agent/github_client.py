"""Minimal GitHub REST client: fetch a pull request's diff and post one review with inline comments."""
from __future__ import annotations

import time
from dataclasses import dataclass

import requests

API = "https://api.github.com"


class GitHubError(RuntimeError):
    pass


@dataclass
class ReviewComment:
    path: str
    line: int
    body: str


class GitHubClient:
    def __init__(self, token: str, repo: str, session: requests.Session | None = None, retries: int = 3):
        if "/" not in repo:
            raise ValueError("repo must look like owner/name")
        self.repo = repo
        self.retries = retries
        self.session = session or requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "code-review-agent",
        })

    def _request(self, method: str, path: str, accept: str = "application/vnd.github+json", **kwargs):
        url = f"{API}/repos/{self.repo}{path}"
        for attempt in range(1, self.retries + 1):
            resp = self.session.request(method, url, headers={"Accept": accept}, timeout=30, **kwargs)
            # Retry on rate limits and transient server errors, with a short backoff.
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.retries:
                time.sleep(min(2 ** attempt, 10))
                continue
            if resp.status_code >= 400:
                raise GitHubError(f"{method} {path} failed with {resp.status_code}: {resp.text[:300]}")
            return resp
        raise GitHubError(f"{method} {path} failed after {self.retries} attempts")

    def get_pull(self, number: int) -> dict:
        return self._request("GET", f"/pulls/{number}").json()

    def get_diff(self, number: int) -> str:
        return self._request("GET", f"/pulls/{number}", accept="application/vnd.github.v3.diff").text

    def post_review(self, number: int, commit_id: str, summary: str, comments: list[ReviewComment]) -> dict:
        payload = {
            "commit_id": commit_id,
            "body": summary,
            "event": "COMMENT",
            "comments": [{"path": c.path, "line": c.line, "side": "RIGHT", "body": c.body} for c in comments],
        }
        return self._request("POST", f"/pulls/{number}/reviews", json=payload).json()
