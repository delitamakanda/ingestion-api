from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import BaseModel

from ingestion_api.llm.providers.openai import OpenAILLMProvider
from ingestion_api.llm.usage.models import LLMUsage
from ingestion_api.llm.usage.recorder import LLMUsageRecorder


class ExampleResponse(BaseModel):
    answer: str


@pytest.fixture()
def provider():
    recorder = Mock(spec=LLMUsageRecorder)
    provider = OpenAILLMProvider(api_key="test-api-key", model="test-model", usage_recorder=recorder)
    provider.client = AsyncMock()
    return provider, recorder


@pytest.fixture()
def llm_response():
    return SimpleNamespace(
        model="test-model",
        output_text="Example answer",
        output_parsed=ExampleResponse(answer="Example answer"),
        usage=SimpleNamespace(
            input_tokens=1000,
            output_tokens=500,
            input_tokens_details=SimpleNamespace(cached_tokens=200),
            output_tokens_details=SimpleNamespace(reasoning_tokens=100),
        ),
    )


async def test_structured_records_usage(provider, llm_response):
    llm, recorder = provider

    llm.client.responses.parse.return_value = llm_response

    result = await llm.structured(system_prompt="System prompt", user_prompt="User prompt", schema=ExampleResponse)

    assert result.answer == "Example answer"
    recorder.record.assert_called_once_with(
        provider="openai",
        usage=LLMUsage(
            model="test-model",
            input_tokens=1000,
            output_tokens=500,
            cached_input_tokens=200,
            reasoning_tokens=100,
        ),
    )


async def test_generate_text_records_usage(provider, llm_response):
    llm, recorder = provider

    llm.client.responses.create.return_value = llm_response

    result = await llm.generate_text(system_prompt="System prompt", user_prompt="User prompt")

    assert result == "Example answer"
    recorder.record.assert_called_once()


async def test_invalid_structured_output_records_usage(provider, llm_response):
    llm, recorder = provider

    # Simulate a response with no parsable structured output
    llm_response.output_parsed = None
    llm.client.responses.parse.return_value = llm_response

    with pytest.raises(ValueError, match="LLM returned no parsable structured output"):
        await llm.structured(system_prompt="System prompt", user_prompt="User prompt", schema=ExampleResponse)

    recorder.record.assert_called_once()


async def test_missing_usage(provider, llm_response):
    llm, recorder = provider

    # Simulate a response with missing usage information
    llm_response.usage = None
    llm.client.responses.create.return_value = llm_response

    result = await llm.generate_text(system_prompt="System prompt", user_prompt="User prompt")

    assert result == "Example answer"
    recorder.record.assert_not_called()
    recorder.record_missing.assert_called_once_with(provider="openai", model="test-model")
