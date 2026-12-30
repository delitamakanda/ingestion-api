from unittest.mock import Mock

from pytest import MonkeyPatch

from ingestion_api.llm.usage.models import LLMUsage
from ingestion_api.llm.usage.recorder import LLMUsageRecorder


def test_recorder_does_not_double_count(monkeypatch: MonkeyPatch):
    counter = Mock()

    monkeypatch.setattr("ingestion_api.llm.usage.recorder.LLM_TOKENS_TOTAL", counter)

    recorder = LLMUsageRecorder()

    recorder.record(
        provider="openai",
        usage=LLMUsage(
            model="test-model",
            input_tokens=1000,
            output_tokens=500,
            cached_input_tokens=200,
            reasoning_tokens=100,
        ),
    )

    increments = [call.args[0] for call in counter.labels.return_value.inc.call_args_list]

    assert increments == [800, 200, 400, 100]  # uncached_input, cached_input, output_visible, output_reasoning
    assert sum(increments) == 1500  # total tokens
