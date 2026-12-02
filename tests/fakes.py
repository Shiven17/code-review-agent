import json


class ScriptedLLM:
    """Returns canned replies keyed by a word that appears in the system prompt."""

    def __init__(self, replies: dict[str, object], default=None):
        self.replies = replies
        self.default = default if default is not None else {"findings": []}
        self.calls = []

    def complete(self, system: str, user: str) -> str:
        self.calls.append((system, user))
        for key, reply in self.replies.items():
            if key in system:
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, str) else json.dumps(reply)
        return json.dumps(self.default)
