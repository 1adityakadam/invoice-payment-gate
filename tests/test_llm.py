"""What is sent to the model and what the user is told when a call fails. No network."""
from types import SimpleNamespace

import anthropic
import httpx
import pytest

from gate import llm


class Client:
    def __init__(self, reply=None, error=None, stop="end_turn"):
        self.sent, self.reply, self.error, self.stop = [], reply, error, stop
        self.messages = self

    def create(self, **kwargs):
        self.sent.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="text", text=self.reply)])


def use(monkeypatch, client):
    monkeypatch.setattr(llm, "client", lambda: client)
    return client


def status(cls, code, message="x"):
    request = httpx.Request("POST", "https://api.anthropic.invalid")
    return cls(message, response=httpx.Response(code, request=request), body=None)


REQUEST = httpx.Request("POST", "https://api.anthropic.invalid")


@pytest.mark.parametrize("error, words, retryable", [
    (anthropic.APITimeoutError(request=REQUEST), "took too long", True),
    (anthropic.APIConnectionError(request=REQUEST), "could not be reached", True),
    (status(anthropic.RateLimitError, 429), "rate limit", True),
    (status(anthropic.AuthenticationError, 401), "key was not accepted", False),
    (status(anthropic.NotFoundError, 404), "model", False),
    (status(anthropic.InternalServerError, 500), "overloaded", True),
    (status(anthropic.BadRequestError, 400, "Your credit balance is too low"), "out of credit", False),
    (status(anthropic.BadRequestError, 400), "could not be processed", False),
    (ValueError("boom"), "went wrong", True)])
def test_each_failure_has_its_own_message(monkeypatch, llm_on, error, words, retryable):
    use(monkeypatch, Client(error=error))
    with pytest.raises(llm.ReadError) as caught:
        llm.read_invoice(b"%PDF", "claude-haiku-5-5")
    assert words in str(caught.value) and caught.value.retryable == retryable


@pytest.mark.parametrize("stop, words", [("max_tokens", "too many lines"), ("refusal", "declined"),
                                         ("schema_enforcement_failed", "not complete")])
def test_an_unfinished_answer_is_not_used(monkeypatch, llm_on, stop, words):
    use(monkeypatch, Client(reply="{}", stop=stop))
    with pytest.raises(llm.ReadError, match=words):
        llm.read_invoice(b"%PDF", "claude-haiku-5-5")


def test_the_pdf_goes_as_a_document_with_a_fixed_answer_shape(monkeypatch, llm_on):
    client = use(monkeypatch, Client(reply='{"lines": []}'))
    assert llm.read_invoice(b"%PDF", "claude-haiku-5-5") == {"lines": []}
    sent = client.sent[0]
    document, text = sent["messages"][0]["content"]
    assert document["type"] == "document" and document["source"]["media_type"] == "application/pdf" and text["type"] == "text"
    assert sent["output_config"]["effort"] == "low" and sent["output_config"]["format"]["type"] == "json_schema"
    assert sent["max_tokens"] == llm.READ_MAX_TOKENS and "temperature" not in sent and "thinking" not in sent


def test_the_schema_stays_within_the_documented_limits():
    def walk(node):
        unions = int(isinstance(node.get("type"), list))
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
        for child in [*node.get("properties", {}).values(), *([node["items"]] if "items" in node else [])]:
            unions += walk(child)
        return unions

    assert walk(llm.SCHEMA) <= 16


def test_the_note_is_paid_for_once_and_only_when_allowed(monkeypatch, llm_on):
    client = use(monkeypatch, Client(reply="Because."))
    assert llm.ask("facts", "system", allow=lambda: False) == "" and not client.sent
    assert llm.ask("facts", "system", allow=lambda: True) == "Because."
    assert llm.ask("facts", "system", allow=lambda: False) == "Because." and len(client.sent) == 1


def test_a_cut_off_note_is_dropped(monkeypatch, llm_on):
    use(monkeypatch, Client(reply="Half a", stop="max_tokens"))
    assert llm.ask("facts") == ""


def test_the_limit_reaches_the_note_through_the_agent_graph(monkeypatch, llm_on):
    from gate import graph
    client, asked = use(monkeypatch, Client(reply="A note.")), []

    def allow():
        asked.append(1)
        return False

    steps = [state for _, _, state in graph.stream_review("INV-004", allow_note=allow)]
    assert steps[-1]["case"]["ai_note"] == "" and asked == [1] and not client.sent
    assert graph.review_invoice("INV-004", allow_note=lambda: True)["case"]["ai_note"] == "A note."
