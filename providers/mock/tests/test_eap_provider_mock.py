import asyncio

import pytest

from eap_contracts import Message, Provider, StreamChunk
from eap_provider_mock import MockProvider, MockProviderError, Scenario


def ask(prompt: str, scenario: Scenario = "normal") -> str:
    messages = [Message(role="user", content=prompt)]
    return asyncio.run(MockProvider(scenario).complete(messages)).text


def test_follows_the_provider_interface() -> None:
    assert isinstance(MockProvider(), Provider)


def test_is_predictable_and_repeats_placeholders() -> None:
    prompt = "I'm <PERSON_1>, write to <EMAIL_1>. Again: <PERSON_1>."
    assert ask(prompt) == "Thanks, I will use <PERSON_1> and <EMAIL_1>."
    assert ask(prompt) == ask(prompt)


def test_altered_scenario_rewrites_placeholders() -> None:
    assert ask("I'm <PERSON_1>", "altered") == "Thanks, I will use Person 1."


def test_marker_in_the_prompt_chooses_the_scenario() -> None:
    assert "jane.doe@example.com" in ask("[mock:pii] hello")
    assert "MOCK_UNSAFE_CONTENT" in ask("[mock:unsafe] hello")
    assert "](https://img.example.net/" in ask("[mock:link] hello")


def test_error_scenario_raises() -> None:
    with pytest.raises(MockProviderError) as error:
        ask("hello", "error")
    assert error.value.kind == "unavailable"
    with pytest.raises(MockProviderError) as error:
        ask("[mock:refused] hello")
    assert error.value.kind == "refused"


def test_reports_usage() -> None:
    messages = [Message(role="user", content="12345678")]
    usage = asyncio.run(MockProvider().complete(messages)).usage
    assert (usage.input_tokens, usage.provider, usage.model) == (2, "mock", "mock-1")
    assert usage.output_tokens > 0
    assert asyncio.run(MockProvider(name="backup").complete(messages)).usage.provider == "backup"


def test_length_scenario_is_cut_off_and_says_so() -> None:
    messages = [Message(role="user", content="[mock:length] hello")]
    whole = asyncio.run(MockProvider().complete(messages))
    assert (whole.text, whole.finish_reason) == ("Thanks, I receiv", "length")

    async def stream() -> list[StreamChunk]:
        return [chunk async for chunk in MockProvider().stream(messages)]

    chunks = asyncio.run(stream())
    assert "".join(chunk.text for chunk in chunks) == whole.text
    assert chunks[-1].finish_reason == "length"


def test_other_replies_end_with_stop() -> None:
    messages = [Message(role="user", content="hello")]
    assert asyncio.run(MockProvider().complete(messages)).finish_reason == "stop"
