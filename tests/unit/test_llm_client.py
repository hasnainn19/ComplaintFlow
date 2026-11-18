"""Unit tests for pipeline/llm_client.py, using a fake OpenAI client."""

from __future__ import annotations

from types import SimpleNamespace

import httpx2
import openai
import pytest

from pipeline.llm_client import OpenAIClient
from pipeline.openai_api import OpenAIUnavailable

SCHEMA = {
    "type": "object",
    "properties": {"product": {"type": "string"}},
    "required": ["product"],
    "additionalProperties": False,
}


class FakeResponses:
    """Stands in for client.responses: records the request, then replies or raises."""

    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.request = None

    def create(self, **request):
        self.request = request
        if self.error:
            raise self.error

        return self.reply


def fake_client(reply=None, error=None) -> SimpleNamespace:
    return SimpleNamespace(responses=FakeResponses(reply, error))


def make_reply(text: str, input_tokens: int = 100, output_tokens: int = 20) -> SimpleNamespace:
    usage = SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens)

    return SimpleNamespace(output_text=text, usage=usage)


def api_error(cls, status: int, code: str | None = None) -> openai.APIStatusError:
    request = httpx2.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx2.Response(status, request=request)

    return cls("error from the API", response=response, body={"code": code})


def complete(client: OpenAIClient):
    return client.complete("system prompt", "user prompt", "classification", SCHEMA)


def test_reply_text_and_token_counts_are_returned():
    fake = fake_client(make_reply('{"product": "Credit card"}', input_tokens=1500, output_tokens=120))
    client = OpenAIClient(api_key="sk-test", model="gpt-6-luna", client=fake)

    reply = complete(client)

    assert reply.text == '{"product": "Credit card"}'
    assert reply.input_tokens == 1500
    assert reply.output_tokens == 120


def test_request_asks_for_the_schema_with_no_reasoning():
    fake = fake_client(make_reply("{}"))
    client = OpenAIClient(api_key="sk-test", model="gpt-6-luna", client=fake)

    complete(client)

    request = fake.responses.request
    assert request["model"] == "gpt-6-luna"
    assert request["reasoning"] == {"effort": "none"}
    assert request["text"]["format"]["schema"] == SCHEMA
    assert request["text"]["format"]["strict"] is True
    assert [message["role"] for message in request["input"]] == ["system", "user"]


def test_missing_api_key_is_unavailable():
    client = OpenAIClient(api_key=None, model="gpt-6-luna")

    with pytest.raises(OpenAIUnavailable, match="No LLM API key"):
        complete(client)


@pytest.mark.parametrize(
    "error",
    [
        api_error(openai.AuthenticationError, 401),
        api_error(openai.PermissionDeniedError, 403),
        api_error(openai.RateLimitError, 429, code="insufficient_quota"),
        # OpenAI does not document the status sent with this code, so it is tested
        # with a rate limit status and with 402 Payment Required
        api_error(openai.RateLimitError, 429, code="credit_balance_exhausted"),
        api_error(openai.APIStatusError, 402, code="credit_balance_exhausted"),
    ],
)
def test_errors_retrying_cannot_fix_are_unavailable(error):
    client = OpenAIClient(api_key="sk-test", model="gpt-6-luna", client=fake_client(error=error))

    with pytest.raises(OpenAIUnavailable):
        complete(client)


@pytest.mark.parametrize(
    "error",
    [
        api_error(openai.RateLimitError, 429, code="rate_limit_exceeded"),
        api_error(openai.InternalServerError, 500),
        openai.APITimeoutError(request=httpx2.Request("POST", "https://api.openai.com/v1/responses")),
    ],
)
def test_temporary_errors_are_raised_for_a_later_retry(error):
    client = OpenAIClient(api_key="sk-test", model="gpt-6-luna", client=fake_client(error=error))

    with pytest.raises(type(error)):
        complete(client)
