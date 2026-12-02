import pytest

from review_agent.providers import OpenAICompatibleLLM, detect_provider, make_llm


class Resp:
    def __init__(self, status, body=None, headers=None, text=""):
        self.status_code, self._body, self.headers, self.text = status, body, headers or {}, text

    def json(self):
        return self._body


class Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        return self.responses.pop(0)


OK = Resp(200, {"choices": [{"message": {"content": '{"findings": []}'}}]})


def test_openai_compatible_call_shape_and_retry_on_rate_limit():
    slept = []
    s = Session([Resp(429, headers={"Retry-After": "3"}), OK])
    llm = OpenAICompatibleLLM("https://x/v1/", "key", "m", session=s, sleep=slept.append)
    assert llm.complete("sys", "user") == '{"findings": []}'
    url, body, headers = s.calls[0]
    assert url == "https://x/v1/chat/completions"
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    assert headers["Authorization"] == "Bearer key"
    assert slept == [3.0]


def test_errors_raise():
    llm = OpenAICompatibleLLM("https://x/v1", "k", "m", session=Session([Resp(400, text="bad")]), sleep=lambda s: None)
    with pytest.raises(RuntimeError, match="400"):
        llm.complete("s", "u")


def test_throttle_spaces_requests():
    slept = []
    llm = OpenAICompatibleLLM("https://x/v1", "k", "m", requests_per_minute=60,
                              session=Session([OK, OK]), sleep=slept.append)
    llm.complete("s", "u")
    llm.complete("s", "u")
    assert slept and 0 < slept[0] <= 1.0


def test_provider_detection_and_factory():
    assert detect_provider({"GEMINI_API_KEY": "g"}) == "gemini"
    assert detect_provider({"ANTHROPIC_API_KEY": "a", "GEMINI_API_KEY": "g"}) == "anthropic"
    assert detect_provider({"LLM_PROVIDER": "Ollama"}) == "ollama"
    with pytest.raises(RuntimeError):
        detect_provider({})
    llm = make_llm(env={"GEMINI_API_KEY": "g", "LLM_MODEL": "gemini-3.1-flash-lite"})
    assert llm.model == "gemini-3.1-flash-lite" and "generativelanguage" in llm.url
    assert make_llm("ollama", env={}).url == "http://localhost:11434/v1/chat/completions"


def test_pick_gemini_model_prefers_newest_stable_flash_lite():
    from review_agent.providers import pick_gemini_model
    ids = ["models/gemini-3.6-flash", "models/gemini-3.1-flash-lite", "models/gemini-3.5-flash-lite",
           "models/gemini-3.8-flash-lite-preview-tts", "models/gemini-2.5-flash-lite", "models/gemma-4-31b-it"]
    assert pick_gemini_model(ids) == "gemini-3.5-flash-lite"
    assert pick_gemini_model(["models/gemini-3.9-flash-lite-preview"]) == "gemini-3.9-flash-lite-preview"
    with pytest.raises(RuntimeError):
        pick_gemini_model(["models/gemini-3.6-flash"])
